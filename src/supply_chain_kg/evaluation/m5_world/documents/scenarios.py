"""Scenario types and planner for the M5.0 documentary corpus (Stage A).

A *scenario* is a fully specified, text-free description of one document: which
claims it makes, how each entity is referred to (surface form), and the gold
integration disposition of every claim. Rendering text and offsets happens in
``generate.py``.

Gold policy
-----------
Dispositions follow the current (M4.1) promotion policy: novel PRODUCES without
a lead time and AFFECTS with missing type/status remain
``eligible_novel_fact``; an *ambiguous* stated lead time is
``missing_required_attribute``. Flip ``REQUIRE_LEAD_TIME_FOR_NOVEL_PRODUCES`` to
label novel no-lead-time PRODUCES under the frozen M3 completeness policy.

Novel vs. corroboration is computed from data, never from authoring intent: a
PRODUCES pair (facility, item) is *corroboration* iff it is in the set of
reference pairs that remain observable in structured sources, otherwise novel.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from math import ceil
from random import Random
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.evaluation.m5_world.aliases import split_alias_forms
from supply_chain_kg.evaluation.m5_world.coverage import SourceCoverageManifest
from supply_chain_kg.evaluation.m5_world.documents import templates as T
from supply_chain_kg.knowledge_extraction.models import (
    DocumentType,
    MentionEntityType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.models import Dataset, IncidentStatus, IncidentType

REQUIRE_LEAD_TIME_FOR_NOVEL_PRODUCES = False

D = IntegrationDisposition

_ELIGIBLE_NOVEL = {D.ELIGIBLE_NOVEL_FACT}
_ELIGIBLE_CORROBORATION = {
    D.ELIGIBLE_CORROBORATION,
    D.ELIGIBLE_RELATIONSHIP_CORROBORATION,
    D.ELIGIBLE_ATTRIBUTE_CORROBORATION,
}
# Dispositions that outrank entity-resolution failures in the promotion policy.
_OUTRANKS_RESOLUTION = {
    D.REJECTED_OR_UNENDORSED,
    D.POSSIBLE_ONLY,
    D.PLANNED_OR_CONDITIONAL,
    D.NEGATIVE_ASSERTION,
    D.HISTORICAL_NOT_CURRENT,
    D.CONFLICTING_WITH_AUTHORITATIVE_SOURCE,
    D.ATTRIBUTE_CONFLICT,
}

# Targets for the default 110-document corpus (scaled for other sizes).
BASE_TARGET = 110
QUOTAS = {
    "affects": 20,
    "partial": 10,
    "doc_only_produces": 20,
    "unknown_lead_time": 8,
    "corroboration": 20,
    "conflict": 6,
    "negative": 8,
    "negative_affects": 4,
    "conditional": 8,
    "ambiguous": 6,
    "distractor": 8,
}


class ScenarioRole(StrEnum):
    NOVEL_AFFECTS = "novel_affects"
    NOVEL_PRODUCES = "novel_produces"
    CORROBORATION = "corroboration"
    NEGATIVE = "negative"
    CONDITIONAL = "conditional"
    PARTIAL = "partial"
    CONFLICT = "conflict"
    DISTRACTOR = "distractor"
    AMBIGUOUS = "ambiguous"


# ---------------------------------------------------------------------------
# Scenario types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EntityRef:
    """How a document refers to an entity, plus the gold identity of that mention."""

    entity_type: MentionEntityType
    surface: str
    canonical_id: str | None  # None when ambiguous / unresolvable
    resolution: str = "match"  # match | ambiguous | no_match
    candidate_ids: tuple[str, ...] = ()
    underlying_id: str | None = None  # intended entity behind an ambiguous mention
    product_code: str | None = None  # printed next to an item surface when set


@dataclass(frozen=True)
class EventSpec:
    """A document-local incident event (``None`` attributes are *not stated*)."""

    key: str
    incident_type: IncidentType | None
    status: IncidentStatus | None
    occurrence_date: date | None
    reference_incident_id: str | None = None  # reference incident this event reports


@dataclass(frozen=True)
class AssertionSpec:
    key: str
    predicate: Predicate
    role: ScenarioRole
    disposition: IntegrationDisposition
    surface_kind: str  # template family selector, see ``generate.py``
    obj: EntityRef
    subject: EntityRef | None = None  # PRODUCES / OPERATES subject
    event_key: str | None = None  # AFFECTS subject
    polarity: Polarity = Polarity.POSITIVE
    modality: Modality = Modality.ASSERTED
    temporal: TemporalScope = TemporalScope.CURRENT_AT_PUBLICATION
    stance: SourceStance = SourceStance.ENDORSED
    attributes: dict[str, Any] = field(default_factory=dict)
    notes: str | None = None

    @property
    def fact_kind(self) -> str | None:
        """``novel`` / ``corroboration`` when a canonical fact is expected, else ``None``."""
        if self.disposition in _ELIGIBLE_NOVEL:
            return "novel"
        if self.disposition in _ELIGIBLE_CORROBORATION:
            return "corroboration"
        return None


@dataclass
class DocumentScenario:
    doc_id: str
    document_type: DocumentType
    scenarios: list[str]
    publication_date: date
    title: str
    assertions: list[AssertionSpec]
    events: list[EventSpec] = field(default_factory=list)
    distractor_text: list[str] = field(default_factory=list)
    multi_assertion: bool = False
    layout: str = "bulletin"  # bulletin | announcement | report
    doc_kind: str = "standard"  # standard | investment | unrelated
    ambient_entities: list[EntityRef] = field(default_factory=list)  # named, no assertion
    source_name: str = ""

    @property
    def roles(self) -> list[ScenarioRole]:
        return [a.role for a in self.assertions]


# ---------------------------------------------------------------------------
# Planning context
# ---------------------------------------------------------------------------

_LAYOUT_TYPE = {
    "report": DocumentType.INCIDENT_REPORT,
    "bulletin": DocumentType.RISK_BULLETIN,
    "announcement": DocumentType.SUPPLIER_ANNOUNCEMENT,
}


class _Ctx:
    def __init__(
        self,
        *,
        reference: Dataset,
        coverage: SourceCoverageManifest,
        rng: Random,
        as_of: date,
        item_aliases: dict[str, list[str]],
        structured_produces: set[tuple[str, str]],
        structured_incident_ids: set[str],
    ) -> None:
        self.reference = reference
        self.coverage = coverage
        self.rng = rng
        self.as_of = as_of
        self.structured_produces = structured_produces
        self.structured_incident_ids = structured_incident_ids
        self.fac = {f.id: f for f in reference.facilities}
        self.sup = {s.id: s for s in reference.suppliers}
        self.item = {i.id: i for i in reference.items}
        self.ref_lt: dict[tuple[str, str], int | None] = {
            (p.facility_id, p.item_id): p.lead_time_days for p in reference.produces
        }
        self.ref_pairs = set(self.ref_lt)
        self.inc = {i.id: i for i in reference.incidents}
        self.inc_facilities: dict[str, list[str]] = defaultdict(list)
        for row in reference.incident_facilities:
            self.inc_facilities[row.incident_id].append(row.facility_id)
        self.fac_ids_by_name: dict[str, list[str]] = defaultdict(list)
        for f in reference.facilities:
            self.fac_ids_by_name[f.name].append(f.id)
        self.sup_ids_by_name: dict[str, list[str]] = defaultdict(list)
        for s in reference.suppliers:
            self.sup_ids_by_name[s.name].append(s.id)
        self.facilities_by_city: dict[str, list[str]] = defaultdict(list)
        for f in reference.facilities:
            self.facilities_by_city[f.city].append(f.id)
        self.item_aliases = item_aliases
        self.unique_aliases, self.ambiguous_aliases = split_alias_forms(item_aliases)
        self.facilities_with_incident = {fid for fids in self.inc_facilities.values() for fid in fids}
        self.used_pairs: set[tuple[str, str]] = set()

    # -- entity references -------------------------------------------------

    def fac_ref(self, fid: str) -> EntityRef:
        name = self.fac[fid].name
        ids = sorted(self.fac_ids_by_name[name])
        if len(ids) == 1:
            return EntityRef(MentionEntityType.FACILITY, name, fid)
        return EntityRef(
            MentionEntityType.FACILITY, name, None, "ambiguous", tuple(ids), underlying_id=fid
        )

    def sup_ref(self, sid: str) -> EntityRef:
        name = self.sup[sid].name
        ids = sorted(self.sup_ids_by_name[name])
        if len(ids) == 1:
            return EntityRef(MentionEntityType.SUPPLIER, name, sid)
        return EntityRef(
            MentionEntityType.SUPPLIER, name, None, "ambiguous", tuple(ids), underlying_id=sid
        )

    def item_ref(self, iid: str, *, code_prob: float = 0.2) -> EntityRef:
        forms = self.unique_aliases.get(iid) or [self.item[iid].name]
        surface = T.pick(self.rng, forms)
        code = iid if self.rng.random() < code_prob else None
        return EntityRef(MentionEntityType.ITEM, surface, iid, product_code=code)

    def unique_fac(self, fid: str) -> bool:
        return len(self.fac_ids_by_name[self.fac[fid].name]) == 1

    def unique_sup(self, sid: str) -> bool:
        return len(self.sup_ids_by_name[self.sup[sid].name]) == 1

    # -- misc helpers ------------------------------------------------------

    def random_pub_date(self) -> date:
        return self.as_of - timedelta(days=self.rng.randint(1, 100))

    def weighted(self, options: list[tuple[str, float]]) -> str:
        r = self.rng.random() * sum(w for _, w in options)
        for name, w in options:
            r -= w
            if r <= 0:
                return name
        return options[-1][0]


def _finalize(base: IntegrationDisposition, *endpoints: EntityRef | None) -> IntegrationDisposition:
    """Apply promotion-policy precedence for unresolved / ambiguous endpoints."""
    if base in _OUTRANKS_RESOLUTION:
        return base
    refs = [e for e in endpoints if e is not None]
    if any(e.resolution == "no_match" for e in refs):
        return D.UNRESOLVED_ENTITY
    if any(e.resolution == "ambiguous" for e in refs):
        return D.AMBIGUOUS_ENTITY
    return base


def _tags_for(spec: AssertionSpec) -> list[str]:
    tags: list[str] = []
    attrs = spec.attributes
    if spec.predicate == Predicate.AFFECTS:
        if spec.role == ScenarioRole.NOVEL_AFFECTS:
            tags.append("documentary_only_affects")
        elif spec.role == ScenarioRole.PARTIAL:
            tags += ["documentary_only_affects", "partial_knowledge"]
        elif spec.role == ScenarioRole.CORROBORATION:
            tags.append("corroboration_affects")
    elif spec.predicate == Predicate.OPERATES:
        tags.append("ownership_context")
    else:
        if spec.role == ScenarioRole.NOVEL_PRODUCES:
            tags.append("documentary_only_produces")
            if attrs.get("lead_time_status") != "stated":
                tags.append("unknown_lead_time")
        elif spec.role == ScenarioRole.CORROBORATION:
            tags.append("corroboration_produces")
        elif spec.role == ScenarioRole.CONFLICT:
            tags.append("attribute_conflict")
    if spec.role == ScenarioRole.NEGATIVE:
        tags.append("negative")
    elif spec.role == ScenarioRole.CONDITIONAL:
        tags.append("planned_or_conditional")
    elif spec.role == ScenarioRole.AMBIGUOUS:
        tags.append("ambiguous_mention" if spec.disposition == D.AMBIGUOUS_ENTITY else "unresolved_mention")
    elif spec.role == ScenarioRole.DISTRACTOR:
        tags.append("distractor")
    return tags


def _make_doc(
    ctx: _Ctx,
    *,
    layout: str,
    pub: date,
    assertions: list[AssertionSpec],
    events: list[EventSpec] | None = None,
    distractors: list[str] | None = None,
    extra_tags: list[str] | None = None,
    doc_kind: str = "standard",
    ambient: list[EntityRef] | None = None,
) -> DocumentScenario:
    tags: list[str] = []
    for spec in assertions:
        for tag in _tags_for(spec):
            if tag not in tags:
                tags.append(tag)
    for tag in extra_tags or []:
        if tag not in tags:
            tags.append(tag)
    if len(assertions) > 1:
        tags.append("multi_assertion")
    if events and len(events) > 1:
        tags.append("multi_event")
    if doc_kind == "investment":
        tags.append("distractor")
    elif doc_kind == "unrelated":
        tags.append("distractor")
    return DocumentScenario(
        doc_id="",
        document_type=_LAYOUT_TYPE[layout],
        scenarios=tags,
        publication_date=min(pub, ctx.as_of),
        title="",
        assertions=assertions,
        events=list(events or []),
        distractor_text=list(distractors or []),
        multi_assertion=len(assertions) > 1,
        layout=layout,
        doc_kind=doc_kind,
        ambient_entities=list(ambient or []),
    )


# ---------------------------------------------------------------------------
# Assertion builders
# ---------------------------------------------------------------------------


def _produces_assertion(
    ctx: _Ctx,
    key: str,
    fid: str,
    iid: str,
    *,
    lead_time: str = "stated",  # stated | missing | ambiguous | conflict
    fac: EntityRef | None = None,
    item: EntityRef | None = None,
    role: ScenarioRole | None = None,
    notes: str | None = None,
) -> AssertionSpec:
    """Positive current PRODUCES claim; novelty and disposition come from data."""
    pair = (fid, iid)
    in_structured = pair in ctx.structured_produces
    ref_lt = ctx.ref_lt.get(pair)
    stated: int | None
    status = lead_time
    if lead_time == "conflict":
        base = ref_lt if ref_lt is not None else 20
        delta = ctx.rng.choice([-9, -7, -5, -4, 4, 6, 8, 12])
        stated = max(1, base + delta)
        if stated == base:
            stated = base + 5
        status = "stated"
    elif lead_time == "stated":
        stated = ref_lt if ref_lt is not None else ctx.rng.randint(7, 40)
    else:
        stated = None

    if in_structured:
        if status == "stated":
            if ref_lt is None:
                disposition = D.ELIGIBLE_ATTRIBUTE_CORROBORATION
            elif stated == ref_lt:
                disposition = D.ELIGIBLE_ATTRIBUTE_CORROBORATION
            else:
                disposition = D.ATTRIBUTE_CONFLICT
        else:
            disposition = D.ELIGIBLE_RELATIONSHIP_CORROBORATION
    else:
        if status == "stated":
            disposition = D.ELIGIBLE_NOVEL_FACT
        elif status == "ambiguous":
            disposition = D.MISSING_REQUIRED_ATTRIBUTE
        else:
            disposition = (
                D.MISSING_REQUIRED_ATTRIBUTE
                if REQUIRE_LEAD_TIME_FOR_NOVEL_PRODUCES
                else D.ELIGIBLE_NOVEL_FACT
            )

    fac = fac or ctx.fac_ref(fid)
    item = item or ctx.item_ref(iid)
    disposition = _finalize(disposition, fac, item)
    if role is None:
        if disposition == D.ATTRIBUTE_CONFLICT:
            role = ScenarioRole.CONFLICT
        elif in_structured:
            role = ScenarioRole.CORROBORATION
        else:
            role = ScenarioRole.NOVEL_PRODUCES
    return AssertionSpec(
        key=key,
        predicate=Predicate.PRODUCES,
        role=role,
        disposition=disposition,
        surface_kind="produces_existing" if in_structured else "produces_new",
        subject=fac,
        obj=item,
        attributes={"lead_time_days": stated, "lead_time_status": status},
        notes=notes,
    )


def _operates_assertion(ctx: _Ctx, key: str, fid: str) -> AssertionSpec | None:
    sid = ctx.fac[fid].supplier_id
    if not (ctx.unique_fac(fid) and ctx.unique_sup(sid)):
        return None
    return AssertionSpec(
        key=key,
        predicate=Predicate.OPERATES,
        role=ScenarioRole.CORROBORATION,
        disposition=D.ELIGIBLE_RELATIONSHIP_CORROBORATION,
        surface_kind="operates",
        subject=ctx.sup_ref(sid),
        obj=ctx.fac_ref(fid),
        notes="Ownership already present in the authoritative ERP catalog",
    )


def _absent_pair(ctx: _Ctx, *, avoid_incident_facilities: bool = False) -> tuple[str, str] | None:
    fids = sorted(
        fid
        for fid in ctx.fac
        if ctx.unique_fac(fid)
        and not (avoid_incident_facilities and fid in ctx.facilities_with_incident)
    )
    iids = sorted(iid for iid in ctx.item if ctx.unique_aliases.get(iid) or not ctx.item_aliases)
    for _ in range(200):
        fid, iid = ctx.rng.choice(fids), ctx.rng.choice(iids)
        if (fid, iid) not in ctx.ref_pairs and (fid, iid) not in ctx.used_pairs:
            ctx.used_pairs.add((fid, iid))
            return fid, iid
    return None


def _distractors(ctx: _Ctx, n: int, kinds: list[str] | None = None) -> list[str]:
    pool = kinds or sorted(T.DISTRACTOR_FRAGMENTS)
    chosen = ctx.rng.sample(pool, k=min(n, len(pool)))
    return [T.distractor_fragment(k, ctx.rng) for k in chosen]


# ---------------------------------------------------------------------------
# Document family planners
# ---------------------------------------------------------------------------


def _plan_affects_docs(ctx: _Ctx, q) -> tuple[list[DocumentScenario], int]:
    pool = sorted(
        iid
        for iid in ctx.coverage.documentary_only_incident_ids
        if iid in ctx.inc
        and ctx.inc_facilities.get(iid)
        and ctx.inc[iid].start_date is not None
        and ctx.inc[iid].start_date <= ctx.as_of
        and ctx.inc[iid].type is not None
        and ctx.inc[iid].status is not None
    )
    ctx.rng.shuffle(pool)
    selected = pool[: min(len(pool), q(QUOTAS["affects"]))]
    n_partial = min(q(QUOTAS["partial"]), ceil(0.6 * len(selected)))
    partial_ids = selected[:n_partial]
    full_ids = selected[n_partial:]
    docs: list[DocumentScenario] = []
    neg_budget = q(QUOTAS["negative_affects"])
    n_neg = 0

    def event_for(key: str, inc_id: str, variant: str | None) -> EventSpec:
        inc = ctx.inc[inc_id]
        return EventSpec(
            key=key,
            incident_type=None if variant in ("no_type", "no_type_no_status") else inc.type,
            status=None if variant in ("no_status", "no_type_no_status") else inc.status,
            occurrence_date=inc.start_date,
            reference_incident_id=inc_id,
        )

    def build(inc_ids: list[str], variant: str | None, layout: str, *, negative: bool, operates: bool) -> DocumentScenario:
        events: list[EventSpec] = []
        assertions: list[AssertionSpec] = []
        n = 0
        all_fids: list[str] = []
        for idx, inc_id in enumerate(inc_ids):
            ev = event_for(f"ev{idx + 1}", inc_id, variant)
            events.append(ev)
            for fid in sorted(ctx.inc_facilities[inc_id]):
                n += 1
                ref = ctx.fac_ref(fid)
                assertions.append(
                    AssertionSpec(
                        key=f"a{n}",
                        predicate=Predicate.AFFECTS,
                        role=ScenarioRole.PARTIAL if variant else ScenarioRole.NOVEL_AFFECTS,
                        disposition=_finalize(D.ELIGIBLE_NOVEL_FACT, ref),
                        surface_kind="affects_reported",
                        event_key=ev.key,
                        obj=ref,
                        notes=(
                            f"descriptive attributes withheld: {variant}" if variant else None
                        ),
                    )
                )
                all_fids.append(fid)
        extra: list[str] = []
        if negative:
            first_fid = all_fids[0]
            sid = ctx.fac[first_fid].supplier_id
            siblings = sorted(
                f.id
                for f in ctx.reference.facilities
                if f.supplier_id == sid
                and f.id not in all_fids
                and ctx.unique_fac(f.id)
                and f.id not in ctx.facilities_with_incident
            )
            if siblings:
                n += 1
                sib = ctx.rng.choice(siblings)
                assertions.append(
                    AssertionSpec(
                        key=f"a{n}",
                        predicate=Predicate.AFFECTS,
                        role=ScenarioRole.NEGATIVE,
                        disposition=D.NEGATIVE_ASSERTION,
                        surface_kind="affects_negative",
                        event_key="ev1",
                        obj=ctx.fac_ref(sib),
                        polarity=Polarity.NEGATIVE,
                        notes="Sister facility explicitly stated as unaffected",
                    )
                )
        if operates and layout != "bulletin":
            op = _operates_assertion(ctx, f"a{n + 1}", all_fids[0])
            if op is not None:
                n += 1
                assertions.append(op)
        pub = max(ctx.inc[i].start_date for i in inc_ids) + timedelta(days=ctx.rng.randint(0, 6))
        distractors = _distractors(ctx, ctx.rng.randint(1, 2)) if layout == "report" else (
            _distractors(ctx, 1) if ctx.rng.random() < 0.3 else []
        )
        return _make_doc(
            ctx,
            layout=layout,
            pub=pub,
            assertions=assertions,
            events=events,
            distractors=distractors,
            extra_tags=extra + (["multi_facility"] if len(all_fids) > 1 else []),
        )

    for idx, inc_id in enumerate(partial_ids):
        variant = ("no_status", "no_type", "no_type_no_status")[idx % 3]
        layout = "bulletin" if ctx.rng.random() < 0.7 else "announcement"
        docs.append(build([inc_id], variant, layout, negative=False, operates=False))

    # One multi-event report pairing two full incidents of different types.
    remaining = list(full_ids)
    paired: list[str] = []
    best_gap: int | None = None
    for i, a in enumerate(remaining):
        for b in remaining[i + 1 :]:
            if ctx.inc[a].type == ctx.inc[b].type:
                continue
            gap = abs((ctx.inc[a].start_date - ctx.inc[b].start_date).days)
            if gap <= 21 and (best_gap is None or gap < best_gap):
                paired, best_gap = [a, b], gap
    if paired and len(remaining) >= 4:
        remaining = [x for x in remaining if x not in paired]
        docs.append(build(paired, None, "report", negative=False, operates=False))

    for inc_id in remaining:
        layout = ctx.weighted([("report", 0.6), ("bulletin", 0.25), ("announcement", 0.15)])
        wants_neg = n_neg < neg_budget
        doc = build(
            [inc_id],
            None,
            "report" if wants_neg else layout,
            negative=wants_neg,
            operates=ctx.rng.random() < 0.35,
        )
        if any(a.role == ScenarioRole.NEGATIVE for a in doc.assertions):
            n_neg += 1
        docs.append(doc)
    return docs, n_neg


def _produces_doc(
    ctx: _Ctx,
    specs: list[AssertionSpec],
    *,
    fid: str,
    layout: str | None = None,
    with_operates: float = 0.3,
    distract_prob: float = 0.3,
) -> DocumentScenario:
    layout = layout or ("announcement" if ctx.rng.random() < 0.65 else "bulletin")
    assertions = list(specs)
    if layout == "announcement" and ctx.rng.random() < with_operates:
        op = _operates_assertion(ctx, f"a{len(assertions) + 1}", fid)
        if op is not None:
            assertions.append(op)
    distractors = (
        _distractors(ctx, 1, kinds=["investment", "market", "audit"])
        if ctx.rng.random() < distract_prob
        else []
    )
    return _make_doc(
        ctx,
        layout=layout,
        pub=ctx.random_pub_date(),
        assertions=assertions,
        distractors=distractors,
    )


def _group_by_facility(pairs: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for pair in pairs:
        groups[pair[0]].append(pair)
    return [groups[k] for k in sorted(groups)]


def _plan_doc_only_produces(ctx: _Ctx, q) -> list[DocumentScenario]:
    pool = sorted(ctx.coverage.documentary_only_produces)
    ctx.rng.shuffle(pool)
    n_unknown = min(q(QUOTAS["unknown_lead_time"]), max(0, len(pool) - 2))
    n_stated = min(len(pool) - n_unknown, q(QUOTAS["doc_only_produces"]))
    # Prefer distinct facilities for the unknown-lead-time documents.
    unknown: list[tuple[str, str]] = []
    seen_fac: set[str] = set()
    for pair in pool:
        if len(unknown) >= n_unknown:
            break
        if pair[0] not in seen_fac:
            unknown.append(pair)
            seen_fac.add(pair[0])
    for pair in pool:
        if len(unknown) >= n_unknown:
            break
        if pair not in unknown:
            unknown.append(pair)
    stated = [p for p in pool if p not in unknown][:n_stated]

    docs: list[DocumentScenario] = []
    for i, pair in enumerate(unknown):
        mode = "ambiguous" if i % 8 in (1, 4, 6) else "missing"
        ctx.used_pairs.add(pair)
        spec = _produces_assertion(ctx, "a1", pair[0], pair[1], lead_time=mode)
        docs.append(_produces_doc(ctx, [spec], fid=pair[0]))
    for group in _group_by_facility(stated):
        specs = []
        for k, pair in enumerate(group, start=1):
            ctx.used_pairs.add(pair)
            specs.append(_produces_assertion(ctx, f"a{k}", pair[0], pair[1]))
        docs.append(_produces_doc(ctx, specs, fid=group[0][0], layout="announcement"))
    return docs


def _plan_corroboration(ctx: _Ctx, q) -> list[DocumentScenario]:
    pool = sorted(ctx.coverage.corroboration_produces)
    ctx.rng.shuffle(pool)
    pool = pool[: q(QUOTAS["corroboration"])]
    docs: list[DocumentScenario] = []
    for i, pair in enumerate(pool):
        ctx.used_pairs.add(pair)
        mode = "stated" if ctx.rng.random() < 0.65 else "missing"
        spec = _produces_assertion(ctx, "a1", pair[0], pair[1], lead_time=mode)
        docs.append(_produces_doc(ctx, [spec], fid=pair[0], with_operates=0.35))
    return docs


def _unused_structured(ctx: _Ctx) -> list[tuple[str, str]]:
    pairs = [
        p
        for p in sorted(ctx.coverage.structured_only_produces)
        if p not in ctx.used_pairs
        and p in ctx.structured_produces
        and ctx.unique_fac(p[0])
        and (ctx.unique_aliases.get(p[1]) or not ctx.item_aliases)
    ]
    ctx.rng.shuffle(pairs)
    return pairs


def _plan_conflicts(ctx: _Ctx, q) -> list[DocumentScenario]:
    docs: list[DocumentScenario] = []
    for pair in _unused_structured(ctx)[: q(QUOTAS["conflict"])]:
        ctx.used_pairs.add(pair)
        spec = _produces_assertion(ctx, "a1", pair[0], pair[1], lead_time="conflict")
        docs.append(
            _produces_doc(ctx, [spec], fid=pair[0], with_operates=0.0, distract_prob=0.2)
        )
    return docs


def _plan_negative_produces(ctx: _Ctx, count: int) -> list[DocumentScenario]:
    docs: list[DocumentScenario] = []
    for _ in range(count):
        pair = _absent_pair(ctx)
        if pair is None:
            break
        spec = AssertionSpec(
            key="a1",
            predicate=Predicate.PRODUCES,
            role=ScenarioRole.NEGATIVE,
            disposition=D.NEGATIVE_ASSERTION,
            surface_kind="produces_negative",
            subject=ctx.fac_ref(pair[0]),
            obj=ctx.item_ref(pair[1], code_prob=0.1),
            polarity=Polarity.NEGATIVE,
            notes="Explicit denial of a production relationship absent from the reference",
        )
        layout = "bulletin" if ctx.rng.random() < 0.5 else "announcement"
        docs.append(_make_doc(ctx, layout=layout, pub=ctx.random_pub_date(), assertions=[spec]))
    return docs


def _plan_planned_conditional(ctx: _Ctx, q) -> list[DocumentScenario]:
    total = q(QUOTAS["conditional"])
    docs: list[DocumentScenario] = []
    for i in range(total):
        pair = _absent_pair(ctx)
        if pair is None:
            break
        planned = i % 2 == 0
        spec = AssertionSpec(
            key="a1",
            predicate=Predicate.PRODUCES,
            role=ScenarioRole.CONDITIONAL,
            disposition=D.PLANNED_OR_CONDITIONAL,
            surface_kind="produces_planned" if planned else "produces_conditional",
            subject=ctx.fac_ref(pair[0]),
            obj=ctx.item_ref(pair[1], code_prob=0.1),
            modality=Modality.PLANNED if planned else Modality.CONDITIONAL,
            temporal=TemporalScope.FUTURE,
            attributes={"lead_time_days": None, "lead_time_status": "missing"},
        )
        layout = "announcement" if planned else ("bulletin" if ctx.rng.random() < 0.6 else "announcement")
        docs.append(_make_doc(ctx, layout=layout, pub=ctx.random_pub_date(), assertions=[spec]))
    return docs


def _plan_ambiguous(ctx: _Ctx, q) -> list[DocumentScenario]:
    total = q(QUOTAS["ambiguous"])
    plan = ["facility", "item", "facility", "item", "unknown_facility", "unknown_item"]
    plan = (plan * ceil(total / len(plan)))[:total]
    docs: list[DocumentScenario] = []
    pairs = _unused_structured(ctx)

    def take(pred) -> tuple[str, str] | None:
        for p in pairs:
            if p not in ctx.used_pairs and pred(p):
                ctx.used_pairs.add(p)
                return p
        return None

    for kind in plan:
        spec: AssertionSpec | None = None
        if kind == "facility":
            multi_cities = {c for c, ids in ctx.facilities_by_city.items() if len(ids) >= 2}
            pair = take(lambda p: ctx.fac[p[0]].city in multi_cities)
            if pair is not None:
                city = ctx.fac[pair[0]].city
                noun = ctx.rng.choice(["plant", "facility", "site"])
                ref = EntityRef(
                    MentionEntityType.FACILITY,
                    f"the {city} {noun}",
                    None,
                    "ambiguous",
                    tuple(sorted(ctx.facilities_by_city[city])),
                    underlying_id=pair[0],
                )
                spec = _produces_assertion(
                    ctx, "a1", pair[0], pair[1], fac=ref, role=ScenarioRole.AMBIGUOUS,
                    notes="City-only facility reference shared by several facilities",
                )
        elif kind == "item":
            pair = take(
                lambda p: any(
                    form in ctx.ambiguous_aliases for form in ctx.item_aliases.get(p[1], [])
                )
            )
            if pair is not None:
                form = next(f for f in ctx.item_aliases[pair[1]] if f in ctx.ambiguous_aliases)
                ref = EntityRef(
                    MentionEntityType.ITEM,
                    form,
                    None,
                    "ambiguous",
                    tuple(ctx.ambiguous_aliases[form]),
                    underlying_id=pair[1],
                )
                spec = _produces_assertion(
                    ctx, "a1", pair[0], pair[1], item=ref, role=ScenarioRole.AMBIGUOUS,
                    notes="Generic product noun shared by several catalog items",
                )
        elif kind == "unknown_facility":
            pair = take(lambda p: True)
            if pair is not None:
                name = _invented_facility(ctx)
                ref = EntityRef(MentionEntityType.FACILITY, name, None, "no_match")
                spec = AssertionSpec(
                    key="a1",
                    predicate=Predicate.PRODUCES,
                    role=ScenarioRole.AMBIGUOUS,
                    disposition=D.UNRESOLVED_ENTITY,
                    surface_kind="produces_new",
                    subject=ref,
                    obj=ctx.item_ref(pair[1], code_prob=0.0),
                    attributes={"lead_time_days": ctx.rng.randint(7, 40), "lead_time_status": "stated"},
                    notes="Facility not present in the reference catalog",
                )
        else:  # unknown_item
            pair = take(lambda p: True)
            if pair is not None:
                item_name = T.pick(ctx.rng, T.UNKNOWN_ITEMS)
                spec = AssertionSpec(
                    key="a1",
                    predicate=Predicate.PRODUCES,
                    role=ScenarioRole.AMBIGUOUS,
                    disposition=D.UNRESOLVED_ENTITY,
                    surface_kind="produces_new",
                    subject=ctx.fac_ref(pair[0]),
                    obj=EntityRef(MentionEntityType.ITEM, item_name, None, "no_match"),
                    attributes={"lead_time_days": None, "lead_time_status": "missing"},
                    notes="Item not present in the reference catalog",
                )
        if spec is not None:
            docs.append(
                _make_doc(
                    ctx,
                    layout="announcement" if ctx.rng.random() < 0.6 else "bulletin",
                    pub=ctx.random_pub_date(),
                    assertions=[spec],
                )
            )
    return docs


def _invented_facility(ctx: _Ctx) -> str:
    existing = {f.name for f in ctx.reference.facilities}
    for _ in range(100):
        name = (
            f"{T.pick(ctx.rng, T.UNKNOWN_FACILITY_ROOTS)} "
            f"{T.pick(ctx.rng, T.UNKNOWN_FACILITY_PLACES)} "
            f"{T.pick(ctx.rng, T.UNKNOWN_FACILITY_KINDS)}"
        )
        if name not in existing:
            return name
    return "Zephyr Hollow Works"


def _plan_distractor_docs(ctx: _Ctx, q) -> list[DocumentScenario]:
    total = q(QUOTAS["distractor"])
    kinds = ["investment", "denial", "future_possible", "unrelated", "historical", "denial", "future_possible", "investment"]
    kinds = (kinds * ceil(total / len(kinds)))[:total]
    safe_facilities = sorted(
        fid for fid in ctx.fac if ctx.unique_fac(fid) and fid not in ctx.facilities_with_incident
    )
    types = sorted(IncidentType, key=lambda t: t.value)
    docs: list[DocumentScenario] = []
    for kind in kinds:
        fid = ctx.rng.choice(safe_facilities)
        fac = ctx.fac_ref(fid)
        itype = ctx.rng.choice(types)
        if kind in ("investment", "unrelated"):
            docs.append(
                _make_doc(
                    ctx,
                    layout="announcement" if kind == "investment" else "bulletin",
                    pub=ctx.random_pub_date(),
                    assertions=[],
                    doc_kind=kind,
                    ambient=[fac],
                )
            )
        elif kind == "denial":
            spec = AssertionSpec(
                key="a1",
                predicate=Predicate.AFFECTS,
                role=ScenarioRole.DISTRACTOR,
                disposition=D.REJECTED_OR_UNENDORSED,
                surface_kind="affects_rejected",
                event_key="ev1",
                obj=fac,
                stance=SourceStance.REJECTED,
                notes="Rumored disruption explicitly rejected by the document",
            )
            docs.append(
                _make_doc(
                    ctx,
                    layout="bulletin",
                    pub=ctx.random_pub_date(),
                    assertions=[spec],
                    events=[EventSpec("ev1", itype, None, None)],
                )
            )
        elif kind == "future_possible":
            spec = AssertionSpec(
                key="a1",
                predicate=Predicate.AFFECTS,
                role=ScenarioRole.DISTRACTOR,
                disposition=D.POSSIBLE_ONLY,
                surface_kind="affects_possible",
                event_key="ev1",
                obj=fac,
                modality=Modality.POSSIBLE,
                temporal=TemporalScope.FUTURE,
                notes="Possible future disruption without a governing condition",
            )
            docs.append(
                _make_doc(
                    ctx,
                    layout="bulletin",
                    pub=ctx.random_pub_date(),
                    assertions=[spec],
                    events=[EventSpec("ev1", itype, None, None)],
                )
            )
        else:  # historical: production retired years ago
            pair = _absent_pair(ctx, avoid_incident_facilities=True)
            if pair is None:
                continue
            year = str(ctx.as_of.year - ctx.rng.randint(2, 5))
            fac_h = ctx.fac_ref(pair[0])
            item_h = ctx.item_ref(pair[1], code_prob=0.0)
            hist = AssertionSpec(
                key="a1",
                predicate=Predicate.PRODUCES,
                role=ScenarioRole.DISTRACTOR,
                disposition=D.HISTORICAL_NOT_CURRENT,
                surface_kind="produces_historical",
                subject=fac_h,
                obj=item_h,
                temporal=TemporalScope.HISTORICAL,
                attributes={
                    "lead_time_days": None,
                    "lead_time_status": "missing",
                    "ceased_as_of": year,
                    "ceased_as_of_precision": "year",
                },
            )
            neg = AssertionSpec(
                key="a2",
                predicate=Predicate.PRODUCES,
                role=ScenarioRole.DISTRACTOR,
                disposition=D.NEGATIVE_ASSERTION,
                surface_kind="produces_no_longer",
                subject=fac_h,
                obj=item_h,
                polarity=Polarity.NEGATIVE,
                notes="Production discontinued; current-time denial",
            )
            docs.append(
                _make_doc(
                    ctx,
                    layout="announcement",
                    pub=ctx.random_pub_date(),
                    assertions=[hist, neg],
                    extra_tags=["historical_production"],
                )
            )
    return docs


def _plan_filler(ctx: _Ctx, needed: int, spare_incidents: list[str]) -> list[DocumentScenario]:
    """Extra valid-assertion documents (corroboration PRODUCES / structured AFFECTS)."""
    docs: list[DocumentScenario] = []
    pairs = _unused_structured(ctx)
    groups = _group_by_facility(pairs)
    n_aff = min(len(spare_incidents), needed // 4)
    for inc_id in spare_incidents[:n_aff]:
        inc = ctx.inc[inc_id]
        fids = sorted(ctx.inc_facilities[inc_id])[:1]
        ref = ctx.fac_ref(fids[0])
        spec = AssertionSpec(
            key="a1",
            predicate=Predicate.AFFECTS,
            role=ScenarioRole.CORROBORATION,
            disposition=_finalize(D.ELIGIBLE_RELATIONSHIP_CORROBORATION, ref),
            surface_kind="affects_reported",
            event_key="ev1",
            obj=ref,
            notes="Incident already observable in the structured risk source",
        )
        ev = EventSpec("ev1", inc.type, inc.status, inc.start_date, reference_incident_id=inc_id)
        layout = "report" if ctx.rng.random() < 0.5 else "bulletin"
        docs.append(
            _make_doc(
                ctx,
                layout=layout,
                pub=inc.start_date + timedelta(days=ctx.rng.randint(0, 6)),
                assertions=[spec],
                events=[ev],
                distractors=_distractors(ctx, 1) if layout == "report" else [],
            )
        )
        if len(docs) >= needed:
            return docs
    for group in groups:
        if len(docs) >= needed:
            break
        specs = []
        for k, pair in enumerate(group[:2], start=1):
            ctx.used_pairs.add(pair)
            mode = "stated" if ctx.rng.random() < 0.6 else "missing"
            specs.append(_produces_assertion(ctx, f"a{k}", pair[0], pair[1], lead_time=mode))
        docs.append(_produces_doc(ctx, specs, fid=group[0][0], with_operates=0.4))
    return docs


# ---------------------------------------------------------------------------
# Titles and public planner
# ---------------------------------------------------------------------------


def _assign_title(ctx: _Ctx, doc: DocumentScenario) -> None:
    rng = ctx.rng
    if doc.doc_kind in ("investment", "unrelated"):
        fac = doc.ambient_entities[0].surface
        doc.title = T.ucfirst(T.pick(rng, T.TITLES[doc.doc_kind]).format(facility=fac))
        return
    primary = next((a for a in doc.assertions if a.predicate != Predicate.OPERATES), doc.assertions[0])
    kind = primary.surface_kind
    fields: dict[str, str] = {"facility": "", "item": "", "label": "", "label_lower": ""}
    if primary.predicate == Predicate.AFFECTS:
        fields["facility"] = primary.obj.surface
        ev = next((e for e in doc.events if e.key == primary.event_key), None)
        n_fac = len({a.obj.surface for a in doc.assertions if a.predicate == Predicate.AFFECTS and a.polarity == Polarity.POSITIVE})
        if kind == "affects_reported":
            if len(doc.events) > 1 or n_fac > 1:
                tkind = "affects_multi"
            elif ev is not None and ev.incident_type is not None:
                tkind = "affects_typed"
                label = T.pick(rng, T.TYPE_LABELS[ev.incident_type])
                fields["label"] = label
                fields["label_lower"] = label.lower()
            else:
                tkind = "affects_untyped"
        else:
            tkind = kind
    else:
        fields["facility"] = primary.subject.surface if primary.subject else ""
        fields["item"] = primary.obj.surface
        tkind = "multi" if len([a for a in doc.assertions if a.predicate == Predicate.PRODUCES]) > 1 else kind
        if tkind == "produces_no_longer":
            tkind = "produces_historical"
    template = T.pick(rng, T.TITLES[tkind])
    doc.title = T.ucfirst(template.format(**fields))


def plan_scenarios(
    *,
    reference: Dataset,
    coverage: SourceCoverageManifest,
    rng: Random,
    target_documents: int = 110,
    item_aliases: dict[str, list[str]] | None = None,
    as_of_date: date = date(2026, 6, 1),
    structured_produces: set[tuple[str, str]] | None = None,
    structured_incident_ids: set[str] | None = None,
) -> list[DocumentScenario]:
    """Plan ``~target_documents`` document scenarios (text-free, fully gold-labelled).

    ``structured_produces`` / ``structured_incident_ids`` default to the reference
    facts that remain observable in structured sources under ``coverage``.
    """
    ctx = _Ctx(
        reference=reference,
        coverage=coverage,
        rng=rng,
        as_of=as_of_date,
        item_aliases=item_aliases or {},
        structured_produces=(
            set(structured_produces)
            if structured_produces is not None
            else coverage.structured_produces(reference)
        ),
        structured_incident_ids=(
            set(structured_incident_ids)
            if structured_incident_ids is not None
            else coverage.structured_incident_ids(reference)
        ),
    )
    scale = target_documents / BASE_TARGET

    def q(n: int) -> int:
        return max(1, round(n * scale))

    groups: dict[str, list[DocumentScenario]] = {}
    affects_docs, n_neg_affects = _plan_affects_docs(ctx, q)
    groups["affects"] = affects_docs
    groups["doc_only_produces"] = _plan_doc_only_produces(ctx, q)
    groups["corroboration"] = _plan_corroboration(ctx, q)
    groups["conflict"] = _plan_conflicts(ctx, q)
    groups["negative"] = _plan_negative_produces(ctx, max(0, q(QUOTAS["negative"]) - n_neg_affects))
    groups["conditional"] = _plan_planned_conditional(ctx, q)
    groups["ambiguous"] = _plan_ambiguous(ctx, q)
    groups["distractor"] = _plan_distractor_docs(ctx, q)

    docs = [d for g in groups.values() for d in g]
    if len(docs) < target_documents:
        spare = sorted(
            iid
            for iid in ctx.structured_incident_ids
            if iid in ctx.inc
            and ctx.inc_facilities.get(iid)
            and ctx.inc[iid].start_date is not None
            and ctx.inc[iid].start_date <= ctx.as_of
        )
        ctx.rng.shuffle(spare)
        docs.extend(_plan_filler(ctx, target_documents - len(docs), spare))

    # Trim surplus from the least critical families first.
    trim_order = ["corroboration", "doc_only_produces", "distractor", "conditional", "negative", "conflict"]
    while len(docs) > target_documents:
        for name in trim_order:
            candidates = [d for d in groups.get(name, []) if d in docs]
            if candidates:
                docs.remove(candidates[-1])
                break
        else:
            docs.pop()

    ctx.rng.shuffle(docs)
    docs.sort(key=lambda d: d.publication_date)
    for i, doc in enumerate(docs, start=1):
        doc.doc_id = f"GDOC{i:03d}"
        doc.source_name = T.pick(ctx.rng, T.SOURCE_NAMES[doc.document_type])
        _assign_title(ctx, doc)
    return docs


def scenario_counts(scenarios: list[DocumentScenario]) -> dict[str, int]:
    """Document counts per scenario tag (for stats and sanity checks)."""
    counter: Counter[str] = Counter()
    for sc in scenarios:
        for tag in sc.scenarios:
            counter[tag] += 1
    return dict(sorted(counter.items()))
