"""Linking and promotion evaluation metrics for M3.3."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import (
    IdentityStatus,
    IntegrationDisposition,
)
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.knowledge_construction.models import (
    ConstructionRunResult,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_extraction.corpus import partition_root
from supply_chain_kg.knowledge_extraction.models import Predicate


@dataclass
class Prf:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return 1.0 if self.tp + self.fp == 0 else self.tp / (self.tp + self.fp)

    @property
    def recall(self) -> float:
        return 1.0 if self.tp + self.fn == 0 else self.tp / (self.tp + self.fn)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 0.0 if p + r == 0 else 2 * p * r / (p + r)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
        }


def evaluate_linking(
    run: ConstructionRunResult,
    partition: str,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Evaluate accepted local-entity resolutions against gold mention identities.

    Uses mention-level gold: a local entity's accepted id is TP if any member
    mention has that canonical id as MATCH gold.
    """
    by_type: dict[str, Prf] = defaultdict(Prf)
    coverage = Counter()
    no_match_fa = 0
    no_match_total = 0
    amb_fa = 0
    amb_total = 0

    gold_by_doc: dict[str, dict[str, Any]] = {}
    for did in run.document_ids:
        bundle = load_annotation_bundle(
            partition_root(partition, root) / "annotations" / f"{did}.json"
        )
        gold_by_doc[did] = {i.mention_id: i for i in bundle.identities}

    mention_to_res = {}
    for r in run.entity_resolutions:
        for mid in r.mention_ids:
            mention_to_res[(r.document_id, mid)] = r

    # Also item resolutions from candidates
    for c in run.candidates:
        for ep in (c.subject, c.object):
            if ep.entity_type.lower() == "item" and ep.local_ref_kind == "mention":
                mention_to_res[(c.document_id, ep.local_ref_id)] = ep

    scored_mentions = set()
    for did, idmap in gold_by_doc.items():
        for mid, gold in idmap.items():
            etype = gold.entity_type.value
            coverage[etype] += 1
            pred = mention_to_res.get((did, mid))
            scored_mentions.add((did, mid))
            accepted_id = None
            status = None
            if pred is None:
                # unresolved by absence
                if gold.identity_status == IdentityStatus.MATCH:
                    by_type[etype].fn += 1
                continue
            if hasattr(pred, "selected_canonical_id"):
                accepted_id = pred.selected_canonical_id
                status = pred.resolution_status
            else:
                accepted_id = pred.canonical_id
                status = pred.resolution_status

            if gold.identity_status == IdentityStatus.NO_MATCH:
                no_match_total += 1
                if status == ResolutionStatus.ACCEPTED and accepted_id:
                    no_match_fa += 1
                    by_type[etype].fp += 1
                continue
            if gold.identity_status == IdentityStatus.AMBIGUOUS:
                amb_total += 1
                if status == ResolutionStatus.ACCEPTED and accepted_id:
                    amb_fa += 1
                    by_type[etype].fp += 1
                continue
            # MATCH
            if status in {ResolutionStatus.ACCEPTED, ResolutionStatus.ORACLE} and accepted_id:
                if accepted_id == gold.canonical_id:
                    by_type[etype].tp += 1
                else:
                    by_type[etype].fp += 1
                    by_type[etype].fn += 1
            else:
                by_type[etype].fn += 1

    return {
        "by_type": {k: v.as_dict() for k, v in by_type.items()},
        "no_match_false_acceptance_rate": (
            None if no_match_total == 0 else no_match_fa / no_match_total
        ),
        "no_match_total": no_match_total,
        "ambiguity_false_acceptance_rate": (
            None if amb_total == 0 else amb_fa / amb_total
        ),
        "ambiguity_total": amb_total,
        "gold_mention_coverage_denom": dict(coverage),
    }


def evaluate_promotion(
    run: ConstructionRunResult,
    partition: str,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Compare predicted dispositions and novel facts against gold."""
    disp_confusion: dict[str, Counter] = defaultdict(Counter)
    aligned = 0
    correct_disp = 0

    gold_facts = []
    for did in run.document_ids:
        bundle = load_annotation_bundle(
            partition_root(partition, root) / "annotations" / f"{did}.json"
        )
        elig = {e.assertion_id: e.disposition for e in bundle.eligibility}
        pred_by_aid = {
            c.assertion_id: c
            for c in run.candidates
            if c.document_id == did and c.promotion is not None
        }
        for aid, gold_disp in elig.items():
            pred = pred_by_aid.get(aid)
            if pred is None or pred.promotion is None:
                disp_confusion[gold_disp.value]["__missing_prediction__"] += 1
                continue
            aligned += 1
            pred_disp = pred.promotion.primary_disposition.value
            disp_confusion[gold_disp.value][pred_disp] += 1
            if pred_disp == gold_disp.value:
                correct_disp += 1
        for cf in bundle.canonical_facts:
            if cf.is_novel:
                gold_facts.append(cf)

    # Canonical novel fact comparison (edge identity)
    pred_edges = set()
    pred_qualified = set()
    for f in run.accepted_facts:
        edge = (f.predicate.value, f.subject_canonical_id, f.object_canonical_id)
        pred_edges.add(edge)
        if f.predicate == Predicate.PRODUCES:
            lt = f.relationship_attributes.get("lead_time_days")
            pred_qualified.add(edge + (lt,))
        elif f.predicate == Predicate.AFFECTS:
            attrs = f.incident_attributes or {}
            pred_qualified.add(
                edge
                + (
                    attrs.get("type"),
                    attrs.get("start_date"),
                    attrs.get("status"),
                )
            )

    gold_edges = set()
    gold_qualified = set()
    for g in gold_facts:
        edge = (g.predicate.value, g.subject_canonical_id, g.object_canonical_id)
        gold_edges.add(edge)
        if g.predicate == Predicate.PRODUCES:
            lt = (g.relationship_attributes or {}).get("lead_time_days")
            gold_qualified.add(edge + (lt,))
        elif g.predicate == Predicate.AFFECTS:
            attrs = g.incident_attributes or {}
            gold_qualified.add(
                edge
                + (
                    attrs.get("type"),
                    attrs.get("start_date"),
                    attrs.get("status"),
                )
            )

    edge_tp = len(pred_edges & gold_edges)
    edge_fp = len(pred_edges - gold_edges)
    edge_fn = len(gold_edges - pred_edges)
    qual_tp = len(pred_qualified & gold_qualified)
    qual_fp = len(pred_qualified - gold_qualified)
    qual_fn = len(gold_qualified - pred_qualified)

    def _rate(tp: int, fp: int) -> float | None:
        denom = tp + fp
        return None if denom == 0 else fp / denom

    def _recall(tp: int, fn: int) -> float | None:
        denom = tp + fn
        return None if denom == 0 else tp / denom

    # Disposition counts
    pred_disp_counts = Counter(
        c.promotion.primary_disposition.value
        for c in run.candidates
        if c.promotion is not None
    )

    return {
        "aligned_assertions": aligned,
        "disposition_accuracy": None if aligned == 0 else correct_disp / aligned,
        "disposition_confusion": {k: dict(v) for k, v in disp_confusion.items()},
        "predicted_disposition_counts": dict(pred_disp_counts),
        "novel_edge": Prf(tp=edge_tp, fp=edge_fp, fn=edge_fn).as_dict(),
        "novel_qualified": Prf(tp=qual_tp, fp=qual_fp, fn=qual_fn).as_dict(),
        "false_promotion_rate": _rate(edge_tp, edge_fp),
        "eligible_fact_recall": _recall(edge_tp, edge_fn),
        "false_promotion_rate_qualified": _rate(qual_tp, qual_fp),
        "eligible_fact_recall_qualified": _recall(qual_tp, qual_fn),
        "gold_novel_facts": len(gold_facts),
        "pred_accepted_facts": len(run.accepted_facts),
        "pred_affects": sum(1 for f in run.accepted_facts if f.predicate == Predicate.AFFECTS),
        "pred_produces": sum(1 for f in run.accepted_facts if f.predicate == Predicate.PRODUCES),
        "gold_affects": sum(1 for g in gold_facts if g.predicate == Predicate.AFFECTS),
        "gold_produces": sum(1 for g in gold_facts if g.predicate == Predicate.PRODUCES),
    }


def attribute_error_attribution(
    run: ConstructionRunResult,
    partition: str,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Attribute missed gold novel facts to first blocking reason (X2-oriented)."""
    first_blockers: Counter = Counter()
    concurrent: Counter = Counter()
    # Map gold fact → supporting assertion ids
    for did in run.document_ids:
        bundle = load_annotation_bundle(
            partition_root(partition, root) / "annotations" / f"{did}.json"
        )
        pred_by_aid = {
            c.assertion_id: c
            for c in run.candidates
            if c.document_id == did
        }
        accepted_edges = {
            (f.predicate.value, f.subject_canonical_id, f.object_canonical_id)
            for f in run.accepted_facts
        }
        for cf in bundle.canonical_facts:
            if not cf.is_novel:
                continue
            edge = (cf.predicate.value, cf.subject_canonical_id, cf.object_canonical_id)
            if edge in accepted_edges:
                first_blockers["constructed_successfully"] += 1
                continue
            # Find supporting assertions
            support = cf.source_assertion_ids or []
            if not support:
                first_blockers["missing_extraction"] += 1
                concurrent["missing_extraction"] += 1
                continue
            # If any supporting path was eligible but not accepted — rare
            blockers_for_fact: list[str] = []
            any_support_present = False
            for aid in support:
                c = pred_by_aid.get(aid)
                if c is None:
                    blockers_for_fact.append("missing_extraction")
                    continue
                any_support_present = True
                if c.promotion is None:
                    blockers_for_fact.append("other_promotion_blocker")
                    continue
                codes = c.promotion.reason_codes or [c.promotion.primary_disposition.value]
                blockers_for_fact.extend(codes)
            if not any_support_present:
                first = "missing_extraction"
            else:
                # precedence for first blocker
                order = [
                    "missing_extraction",
                    "possible_only",
                    "planned_or_conditional",
                    "rejected_or_unendorsed_stance",
                    "reported_not_endorsed",
                    "negative_assertion",
                    "unresolved_subject",
                    "unresolved_object",
                    "unresolved_facility",
                    "ambiguous_subject",
                    "ambiguous_object",
                    "missing_incident_type",
                    "missing_incident_date",
                    "missing_incident_status",
                    "missing_required_lead_time",
                    "batch_conflict",
                    "ownership_conflict_with_erp",
                    "historical_not_current",
                    "temporal_cutoff",
                ]
                first = "other_promotion_blocker"
                for code in order:
                    if code in blockers_for_fact:
                        first = code
                        break
            first_blockers[first] += 1
            for b in set(blockers_for_fact):
                concurrent[b] += 1

    return {
        "first_blocker": dict(first_blockers),
        "concurrent_reasons": dict(concurrent),
    }
