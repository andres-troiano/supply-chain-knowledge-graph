"""Novel-fact and base-preservation metrics for M3.4."""

from __future__ import annotations

from typing import Any, Iterable

from supply_chain_kg.evaluation.construction.dual_reference import (
    compare_a_vs_b,
    compare_edges,
    load_reference_a_novel_edges,
    load_reference_b_from_x0_run,
)
from supply_chain_kg.knowledge_construction.models import AcceptedCanonicalFact
from supply_chain_kg.knowledge_extraction.models import Predicate
from supply_chain_kg.models import Dataset


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = None if (tp + fp) == 0 else tp / (tp + fp)
    recall = None if (tp + fn) == 0 else tp / (tp + fn)
    if tp == fp == fn == 0:
        f1 = 0.0
    elif precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    false_promotion_fraction = None if (tp + fp) == 0 else fp / (tp + fp)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_promotion_fraction": false_promotion_fraction,
    }


def accepted_edges(
    facts: Iterable[AcceptedCanonicalFact] | Iterable[tuple[str, str, str]],
) -> set[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    for f in facts:
        if isinstance(f, tuple):
            out.add(f)
        else:
            out.add((f.predicate.value, f.subject_canonical_id, f.object_canonical_id))
    return out


def novel_fact_metrics(
    predicted: set[tuple[str, str, str]],
    reference: set[tuple[str, str, str]],
) -> dict[str, Any]:
    tp_set = predicted & reference
    fp_set = predicted - reference
    fn_set = reference - predicted
    overall = _prf(len(tp_set), len(fp_set), len(fn_set))
    by_pred: dict[str, dict[str, Any]] = {}
    for pred in ("AFFECTS", "PRODUCES"):
        p = {e for e in predicted if e[0] == pred}
        r = {e for e in reference if e[0] == pred}
        by_pred[pred] = {
            **_prf(len(p & r), len(p - r), len(r - p)),
            "tp_edges": sorted(p & r),
            "fp_edges": sorted(p - r),
            "fn_edges": sorted(r - p),
        }
    return {
        "overall": {**overall, "tp_edges": sorted(tp_set), "fp_edges": sorted(fp_set), "fn_edges": sorted(fn_set)},
        "by_predicate": by_pred,
        "reference_count": len(reference),
        "predicted_count": len(predicted),
    }


def _empty_pred_metrics(reference: set[tuple[str, str, str]]) -> dict[str, Any]:
    n = len(reference)
    return {
        "tp": 0,
        "fp": 0,
        "fn": n,
        "precision": None,
        "recall": 0.0 if n > 0 else None,
        "f1": 0.0 if n > 0 else None,
        "false_promotion_fraction": None,
        "tp_edges": [],
        "fp_edges": [],
        "fn_edges": sorted(reference),
    }


def b0_novel_metrics(reference: set[tuple[str, str, str]]) -> dict[str, Any]:
    """B0 promotes nothing; recall is 0 when reference non-empty; precision undefined."""
    return {
        "overall": _empty_pred_metrics(reference),
        "by_predicate": {
            "AFFECTS": _empty_pred_metrics({e for e in reference if e[0] == "AFFECTS"}),
            "PRODUCES": _empty_pred_metrics({e for e in reference if e[0] == "PRODUCES"}),
        },
        "reference_count": len(reference),
        "predicted_count": 0,
        "note": "B0 has no promoted novel facts; precision/false_promotion_fraction undefined",
    }


def base_preservation(base: Dataset, reconstructed: Dataset) -> dict[str, Any]:
    base_inc = {i.id for i in base.incidents}
    pred_inc = {i.id for i in reconstructed.incidents}
    base_aff = {(r.incident_id, r.facility_id) for r in base.incident_facilities}
    pred_aff = {(r.incident_id, r.facility_id) for r in reconstructed.incident_facilities}
    base_prod = {(r.facility_id, r.item_id, r.lead_time_days) for r in base.produces}
    pred_prod = {
        (r.facility_id, r.item_id, getattr(r, "lead_time_days", None))
        for r in reconstructed.produces
        if getattr(r, "lead_time_days", None) is not None
        or (r.facility_id, r.item_id) in {(p.facility_id, p.item_id) for p in base.produces}
    }
    # Property-preserving PRODUCES: same key and lead time
    base_prod_map = {(p.facility_id, p.item_id): p.lead_time_days for p in base.produces}
    pred_prod_map = {
        (p.facility_id, p.item_id): getattr(p, "lead_time_days", None)
        for p in reconstructed.produces
    }
    lead_overwrites = [
        {"facility_id": k[0], "item_id": k[1], "base": base_prod_map[k], "pred": pred_prod_map[k]}
        for k in base_prod_map
        if k in pred_prod_map and pred_prod_map[k] is not None and pred_prod_map[k] != base_prod_map[k]
    ]
    ownership_base = {f.id: f.supplier_id for f in base.facilities}
    ownership_pred = {f.id: f.supplier_id for f in reconstructed.facilities}
    ownership_overwrites = [
        {"facility_id": fid, "base": ownership_base[fid], "pred": ownership_pred[fid]}
        for fid in ownership_base
        if ownership_pred.get(fid) != ownership_base[fid]
    ]
    return {
        "base_incidents_preserved": base_inc <= pred_inc,
        "unexpected_incident_deletions": sorted(base_inc - pred_inc),
        "base_affects_preserved": base_aff <= pred_aff,
        "unexpected_affects_deletions": sorted(base_aff - pred_aff),
        "base_produces_keys_preserved": set(base_prod_map) <= set(pred_prod_map),
        "unexpected_produces_deletions": sorted(set(base_prod_map) - set(pred_prod_map)),
        "lead_time_overwrites": lead_overwrites,
        "ownership_overwrites": ownership_overwrites,
    }


def dual_reference_bundle(
    predicted: set[tuple[str, str, str]],
    *,
    partition: str,
    x0_run_dir,
    root=None,
) -> dict[str, Any]:
    ref_a = load_reference_a_novel_edges(partition, root=root)
    ref_b = load_reference_b_from_x0_run(x0_run_dir)
    return {
        "against_reference_a": novel_fact_metrics(predicted, ref_a),
        "against_reference_b": novel_fact_metrics(predicted, ref_b),
        "reference_a_vs_b": compare_a_vs_b(ref_a, ref_b),
        "compare_edges_a": compare_edges(predicted, ref_a),
        "compare_edges_b": compare_edges(predicted, ref_b),
    }
