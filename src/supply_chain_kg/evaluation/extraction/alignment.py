"""Deterministic mention, event, and assertion alignment for extraction evaluation.

Predicted and gold local identifiers are arbitrary. Alignment uses textual
evidence, entity types, and annotated coreference — never canonical enterprise IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Literal

from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    EntityMention,
    EvidenceSpan,
    ExtractedIncident,
    MentionEntityType,
)

MENTION_ALIGNMENT_VERSION = "m3.2-mention-align-1.1.0"
EVENT_ALIGNMENT_VERSION = "m3.2-event-align-1.1.0"
ASSERTION_MATCH_VERSION = "m3.2-assertion-match-1.0.0"

DEFAULT_IOU_THRESHOLD = 0.5


@dataclass(frozen=True)
class CharSpan:
    start: int
    end: int

    @property
    def length(self) -> int:
        return max(0, self.end - self.start)


def span_iou(a: CharSpan, b: CharSpan) -> float:
    inter_start = max(a.start, b.start)
    inter_end = min(a.end, b.end)
    inter = max(0, inter_end - inter_start)
    union = a.length + b.length - inter
    if union <= 0:
        return 0.0
    return inter / union


def primary_span(mention: EntityMention) -> CharSpan | None:
    """Prefer the surface-form-matching span; else the shortest evidence span."""
    if not mention.evidence_spans:
        return None
    surface = mention.surface_form
    for span in mention.evidence_spans:
        if span.quote == surface:
            return CharSpan(span.start, span.end)
    # shortest span as mention boundary proxy
    best = min(mention.evidence_spans, key=lambda s: (s.end - s.start, s.start))
    return CharSpan(best.start, best.end)


def surface_compatible(a: str, b: str) -> bool:
    a_n = " ".join(a.lower().split())
    b_n = " ".join(b.lower().split())
    if a_n == b_n:
        return True
    if a_n in b_n or b_n in a_n:
        # Avoid aligning distinct nested entities solely by containment of long names
        shorter, longer = (a_n, b_n) if len(a_n) <= len(b_n) else (b_n, a_n)
        if len(shorter) < 4:
            return False
        return True
    return False


@dataclass
class MentionAlignmentDecision:
    pred_id: str | None
    gold_id: str | None
    match_type: Literal["strict", "relaxed", "none"]
    score: float
    reason: str


@dataclass
class MentionAlignmentResult:
    strict_pairs: list[tuple[str, str]] = field(default_factory=list)
    relaxed_pairs: list[tuple[str, str]] = field(default_factory=list)
    decisions: list[MentionAlignmentDecision] = field(default_factory=list)
    pred_to_gold_strict: dict[str, str] = field(default_factory=dict)
    pred_to_gold_relaxed: dict[str, str] = field(default_factory=dict)
    gold_to_local_entity: dict[str, str] = field(default_factory=dict)
    pred_to_local_entity: dict[str, str] = field(default_factory=dict)


def _build_coref_clusters(mentions: list[EntityMention]) -> dict[str, str]:
    """Map mention_id → local entity cluster id using same-type contextual refs.

    Only links mentions of the same entity type. Cross-type contextual references
    (e.g. supplier→facility) are not treated as coreference.
    """
    by_id = {m.mention_id: m for m in mentions}
    parent = {m.mention_id: m.mention_id for m in mentions}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for m in mentions:
        for ref in m.contextual_references:
            other = by_id.get(ref)
            if other is None:
                continue
            if other.entity_type == m.entity_type:
                union(m.mention_id, other.mention_id)
    return {m.mention_id: find(m.mention_id) for m in mentions}


def mention_edge_scores(
    pred: EntityMention,
    gold: EntityMention,
    *,
    iou_threshold: float = DEFAULT_IOU_THRESHOLD,
) -> tuple[bool, bool, float]:
    """Return (strict_ok, relaxed_ok, quality_score).

    Strict requires compatible type and identical primary boundaries.
    Relaxed accepts type-compatible mentions with either sufficient span IoU
    and surface compatibility, or exact surface-form identity. Exact surface
    identity matters because predictors often attach a broader evidence
    passage while still naming the same mention surface form.
    """
    if pred.entity_type != gold.entity_type:
        return False, False, 0.0
    p_span = primary_span(pred)
    g_span = primary_span(gold)
    strict = False
    relaxed = False
    score = 0.0
    exact_surface = (
        " ".join(pred.surface_form.lower().split())
        == " ".join(gold.surface_form.lower().split())
    )
    if p_span is not None and g_span is not None:
        if p_span.start == g_span.start and p_span.end == g_span.end:
            strict = True
            relaxed = True
            score = 1.0
        else:
            iou = span_iou(p_span, g_span)
            if iou >= iou_threshold and surface_compatible(pred.surface_form, gold.surface_form):
                relaxed = True
                score = max(score, iou)
            if exact_surface and iou > 0:
                # Broader evidence passage must not block same-surface alignment
                # when spans overlap. Disjoint identical surfaces (repeated names
                # at distinct offsets) are not auto-aligned solely by string identity.
                relaxed = True
                score = max(score, 0.85 if iou < iou_threshold else iou)
            elif surface_compatible(pred.surface_form, gold.surface_form) and iou > 0:
                score = max(score, iou * 0.5)
    else:
        if exact_surface or (pred.surface_form == gold.surface_form):
            relaxed = True
            score = 0.8
        elif surface_compatible(pred.surface_form, gold.surface_form):
            # Containment-only without spans is too weak alone.
            score = 0.3
    return strict, relaxed, score


def _maximum_weight_matching(
    edges: list[tuple[int, int, float]],
    n_left: int,
    n_right: int,
) -> list[tuple[int, int]]:
    """Max-cardinality then max-weight bipartite matching for small instances.

    Edge list: (left_index, right_index, weight) for admissible edges only.
    """
    if n_left == 0 or n_right == 0 or not edges:
        return []

    # Prefer cardinality via large bonus
    CARD = 1_000_000.0
    adj: dict[int, list[tuple[int, float]]] = {i: [] for i in range(n_left)}
    for i, j, w in edges:
        adj[i].append((j, CARD + w))

    best_pairs: list[tuple[int, int]] = []
    best_score = float("-inf")

    right_order = list(range(n_right))

    def search(i: int, used: dict[int, int], score: float) -> None:
        nonlocal best_pairs, best_score
        if i == n_left:
            # completed assignment of all left nodes (some may be unmatched via skip)
            return
        # Option: leave left i unmatched
        search(i + 1, used, score)
        for j, w in adj[i]:
            if j in used:
                continue
            used[j] = i
            new_score = score + w
            pairs = [(li, rj) for rj, li in used.items()]
            # Compare partial? Only finalize at end — track best complete exploration
            # Instead evaluate when all left considered
            _finish_or_continue(i + 1, used, new_score)
            del used[j]

    def _finish_or_continue(i: int, used: dict[int, int], score: float) -> None:
        nonlocal best_pairs, best_score
        if i == n_left:
            # Maximize cardinality first (encoded in CARD), then weight
            if score > best_score:
                best_score = score
                best_pairs = sorted((li, rj) for rj, li in used.items())
            return
        # leave unmatched
        _finish_or_continue(i + 1, used, score)
        for j, w in adj[i]:
            if j in used:
                continue
            used[j] = i
            _finish_or_continue(i + 1, used, score + w)
            del used[j]

    # Deterministic tie-breaking: process left in order; edges sorted by -weight, j
    for i in adj:
        adj[i].sort(key=lambda t: (-t[1], t[0]))
    _finish_or_continue(0, {}, 0.0)
    return best_pairs


def align_mentions(
    predicted: list[EntityMention],
    gold: list[EntityMention],
    *,
    iou_threshold: float = DEFAULT_IOU_THRESHOLD,
) -> MentionAlignmentResult:
    # Stable ordering for determinism
    pred = sorted(predicted, key=lambda m: (m.mention_id, m.surface_form))
    gold_m = sorted(gold, key=lambda m: (m.mention_id, m.surface_form))
    result = MentionAlignmentResult(
        gold_to_local_entity=_build_coref_clusters(gold_m),
        pred_to_local_entity=_build_coref_clusters(pred),
    )

    strict_edges: list[tuple[int, int, float]] = []
    relaxed_edges: list[tuple[int, int, float]] = []
    for i, p in enumerate(pred):
        for j, g in enumerate(gold_m):
            strict_ok, relaxed_ok, score = mention_edge_scores(
                p, g, iou_threshold=iou_threshold
            )
            if strict_ok:
                strict_edges.append((i, j, score))
            if relaxed_ok:
                relaxed_edges.append((i, j, score))

    strict_match = _maximum_weight_matching(strict_edges, len(pred), len(gold_m))
    relaxed_match = _maximum_weight_matching(relaxed_edges, len(pred), len(gold_m))

    for i, j in strict_match:
        pid, gid = pred[i].mention_id, gold_m[j].mention_id
        result.strict_pairs.append((pid, gid))
        result.pred_to_gold_strict[pid] = gid
        result.decisions.append(
            MentionAlignmentDecision(pid, gid, "strict", 1.0, "exact boundary+type")
        )
    strict_pred = {i for i, _ in strict_match}
    strict_gold = {j for _, j in strict_match}

    for i, j in relaxed_match:
        pid, gid = pred[i].mention_id, gold_m[j].mention_id
        result.relaxed_pairs.append((pid, gid))
        result.pred_to_gold_relaxed[pid] = gid
        if i not in strict_pred:
            result.decisions.append(
                MentionAlignmentDecision(pid, gid, "relaxed", 0.0, "relaxed IoU/surface")
            )

    matched_pred_relaxed = {i for i, _ in relaxed_match}
    matched_gold_relaxed = {j for _, j in relaxed_match}
    for i, p in enumerate(pred):
        if i not in matched_pred_relaxed:
            result.decisions.append(
                MentionAlignmentDecision(p.mention_id, None, "none", 0.0, "unmatched prediction")
            )
    for j, g in enumerate(gold_m):
        if j not in matched_gold_relaxed:
            result.decisions.append(
                MentionAlignmentDecision(None, g.mention_id, "none", 0.0, "unmatched gold")
            )
    return result


@dataclass
class EventAlignmentResult:
    pairs: list[tuple[str, str]] = field(default_factory=list)
    pred_to_gold: dict[str, str] = field(default_factory=dict)
    decisions: list[dict] = field(default_factory=list)


def _event_anchor_spans(event: ExtractedIncident) -> list[CharSpan]:
    """Primary event occurrence spans only.

    Attribute-specific evidence is evaluated after alignment and must not be
    used as an alignment anchor (avoids circular scoring and spurious matches
    when a model attaches unrelated date/status quotes to an event).
    """
    return [CharSpan(s.start, s.end) for s in event.evidence]


def _event_score(pred: ExtractedIncident, gold: ExtractedIncident) -> float:
    """Align using primary textual occurrence + description — not attributes."""
    p_spans = _event_anchor_spans(pred)
    g_spans = _event_anchor_spans(gold)
    best_iou = 0.0
    for ps in p_spans:
        for gs in g_spans:
            best_iou = max(best_iou, span_iou(ps, gs))
    desc_score = 0.0
    if pred.event_description and gold.event_description:
        p_desc = pred.event_description.lower()
        g_desc = gold.event_description.lower()
        if pred.event_description == gold.event_description:
            desc_score = 0.5
        elif p_desc in g_desc or g_desc in p_desc:
            desc_score = 0.25
        else:
            # Light lexical overlap without treating every shared token as identity
            p_toks = {t for t in p_desc.replace(",", " ").split() if len(t) > 3}
            g_toks = {t for t in g_desc.replace(",", " ").split() if len(t) > 3}
            if p_toks and g_toks:
                overlap = len(p_toks & g_toks) / len(p_toks | g_toks)
                if overlap >= 0.4:
                    desc_score = 0.2 * overlap
    return best_iou + desc_score


def align_events(
    predicted: list[ExtractedIncident],
    gold: list[ExtractedIncident],
    *,
    min_score: float = 0.25,
) -> EventAlignmentResult:
    pred = sorted(predicted, key=lambda e: e.local_event_id)
    gold_e = sorted(gold, key=lambda e: e.local_event_id)
    edges: list[tuple[int, int, float]] = []
    for i, p in enumerate(pred):
        for j, g in enumerate(gold_e):
            score = _event_score(p, g)
            if score >= min_score:
                edges.append((i, j, score))
    matched = _maximum_weight_matching(edges, len(pred), len(gold_e))
    result = EventAlignmentResult()
    for i, j in matched:
        pid, gid = pred[i].local_event_id, gold_e[j].local_event_id
        result.pairs.append((pid, gid))
        result.pred_to_gold[pid] = gid
        result.decisions.append(
            {"pred_id": pid, "gold_id": gid, "score": _event_score(pred[i], gold_e[j])}
        )
    return result


@dataclass
class AssertionAlignmentResult:
    relation_pairs: list[tuple[str, str]] = field(default_factory=list)
    qualified_pairs: list[tuple[str, str]] = field(default_factory=list)
    pred_to_gold_relation: dict[str, str] = field(default_factory=dict)
    pred_to_gold_qualified: dict[str, str] = field(default_factory=dict)
    decisions: list[dict] = field(default_factory=list)


def _endpoint_key(
    assertion: Assertion,
    *,
    mention_map: dict[str, str],
    event_map: dict[str, str],
    local_entity_map: dict[str, str],
) -> tuple:
    subj = assertion.subject_reference
    obj = assertion.object_reference
    if subj.kind == "mention":
        sid = mention_map.get(subj.mention_id)
        if sid is None:
            return ("unaligned",)
        skey = ("mention", local_entity_map.get(sid, sid))
    else:
        eid = event_map.get(subj.local_event_id)
        if eid is None:
            return ("unaligned",)
        skey = ("event", eid)
    if obj.kind == "mention":
        oid = mention_map.get(obj.mention_id)
        if oid is None:
            return ("unaligned",)
        okey = ("mention", local_entity_map.get(oid, oid))
    else:
        eid = event_map.get(obj.local_event_id)
        if eid is None:
            return ("unaligned",)
        okey = ("event", eid)
    return (skey, assertion.predicate.value, okey)


def _qualifier_tuple(assertion: Assertion) -> tuple:
    attrs = assertion.relationship_attributes
    attr_key: tuple
    if attrs is None:
        attr_key = ()
    elif hasattr(attrs, "model_dump"):
        data = attrs.model_dump()
        # Stable subset for matching
        attr_key = tuple(
            sorted(
                (k, data[k])
                for k in (
                    "lead_time_days",
                    "lead_time_status",
                    "ceased_as_of",
                    "ceased_as_of_precision",
                )
                if k in data
            )
        )
    else:
        attr_key = ()
    return (
        assertion.polarity.value,
        assertion.modality.value,
        assertion.temporal_scope.value,
        assertion.source_stance.value,
        attr_key,
    )


def align_assertions(
    predicted: list[Assertion],
    gold: list[Assertion],
    *,
    mention_alignment: MentionAlignmentResult,
    event_alignment: EventAlignmentResult,
    gold_local_entities: dict[str, str],
) -> AssertionAlignmentResult:
    """Align assertions after mention/event alignment.

    Relation detection uses (subject, predicate, object) under aligned local identities.
    Qualified matching additionally requires semantic qualifiers and typed attributes.
    """
    # Map pred mention → gold mention → gold local entity
    pred_mention_to_gold = dict(mention_alignment.pred_to_gold_relaxed)
    # For relation alignment, also accept strict
    for k, v in mention_alignment.pred_to_gold_strict.items():
        pred_mention_to_gold.setdefault(k, v)

    pred = sorted(predicted, key=lambda a: a.assertion_id)
    gold_a = sorted(gold, key=lambda a: a.assertion_id)

    g_mention_ids = set(gold_local_entities.keys())
    for ga in gold_a:
        for ref in (ga.subject_reference, ga.object_reference):
            if ref.kind == "mention":
                g_mention_ids.add(ref.mention_id)
    g_mention_map = {mid: mid for mid in g_mention_ids}
    g_event_map: dict[str, str] = {}
    for ga in gold_a:
        for ref in (ga.subject_reference, ga.object_reference):
            if ref.kind == "local_event":
                g_event_map[ref.local_event_id] = ref.local_event_id

    rel_edges: list[tuple[int, int, float]] = []
    qual_edges: list[tuple[int, int, float]] = []
    for i, p in enumerate(pred):
        pk = _endpoint_key(
            p,
            mention_map=pred_mention_to_gold,
            event_map=event_alignment.pred_to_gold,
            local_entity_map=gold_local_entities,
        )
        if pk == ("unaligned",):
            continue
        for j, g in enumerate(gold_a):
            gk = _endpoint_key(
                g,
                mention_map=g_mention_map,
                event_map=g_event_map,
                local_entity_map=gold_local_entities,
            )
            if pk == gk:
                rel_edges.append((i, j, 1.0))
                if _qualifier_tuple(p) == _qualifier_tuple(g):
                    qual_edges.append((i, j, 1.0))
                else:
                    # Partial qualifier credit for matching weight only on relation layer
                    pass

    rel_matched = _maximum_weight_matching(rel_edges, len(pred), len(gold_a))
    qual_matched = _maximum_weight_matching(qual_edges, len(pred), len(gold_a))
    result = AssertionAlignmentResult()
    for i, j in rel_matched:
        result.relation_pairs.append((pred[i].assertion_id, gold_a[j].assertion_id))
        result.pred_to_gold_relation[pred[i].assertion_id] = gold_a[j].assertion_id
    for i, j in qual_matched:
        result.qualified_pairs.append((pred[i].assertion_id, gold_a[j].assertion_id))
        result.pred_to_gold_qualified[pred[i].assertion_id] = gold_a[j].assertion_id
        result.decisions.append(
            {
                "pred_id": pred[i].assertion_id,
                "gold_id": gold_a[j].assertion_id,
                "layer": "qualified",
            }
        )
    return result


def union_interval_length(spans: Iterable[EvidenceSpan]) -> int:
    intervals = sorted((s.start, s.end) for s in spans)
    if not intervals:
        return 0
    total = 0
    cur_s, cur_e = intervals[0]
    for s, e in intervals[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    total += cur_e - cur_s
    return total


def evidence_iou(pred_spans: list[EvidenceSpan], gold_spans: list[EvidenceSpan]) -> float:
    if not pred_spans and not gold_spans:
        return 1.0
    # Character-level IoU over unions
    pred_set: set[int] = set()
    gold_set: set[int] = set()
    for s in pred_spans:
        pred_set.update(range(s.start, s.end))
    for s in gold_spans:
        gold_set.update(range(s.start, s.end))
    inter = len(pred_set & gold_set)
    union = len(pred_set | gold_set)
    return inter / union if union else 0.0
