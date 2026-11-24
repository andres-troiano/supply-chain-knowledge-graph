"""Downstream Q4–Q7 evaluation with incident availability and cohorts."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from supply_chain_kg.evaluation.reference_graph import (
    alternative_sources,
    customer_exposure,
    evidence_path_key,
    pending_order_exposure,
    single_source_items,
)

IncidentState = Literal[
    "incident_not_found",
    "incident_found_empty_answer",
    "incident_found_nonempty_answer",
]


def _prf(pred: set, gold: set) -> dict[str, Any]:
    tp = len(pred & gold)
    fp = len(pred - gold)
    fn = len(gold - pred)
    precision = None if tp + fp == 0 else tp / (tp + fp)
    recall = None if tp + fn == 0 else tp / (tp + fn)
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def _incident_ids(dataset) -> set[str]:
    return {i.id for i in dataset.incidents}


def classify_incident_answer(
    dataset,
    incident_id: str,
    *,
    answer_nonempty: bool,
) -> IncidentState:
    if incident_id not in _incident_ids(dataset):
        return "incident_not_found"
    if answer_nonempty:
        return "incident_found_nonempty_answer"
    return "incident_found_empty_answer"


@dataclass
class QueryUniverse:
    """Fixed reference incident universe for one reference graph."""

    reference_name: str
    base_incident_ids: list[str]
    novel_incident_ids: list[str]
    all_incident_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.all_incident_ids:
            self.all_incident_ids = sorted(set(self.base_incident_ids) | set(self.novel_incident_ids))


def build_query_universe(base_dataset, reference_dataset, reference_name: str) -> QueryUniverse:
    base_ids = sorted(_incident_ids(base_dataset))
    ref_ids = _incident_ids(reference_dataset)
    novel = sorted(ref_ids - set(base_ids))
    return QueryUniverse(
        reference_name=reference_name,
        base_incident_ids=base_ids,
        novel_incident_ids=novel,
        all_incident_ids=sorted(ref_ids),
    )


def evaluate_q4_q7(
    predicted,
    reference,
    universe: QueryUniverse,
    *,
    max_depth: int = 10,
    unmatched_predicted_incidents: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Evaluate Q4–Q7 against a fixed reference incident universe.

    Unavailable reference incidents count as FN for their gold answer tuples and
    are reported in availability metrics. Unmatched predicted incidents are
    retained for false-positive accounting.
    """
    pred_ids = _incident_ids(predicted)
    ref_ids = _incident_ids(reference)

    q4_rows = []
    q5_rows = []
    q6_rows = []
    sum_tp = defaultdict(int)
    sum_fp = defaultdict(int)
    sum_fn = defaultdict(int)
    availability = {"available": 0, "missing": 0, "empty_answer": 0, "nonempty_answer": 0}

    for iid in universe.all_incident_ids:
        gold_orders = set(pending_order_exposure(reference, iid, max_depth=max_depth))
        gold_customers, gold_paths = customer_exposure(reference, iid, max_depth=max_depth)
        gold_customers_s = set(gold_customers)
        gold_path_keys = {evidence_path_key(p) for p in gold_paths}
        gold_alts = alternative_sources(reference, iid)
        gold_alt_pairs = {(item, fac) for item, facs in gold_alts.items() for fac in facs}
        gold_direct = set(gold_alts.keys())
        gold_no_alt = {item for item, facs in gold_alts.items() if not facs}
        gold_with_alt = {item for item, facs in gold_alts.items() if facs}

        available = iid in pred_ids
        if available:
            availability["available"] += 1
            pred_orders = set(pending_order_exposure(predicted, iid, max_depth=max_depth))
            pred_customers, pred_paths = customer_exposure(predicted, iid, max_depth=max_depth)
            pred_customers_s = set(pred_customers)
            pred_path_keys = {evidence_path_key(p) for p in pred_paths}
            pred_alts = alternative_sources(predicted, iid)
            pred_alt_pairs = {(item, fac) for item, facs in pred_alts.items() for fac in facs}
            pred_direct = set(pred_alts.keys())
            pred_no_alt = {item for item, facs in pred_alts.items() if not facs}
            state = classify_incident_answer(
                predicted, iid, answer_nonempty=bool(pred_orders or pred_customers_s)
            )
            if state == "incident_found_empty_answer":
                availability["empty_answer"] += 1
            else:
                availability["nonempty_answer"] += 1
        else:
            availability["missing"] += 1
            pred_orders = set()
            pred_customers_s = set()
            pred_path_keys = set()
            pred_alt_pairs = set()
            pred_direct = set()
            pred_no_alt = set()
            state = "incident_not_found"

        m4 = _prf(pred_orders, gold_orders)
        m5c = _prf(pred_customers_s, gold_customers_s)
        m5e = _prf(pred_path_keys, gold_path_keys)
        m6 = _prf(pred_alt_pairs, gold_alt_pairs)
        m6d = _prf(pred_direct, gold_direct)
        m6n = _prf(pred_no_alt, gold_no_alt)

        for key, m in (("q4", m4), ("q5_customers", m5c), ("q5_evidence", m5e), ("q6", m6)):
            sum_tp[key] += m["tp"]
            sum_fp[key] += m["fp"]
            sum_fn[key] += m["fn"]

        q4_rows.append({"incident_id": iid, "state": state, "available": available, **m4})
        q5_rows.append(
            {
                "incident_id": iid,
                "state": state,
                "available": available,
                "customers": m5c,
                "evidence_paths": m5e,
            }
        )
        q6_rows.append(
            {
                "incident_id": iid,
                "state": state,
                "available": available,
                "alt_pairs": m6,
                "directly_exposed_items": m6d,
                "items_with_known_alts": _prf(
                    {i for i, facs in (alternative_sources(predicted, iid) if available else {}).items() if facs},
                    gold_with_alt,
                ),
                "items_without_known_alts": m6n,
            }
        )

    # Unmatched predicted incidents → FP contribution when they produce answers
    unmatched = []
    for iid in sorted(set(unmatched_predicted_incidents or []) | (pred_ids - ref_ids)):
        if iid in universe.all_incident_ids:
            continue
        pred_orders = set(pending_order_exposure(predicted, iid, max_depth=max_depth))
        pred_customers, pred_paths = customer_exposure(predicted, iid, max_depth=max_depth)
        pred_alts = alternative_sources(predicted, iid)
        pred_alt_pairs = {(item, fac) for item, facs in pred_alts.items() for fac in facs}
        # All answers are FPs against empty gold for unmatched incidents
        m4 = _prf(pred_orders, set())
        m5c = _prf(set(pred_customers), set())
        m5e = _prf({evidence_path_key(p) for p in pred_paths}, set())
        m6 = _prf(pred_alt_pairs, set())
        for key, m in (("q4", m4), ("q5_customers", m5c), ("q5_evidence", m5e), ("q6", m6)):
            sum_tp[key] += m["tp"]
            sum_fp[key] += m["fp"]
            sum_fn[key] += m["fn"]
        unmatched.append(
            {
                "incident_id": iid,
                "q4": m4,
                "q5_customers": m5c,
                "q5_evidence": m5e,
                "q6": m6,
            }
        )

    gold_ss = set(single_source_items(reference))
    pred_ss = set(single_source_items(predicted))
    q7 = _prf(pred_ss, gold_ss)

    def _micro(key: str) -> dict[str, Any]:
        return _prf_counts(sum_tp[key], sum_fp[key], sum_fn[key])

    n_univ = max(1, len(universe.all_incident_ids))
    return {
        "universe": {
            "reference_name": universe.reference_name,
            "n_incidents": len(universe.all_incident_ids),
            "n_base": len(universe.base_incident_ids),
            "n_novel": len(universe.novel_incident_ids),
        },
        "incident_availability": {
            **availability,
            "availability_rate": availability["available"] / n_univ,
        },
        "q4_micro": _micro("q4"),
        "q5_customers_micro": _micro("q5_customers"),
        "q5_evidence_micro": _micro("q5_evidence"),
        "q6_micro": _micro("q6"),
        "q7": q7,
        "q4_per_incident": q4_rows,
        "q5_per_incident": q5_rows,
        "q6_per_incident": q6_rows,
        "unmatched_predicted_incidents": unmatched,
        "q7_membership_delta": {
            "added": sorted(pred_ss - gold_ss),
            "removed": sorted(gold_ss - pred_ss),
            "shared": sorted(pred_ss & gold_ss),
        },
    }


def _prf_counts(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = None if tp + fp == 0 else tp / (tp + fp)
    recall = None if tp + fn == 0 else tp / (tp + fn)
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def knowledge_sensitive_incidents(
    base_dataset,
    reference_dataset,
    universe: QueryUniverse,
    *,
    max_depth: int = 10,
) -> dict[str, list[str]]:
    """Incidents whose expected answers change between B0 and the reference."""
    sensitive = {
        "q4": [],
        "q5_customers": [],
        "q5_evidence": [],
        "q6": [],
        "availability": [],
    }
    for iid in universe.all_incident_ids:
        b0_avail = iid in _incident_ids(base_dataset)
        ref_avail = iid in _incident_ids(reference_dataset)
        if b0_avail != ref_avail:
            sensitive["availability"].append(iid)
        b0_o = set(pending_order_exposure(base_dataset, iid, max_depth=max_depth)) if b0_avail else set()
        ref_o = set(pending_order_exposure(reference_dataset, iid, max_depth=max_depth)) if ref_avail else set()
        if b0_o != ref_o:
            sensitive["q4"].append(iid)
        b0_c, b0_p = (
            customer_exposure(base_dataset, iid, max_depth=max_depth) if b0_avail else ([], [])
        )
        ref_c, ref_p = (
            customer_exposure(reference_dataset, iid, max_depth=max_depth) if ref_avail else ([], [])
        )
        if set(b0_c) != set(ref_c):
            sensitive["q5_customers"].append(iid)
        if {evidence_path_key(p) for p in b0_p} != {evidence_path_key(p) for p in ref_p}:
            sensitive["q5_evidence"].append(iid)
        b0_a = alternative_sources(base_dataset, iid) if b0_avail else {}
        ref_a = alternative_sources(reference_dataset, iid) if ref_avail else {}
        b0_pairs = {(i, f) for i, fs in b0_a.items() for f in fs}
        ref_pairs = {(i, f) for i, fs in ref_a.items() for f in fs}
        if b0_pairs != ref_pairs:
            sensitive["q6"].append(iid)
    sensitive["q7_changed"] = sorted(
        set(single_source_items(base_dataset)).symmetric_difference(
            set(single_source_items(reference_dataset))
        )
    )
    return sensitive


def business_value_delta(
    base_metrics: dict[str, Any],
    enriched_metrics: dict[str, Any],
) -> dict[str, Any]:
    out = {}
    for key in ("q4_micro", "q5_customers_micro", "q5_evidence_micro", "q6_micro", "q7"):
        b = base_metrics.get(key) or {}
        e = enriched_metrics.get(key) or {}
        bf = b.get("f1")
        ef = e.get("f1")
        delta = None if bf is None or ef is None else ef - bf
        gap = None
        if bf is not None and ef is not None and bf < 1.0:
            gap = (ef - bf) / (1.0 - bf)
        out[key] = {
            "base_f1": bf,
            "enriched_f1": ef,
            "delta_f1": delta,
            "fraction_f1_gap_closed": gap,
            "base_tp_fp_fn": [b.get("tp"), b.get("fp"), b.get("fn")],
            "enriched_tp_fp_fn": [e.get("tp"), e.get("fp"), e.get("fn")],
        }
    out["incident_availability_delta"] = {
        "base": (base_metrics.get("incident_availability") or {}).get("availability_rate"),
        "enriched": (enriched_metrics.get("incident_availability") or {}).get("availability_rate"),
    }
    return out


def cohort_slice(metrics: dict[str, Any], incident_ids: set[str]) -> dict[str, Any]:
    """Recompute micro metrics restricted to a cohort of reference incidents."""
    rows4 = [r for r in metrics.get("q4_per_incident", []) if r["incident_id"] in incident_ids]
    if not rows4:
        return {"n": 0, "q4_micro": _prf_counts(0, 0, 0)}
    tp = sum(r["tp"] for r in rows4)
    fp = sum(r["fp"] for r in rows4)
    fn = sum(r["fn"] for r in rows4)
    avail = sum(1 for r in rows4 if r.get("available"))
    return {
        "n": len(rows4),
        "availability_rate": avail / len(rows4),
        "q4_micro": _prf_counts(tp, fp, fn),
    }
