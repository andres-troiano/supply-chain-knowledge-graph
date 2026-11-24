"""Extraction evaluation metrics (raw vs grounded, slices, evidence)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from supply_chain_kg.evaluation.extraction.alignment import (
    DEFAULT_IOU_THRESHOLD,
    align_assertions,
    align_events,
    align_mentions,
    evidence_iou,
)
from supply_chain_kg.knowledge_extraction.grounding import GroundingResult
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    EntityMention,
    ExtractedIncident,
    ProducesAttributes,
)
from supply_chain_kg.evaluation.document_corpus.annotations import DocumentExtractionGold


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        # No predictions: vacuously precise (including empty/empty → 1.0).
        return 1.0 if denom == 0 else self.tp / denom

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        # No gold: vacuously complete.
        return 1.0 if denom == 0 else self.tp / denom

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        if (p + r) == 0:
            return 0.0
        return 2 * p * r / (p + r)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
        }


def _safe_f1(counts: Counts) -> float:
    return 0.0 if counts.f1 is None else counts.f1


@dataclass
class DocumentExtractionMetrics:
    document_id: str
    availability: str
    mention_strict: Counts = field(default_factory=Counts)
    mention_relaxed: Counts = field(default_factory=Counts)
    local_entity: Counts = field(default_factory=Counts)
    event: Counts = field(default_factory=Counts)
    relation: Counts = field(default_factory=Counts)
    qualified_assertion: Counts = field(default_factory=Counts)
    quote_validity: dict[str, Any] = field(default_factory=dict)
    evidence_overlap: dict[str, Any] = field(default_factory=dict)
    attribute_scores: dict[str, Any] = field(default_factory=dict)
    rejection_counts: dict[str, int] = field(default_factory=dict)
    alignment_details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AggregateExtractionMetrics:
    layer: Literal["raw", "grounded"]
    documents: int = 0
    available_documents: int = 0
    operational_failures: int = 0
    mention_strict: Counts = field(default_factory=Counts)
    mention_relaxed: Counts = field(default_factory=Counts)
    local_entity: Counts = field(default_factory=Counts)
    event: Counts = field(default_factory=Counts)
    relation: Counts = field(default_factory=Counts)
    qualified_assertion: Counts = field(default_factory=Counts)
    quote_valid: int = 0
    quote_total: int = 0
    ambiguous_quotes: int = 0
    per_document: list[DocumentExtractionMetrics] = field(default_factory=list)
    slice_metrics: dict[str, Counts] = field(default_factory=dict)
    attribute_aggregates: dict[str, Any] = field(default_factory=dict)

    def summary_row(self) -> dict[str, Any]:
        qv = None if self.quote_total == 0 else self.quote_valid / self.quote_total
        avail = None if self.documents == 0 else self.available_documents / self.documents
        attrs = self.attribute_aggregates
        return {
            "layer": self.layer,
            "documents": self.documents,
            "mention_tp": self.mention_relaxed.tp,
            "mention_fp": self.mention_relaxed.fp,
            "mention_fn": self.mention_relaxed.fn,
            "mention_f1_strict": self.mention_strict.f1,
            "mention_f1_relaxed": self.mention_relaxed.f1,
            "event_tp": self.event.tp,
            "event_fp": self.event.fp,
            "event_fn": self.event.fn,
            "event_f1": self.event.f1,
            "relation_tp": self.relation.tp,
            "relation_fp": self.relation.fp,
            "relation_fn": self.relation.fn,
            "relation_f1": self.relation.f1,
            "qualified_tp": self.qualified_assertion.tp,
            "qualified_fp": self.qualified_assertion.fp,
            "qualified_fn": self.qualified_assertion.fn,
            "qualified_assertion_f1": self.qualified_assertion.f1,
            "quote_validity": qv,
            "doc_availability": avail,
            "operational_failures": self.operational_failures,
            "event_type_original_acc": (attrs.get("event_type_original") or {}).get(
                "accuracy_on_aligned"
            ),
            "event_type_normalized_acc": (attrs.get("event_type_normalized") or {}).get(
                "accuracy_on_aligned"
            ),
            "event_type_aligned": (attrs.get("event_type_original") or {}).get("aligned"),
        }


def _add_counts(dst: Counts, src: Counts) -> None:
    dst.tp += src.tp
    dst.fp += src.fp
    dst.fn += src.fn


def evaluate_document_extraction(
    *,
    document_id: str,
    gold: DocumentExtractionGold,
    predicted_mentions: list[EntityMention],
    predicted_events: list[ExtractedIncident],
    predicted_assertions: list[Assertion],
    availability: str,
    grounding: GroundingResult | None = None,
    iou_threshold: float = DEFAULT_IOU_THRESHOLD,
) -> DocumentExtractionMetrics:
    """Evaluate one document's extraction against gold (document-local)."""
    metrics = DocumentExtractionMetrics(document_id=document_id, availability=availability)

    # Operational failure: count all gold as FN for end-to-end coverage; no invented preds
    if availability == "operational_failure":
        metrics.mention_strict = Counts(fn=len(gold.mentions))
        metrics.mention_relaxed = Counts(fn=len(gold.mentions))
        metrics.event = Counts(fn=len(gold.events))
        metrics.relation = Counts(fn=len(gold.assertions))
        metrics.qualified_assertion = Counts(fn=len(gold.assertions))
        return metrics

    mention_align = align_mentions(
        predicted_mentions, gold.mentions, iou_threshold=iou_threshold
    )
    metrics.mention_strict = Counts(
        tp=len(mention_align.strict_pairs),
        fp=len(predicted_mentions) - len(mention_align.strict_pairs),
        fn=len(gold.mentions) - len(mention_align.strict_pairs),
    )
    metrics.mention_relaxed = Counts(
        tp=len(mention_align.relaxed_pairs),
        fp=len(predicted_mentions) - len(mention_align.relaxed_pairs),
        fn=len(gold.mentions) - len(mention_align.relaxed_pairs),
    )

    # Document-local entity clusters (gold clusters recovered via relaxed mention map)
    gold_clusters = set(mention_align.gold_to_local_entity.values())
    pred_clusters = set()
    for pid, gid in mention_align.relaxed_pairs:
        pred_clusters.add(mention_align.gold_to_local_entity[gid])
    # Unmatched predicted clusters count as FP entities
    unmatched_pred_mentions = [
        m
        for m in predicted_mentions
        if m.mention_id not in mention_align.pred_to_gold_relaxed
    ]
    unmatched_pred_clusters = {
        mention_align.pred_to_local_entity.get(m.mention_id, m.mention_id)
        for m in unmatched_pred_mentions
    }
    metrics.local_entity = Counts(
        tp=len(pred_clusters),
        fp=len(unmatched_pred_clusters),
        fn=len(gold_clusters) - len(pred_clusters),
    )

    event_align = align_events(predicted_events, gold.events)
    metrics.event = Counts(
        tp=len(event_align.pairs),
        fp=len(predicted_events) - len(event_align.pairs),
        fn=len(gold.events) - len(event_align.pairs),
    )

    assertion_align = align_assertions(
        predicted_assertions,
        gold.assertions,
        mention_alignment=mention_align,
        event_alignment=event_align,
        gold_local_entities=mention_align.gold_to_local_entity,
    )
    metrics.relation = Counts(
        tp=len(assertion_align.relation_pairs),
        fp=len(predicted_assertions) - len(assertion_align.relation_pairs),
        fn=len(gold.assertions) - len(assertion_align.relation_pairs),
    )
    metrics.qualified_assertion = Counts(
        tp=len(assertion_align.qualified_pairs),
        fp=len(predicted_assertions) - len(assertion_align.qualified_pairs),
        fn=len(gold.assertions) - len(assertion_align.qualified_pairs),
    )

    # Quote validity / evidence overlap on assertions.
    # Exact quote presence is structural validity only — not semantic entailment.
    valid_quotes = 0
    total_quotes = 0
    overlaps: list[float] = []
    gold_by_id = {a.assertion_id: a for a in gold.assertions}
    for pred_id, gold_id in assertion_align.relation_pairs:
        pred_a = next(a for a in predicted_assertions if a.assertion_id == pred_id)
        gold_a = gold_by_id[gold_id]
        for span in pred_a.evidence_spans:
            total_quotes += 1
            valid_quotes += 1  # grounded spans are structurally valid by construction
        overlaps.append(evidence_iou(pred_a.evidence_spans, gold_a.evidence_spans))
    # Count predicted assertion spans even if unmatched
    for a in predicted_assertions:
        if a.assertion_id not in assertion_align.pred_to_gold_relation:
            total_quotes += len(a.evidence_spans)
            valid_quotes += len(a.evidence_spans)

    ambiguous = 0
    missing_quotes = 0
    invalid_quotes = 0
    rejected_evidence = 0
    rejected: dict[str, int] = {}
    if grounding is not None:
        ambiguous = len(grounding.ambiguities)
        for r in grounding.rejected:
            rejected[r.reason_code] = rejected.get(r.reason_code, 0) + 1
            code = r.reason_code
            if "ambiguous_quote" in code:
                ambiguous += 0  # already counted via ambiguities list
            elif "missing_quote" in code or code.endswith("missing_evidence"):
                missing_quotes += 1
            elif "invalid" in code and "evidence" in code:
                invalid_quotes += 1
            elif "evidence" in code or "quote" in code:
                rejected_evidence += 1

    metrics.quote_validity = {
        "valid": valid_quotes,
        "invalid": invalid_quotes,
        "ambiguous": ambiguous,
        "missing": missing_quotes,
        "rejected_evidence": rejected_evidence,
        "total": total_quotes,
        "rate": None if total_quotes == 0 else valid_quotes / total_quotes,
        "ambiguous_locations": ambiguous,
        "semantic_entailment_inferred": False,
        "note": (
            "Quote validity measures exact textual occurrence only; "
            "it does not imply semantic support or entailment."
        ),
    }
    metrics.evidence_overlap = {
        "mean_iou": None if not overlaps else sum(overlaps) / len(overlaps),
        "aligned_assertions": len(overlaps),
    }
    metrics.rejection_counts = rejected
    metrics.attribute_scores = _attribute_metrics(
        predicted_assertions,
        gold.assertions,
        assertion_align.pred_to_gold_relation,
        event_align.pred_to_gold,
        predicted_events,
        gold.events,
    )
    metrics.alignment_details = {
        "mention_strict_pairs": mention_align.strict_pairs,
        "mention_relaxed_pairs": mention_align.relaxed_pairs,
        "event_pairs": event_align.pairs,
        "relation_pairs": assertion_align.relation_pairs,
        "qualified_pairs": assertion_align.qualified_pairs,
    }
    return metrics


def _attribute_metrics(
    pred_assertions: list[Assertion],
    gold_assertions: list[Assertion],
    relation_map: dict[str, str],
    event_map: dict[str, str],
    pred_events: list[ExtractedIncident],
    gold_events: list[ExtractedIncident],
) -> dict[str, Any]:
    fields = ["polarity", "modality", "temporal_scope", "source_stance"]
    out: dict[str, Any] = {}
    gold_by_id = {a.assertion_id: a for a in gold_assertions}
    pred_by_id = {a.assertion_id: a for a in pred_assertions}
    pairs = [
        (pred_by_id[pid], gold_by_id[gid])
        for pid, gid in relation_map.items()
        if pid in pred_by_id and gid in gold_by_id
    ]
    for field_name in fields:
        correct = sum(1 for p, g in pairs if getattr(p, field_name) == getattr(g, field_name))
        out[field_name] = {
            "correct": correct,
            "aligned": len(pairs),
            "gold_total": len(gold_assertions),
            "aligned_proportion": None
            if not gold_assertions
            else len(pairs) / len(gold_assertions),
            "accuracy_on_aligned": None if not pairs else correct / len(pairs),
        }

    attr_correct = sum(
        1 for p, g in pairs if (p.attributed_to or None) == (g.attributed_to or None)
    )
    out["attribution"] = {
        "correct": attr_correct,
        "aligned": len(pairs),
        "accuracy_on_aligned": None if not pairs else attr_correct / len(pairs),
    }

    lt_correct = 0
    lt_relevant = 0
    lt_stated_gold = 0
    for p, g in pairs:
        if g.predicate.value != "PRODUCES":
            continue
        g_attrs = g.relationship_attributes
        p_attrs = p.relationship_attributes
        if not isinstance(g_attrs, ProducesAttributes):
            continue
        if g_attrs.lead_time_status == "stated":
            lt_stated_gold += 1
            lt_relevant += 1
            if (
                isinstance(p_attrs, ProducesAttributes)
                and p_attrs.lead_time_days == g_attrs.lead_time_days
                and p_attrs.lead_time_status == "stated"
            ):
                lt_correct += 1
        elif g_attrs.lead_time_status == "missing":
            lt_relevant += 1
            if isinstance(p_attrs, ProducesAttributes) and p_attrs.lead_time_status == "missing":
                lt_correct += 1
    out["lead_time"] = {
        "correct": lt_correct,
        "relevant_aligned": lt_relevant,
        "stated_gold_aligned": lt_stated_gold,
        "accuracy_on_aligned": None if not lt_relevant else lt_correct / lt_relevant,
    }

    gold_events_by_id = {e.local_event_id: e for e in gold_events}
    pred_events_by_id = {e.local_event_id: e for e in pred_events}
    for field_name in ("event_type", "occurrence_date", "reported_status"):
        correct = 0
        aligned = 0
        for pid, gid in event_map.items():
            if pid not in pred_events_by_id or gid not in gold_events_by_id:
                continue
            aligned += 1
            if getattr(pred_events_by_id[pid], field_name) == getattr(
                gold_events_by_id[gid], field_name
            ):
                correct += 1
        out[f"event_{field_name}"] = {
            "correct": correct,
            "aligned": aligned,
            "gold_total": len(gold_events),
            "aligned_proportion": None if not gold_events else aligned / len(gold_events),
            "accuracy_on_aligned": None if not aligned else correct / aligned,
        }

    # Original vs normalized incident-type accuracy (same aligned event pairs).
    # Normalization is deterministic and gold-free; apply at eval time so raw
    # and grounded layers share the same definition.
    from supply_chain_kg.knowledge_extraction.incident_type_normalize import (
        normalize_incident_type,
    )

    orig_correct = 0
    norm_correct = 0
    norm_applicable = 0
    aligned_events = 0
    for pid, gid in event_map.items():
        if pid not in pred_events_by_id or gid not in gold_events_by_id:
            continue
        aligned_events += 1
        pred_e = pred_events_by_id[pid]
        gold_e = gold_events_by_id[gid]
        if pred_e.event_type == gold_e.event_type:
            orig_correct += 1
        norm = normalize_incident_type(pred_e.event_type)
        if norm.normalized is not None:
            norm_applicable += 1
            if norm.normalized == gold_e.event_type:
                norm_correct += 1
    out["event_type_original"] = {
        "correct": orig_correct,
        "aligned": aligned_events,
        "gold_total": len(gold_events),
        "aligned_proportion": None if not gold_events else aligned_events / len(gold_events),
        "accuracy_on_aligned": None if not aligned_events else orig_correct / aligned_events,
    }
    out["event_type_normalized"] = {
        "correct": norm_correct,
        "aligned": aligned_events,
        "normalization_applicable": norm_applicable,
        "gold_total": len(gold_events),
        "aligned_proportion": None if not gold_events else aligned_events / len(gold_events),
        "accuracy_on_aligned": None if not aligned_events else norm_correct / aligned_events,
        "accuracy_when_normalized": (
            None if not norm_applicable else norm_correct / norm_applicable
        ),
    }
    return out


def evaluate_extraction_result(
    result: ExtractionResult,
    gold: DocumentExtractionGold,
    *,
    layer: Literal["raw", "grounded"] = "grounded",
) -> DocumentExtractionMetrics:
    if layer == "grounded":
        if result.grounded is None or result.availability == "operational_failure":
            return evaluate_document_extraction(
                document_id=result.document_id,
                gold=gold,
                predicted_mentions=[],
                predicted_events=[],
                predicted_assertions=[],
                availability=result.availability,
                grounding=result.grounded,
            )
        g = result.grounded
        return evaluate_document_extraction(
            document_id=result.document_id,
            gold=gold,
            predicted_mentions=g.mentions,
            predicted_events=g.events,
            predicted_assertions=g.assertions,
            availability=result.availability,
            grounding=g,
        )
    # Raw layer: convert raw to temporary grounded-like structures without dropping invalids
    # For raw metrics we evaluate identifiable components; invalid refs still count as FP.
    from supply_chain_kg.knowledge_extraction.models import Document
    from supply_chain_kg.knowledge_extraction.grounding import ground_raw_extraction

    # Raw evaluation keeps rejected predictions visible by grounding with preservation
    # and also counting rejected assertion payloads as unmatched FPs.
    if result.raw is None:
        return evaluate_document_extraction(
            document_id=result.document_id,
            gold=gold,
            predicted_mentions=[],
            predicted_events=[],
            predicted_assertions=[],
            availability="operational_failure",
        )
    # Use grounded accepted + synthesize FP placeholders from rejected assertion payloads
    grounded = result.grounded
    mentions = list(grounded.mentions) if grounded else []
    events = list(grounded.events) if grounded else []
    assertions = list(grounded.assertions) if grounded else []
    metrics = evaluate_document_extraction(
        document_id=result.document_id,
        gold=gold,
        predicted_mentions=mentions,
        predicted_events=events,
        predicted_assertions=assertions,
        availability=result.availability,
        grounding=grounded,
    )
    # Inflate FP for rejected assertion components that never entered grounded set
    if grounded:
        rejected_assertions = sum(
            1 for r in grounded.rejected if r.component_kind == "assertion"
        )
        metrics.relation.fp += rejected_assertions
        metrics.qualified_assertion.fp += rejected_assertions
        metrics.rejection_counts = {
            **metrics.rejection_counts,
            "raw_rejected_assertions_as_fp": rejected_assertions,
        }
        # Raw quote validity: check raw evidence quotes for exact occurrence
        raw_valid = 0
        raw_missing = 0
        raw_ambiguous = 0
        raw_total = 0
        # Reconstruct quotes from raw extraction when present
        if result.raw is not None:
            # Caller may not pass Document; use quote occurrence relative to
            # grounded document via rejection/ambiguity side channels when needed.
            for a in result.raw.assertions:
                for q in a.evidence_quotes:
                    raw_total += 1
            raw_ambiguous = len(grounded.ambiguities)
            raw_missing = sum(
                1
                for r in grounded.rejected
                if "missing" in r.reason_code and "quote" in r.reason_code
                or r.reason_code in {"missing_quote", "assertion_rejected_invalid_evidence"}
            )
            raw_invalid = sum(
                1
                for r in grounded.rejected
                if "invalid" in r.reason_code and "evidence" in r.reason_code
            )
            # Accepted grounded quotes are a lower bound on raw-valid exact matches
            raw_valid = int(metrics.quote_validity.get("valid") or 0)
            metrics.quote_validity = {
                **metrics.quote_validity,
                "layer": "raw",
                "raw_quote_total": raw_total,
                "raw_quote_valid_accepted": raw_valid,
                "raw_quote_ambiguous": raw_ambiguous,
                "raw_quote_missing_or_invalid": raw_missing + raw_invalid,
                "raw_quote_rejected_evidence": raw_missing + raw_invalid,
                "semantic_entailment_inferred": False,
            }
    return metrics


def aggregate_metrics(
    docs: list[DocumentExtractionMetrics],
    *,
    layer: Literal["raw", "grounded"],
) -> AggregateExtractionMetrics:
    agg = AggregateExtractionMetrics(layer=layer)
    for d in docs:
        agg.documents += 1
        agg.per_document.append(d)
        if d.availability in {"available", "empty_success", "partial"}:
            agg.available_documents += 1
        if d.availability == "operational_failure":
            agg.operational_failures += 1
        _add_counts(agg.mention_strict, d.mention_strict)
        _add_counts(agg.mention_relaxed, d.mention_relaxed)
        _add_counts(agg.local_entity, d.local_entity)
        _add_counts(agg.event, d.event)
        _add_counts(agg.relation, d.relation)
        _add_counts(agg.qualified_assertion, d.qualified_assertion)
        qv = d.quote_validity
        agg.quote_valid += int(qv.get("valid") or 0)
        agg.quote_total += int(qv.get("total") or 0)
        agg.ambiguous_quotes += int(qv.get("ambiguous_locations") or 0)
        # Aggregate attribute / event-type scores across documents
        for key, payload in (d.attribute_scores or {}).items():
            if not isinstance(payload, dict):
                continue
            bucket = agg.attribute_aggregates.setdefault(
                key,
                {
                    "correct": 0,
                    "aligned": 0,
                    "normalization_applicable": 0,
                    "gold_total": 0,
                },
            )
            bucket["correct"] += int(payload.get("correct") or 0)
            bucket["aligned"] += int(payload.get("aligned") or 0)
            bucket["normalization_applicable"] += int(
                payload.get("normalization_applicable") or 0
            )
            bucket["gold_total"] += int(payload.get("gold_total") or 0)
    for key, bucket in agg.attribute_aggregates.items():
        aligned = bucket.get("aligned") or 0
        correct = bucket.get("correct") or 0
        bucket["accuracy_on_aligned"] = None if not aligned else correct / aligned
        appl = bucket.get("normalization_applicable") or 0
        if appl:
            bucket["accuracy_when_normalized"] = correct / appl
    return agg


def prf(tp: int, fp: int, fn: int) -> Counts:
    return Counts(tp=tp, fp=fp, fn=fn)
