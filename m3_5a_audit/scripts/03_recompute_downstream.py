#!/usr/bin/env python3
"""M3.5a — Independently recompute Q4–Q7 from reconstructed datasets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.dataset import load_dataset  # noqa: E402
from supply_chain_kg.evaluation.e2e.downstream import (  # noqa: E402
    build_query_universe,
    evaluate_q4_q7,
)
from supply_chain_kg.evaluation.reference_graph import (  # noqa: E402
    alternative_sources,
    customer_exposure,
    evidence_path_key,
    pending_order_exposure,
    single_source_items,
)


def independent_micro(pred_ds, ref_ds, universe_ids: list[str], max_depth: int = 10) -> dict:
    """Hand-authored micro aggregation mirroring Q4–Q7 set semantics (independent of evaluate_q4_q7 return packaging)."""
    pred_ids = {i.id for i in pred_ds.incidents}
    q4_tp = q4_fp = q4_fn = 0
    q5c_tp = q5c_fp = q5c_fn = 0
    q5e_tp = q5e_fp = q5e_fn = 0
    q6_tp = q6_fp = q6_fn = 0
    avail = {"available": 0, "missing": 0, "empty_answer": 0, "nonempty_answer": 0}

    for iid in universe_ids:
        gold_orders = set(pending_order_exposure(ref_ds, iid, max_depth=max_depth))
        gold_cust, gold_paths = customer_exposure(ref_ds, iid, max_depth=max_depth)
        gold_cust_s = set(gold_cust)
        gold_path_keys = {evidence_path_key(p) for p in gold_paths}
        gold_alts = alternative_sources(ref_ds, iid)
        gold_alt_pairs = {(item, fac) for item, facs in gold_alts.items() for fac in facs}

        if iid in pred_ids:
            avail["available"] += 1
            pred_orders = set(pending_order_exposure(pred_ds, iid, max_depth=max_depth))
            pred_cust, pred_paths = customer_exposure(pred_ds, iid, max_depth=max_depth)
            pred_cust_s = set(pred_cust)
            pred_path_keys = {evidence_path_key(p) for p in pred_paths}
            pred_alts = alternative_sources(pred_ds, iid)
            pred_alt_pairs = {(item, fac) for item, facs in pred_alts.items() for fac in facs}
            if pred_orders or pred_cust_s:
                avail["nonempty_answer"] += 1
            else:
                avail["empty_answer"] += 1
        else:
            avail["missing"] += 1
            pred_orders = set()
            pred_cust_s = set()
            pred_path_keys = set()
            pred_alt_pairs = set()

        q4_tp += len(pred_orders & gold_orders)
        q4_fp += len(pred_orders - gold_orders)
        q4_fn += len(gold_orders - pred_orders)
        q5c_tp += len(pred_cust_s & gold_cust_s)
        q5c_fp += len(pred_cust_s - gold_cust_s)
        q5c_fn += len(gold_cust_s - pred_cust_s)
        q5e_tp += len(pred_path_keys & gold_path_keys)
        q5e_fp += len(pred_path_keys - gold_path_keys)
        q5e_fn += len(gold_path_keys - pred_path_keys)
        q6_tp += len(pred_alt_pairs & gold_alt_pairs)
        q6_fp += len(pred_alt_pairs - gold_alt_pairs)
        q6_fn += len(gold_alt_pairs - pred_alt_pairs)

    # Q7: exactly-one-known-source across universe (global item set)
    gold_ss = set(single_source_items(ref_ds))
    pred_ss = set(single_source_items(pred_ds))
    # Protocol: evaluate against items that are single-source in reference? Inspect evaluate_q4_q7
    q7_tp = len(pred_ss & gold_ss)
    q7_fp = len(pred_ss - gold_ss)
    q7_fn = len(gold_ss - pred_ss)

    def f1(tp, fp, fn):
        p = None if tp + fp == 0 else tp / (tp + fp)
        r = None if tp + fn == 0 else tp / (tp + fn)
        if p is None or r is None:
            return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": None}
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": p,
            "recall": r,
            "f1": 0.0 if p + r == 0 else 2 * p * r / (p + r),
        }

    return {
        "q4": f1(q4_tp, q4_fp, q4_fn),
        "q5_customers": f1(q5c_tp, q5c_fp, q5c_fn),
        "q5_evidence": f1(q5e_tp, q5e_fp, q5e_fn),
        "q6": f1(q6_tp, q6_fp, q6_fn),
        "q7_global_set": f1(q7_tp, q7_fp, q7_fn),
        "availability": {**avail, "universe_n": len(universe_ids), "availability_rate": avail["available"] / len(universe_ids) if universe_ids else None},
    }


def answer_set_diff(b0_ds, x2_ds, ref_ds, universe_ids: list[str], max_depth: int = 10) -> dict:
    """Actual set differences B0→X2 for recovered answers (not just net TP)."""
    out = {
        "q4_gained": [],
        "q4_lost": [],
        "q4_new_incorrect": [],
        "q5c_gained": [],
        "q5c_new_incorrect": [],
        "q5e_gained": [],
        "q5e_new_incorrect": [],
        "q6_gained": [],
        "q6_new_incorrect": [],
    }
    b0_ids = {i.id for i in b0_ds.incidents}
    x2_ids = {i.id for i in x2_ds.incidents}
    for iid in universe_ids:
        gold_orders = set(pending_order_exposure(ref_ds, iid, max_depth=max_depth))
        gold_cust, gold_paths = customer_exposure(ref_ds, iid, max_depth=max_depth)
        gold_cust_s = set(gold_cust)
        gold_path_keys = {evidence_path_key(p) for p in gold_paths}
        gold_alts = alternative_sources(ref_ds, iid)
        gold_alt_pairs = {(item, fac) for item, facs in gold_alts.items() for fac in facs}

        def answers(ds, ids):
            if iid not in ids:
                return set(), set(), set(), set()
            orders = set(pending_order_exposure(ds, iid, max_depth=max_depth))
            cust, paths = customer_exposure(ds, iid, max_depth=max_depth)
            alts = alternative_sources(ds, iid)
            alt_pairs = {(item, fac) for item, facs in alts.items() for fac in facs}
            return orders, set(cust), {evidence_path_key(p) for p in paths}, alt_pairs

        b0_o, b0_c, b0_e, b0_a = answers(b0_ds, b0_ids)
        x2_o, x2_c, x2_e, x2_a = answers(x2_ds, x2_ids)

        out["q4_gained"].extend(sorted((x2_o & gold_orders) - (b0_o & gold_orders)))
        out["q4_lost"].extend(sorted((b0_o & gold_orders) - (x2_o & gold_orders)))
        out["q4_new_incorrect"].extend(sorted((x2_o - gold_orders) - (b0_o - gold_orders)))
        out["q5c_gained"].extend(sorted((x2_c & gold_cust_s) - (b0_c & gold_cust_s)))
        out["q5c_new_incorrect"].extend(sorted((x2_c - gold_cust_s) - (b0_c - gold_cust_s)))
        out["q5e_gained"].extend(sorted((x2_e & gold_path_keys) - (b0_e & gold_path_keys)))
        out["q5e_new_incorrect"].extend(sorted((x2_e - gold_path_keys) - (b0_e - gold_path_keys)))
        out["q6_gained"].extend([list(t) for t in sorted((x2_a & gold_alt_pairs) - (b0_a & gold_alt_pairs))])
        out["q6_new_incorrect"].extend([list(t) for t in sorted((x2_a - gold_alt_pairs) - (b0_a - gold_alt_pairs))])

    # counts only in summary; keep sample of gained
    counts = {k: len(v) for k, v in out.items()}
    return {"counts": counts, "samples": {k: v[:20] for k, v in out.items()}, "full_new_incorrect": {
        "q4": out["q4_new_incorrect"],
        "q5c": out["q5c_new_incorrect"],
        "q5e": out["q5e_new_incorrect"],
        "q6": out["q6_new_incorrect"],
    }}


def audit_partition(partition: str) -> dict:
    graphs = ROOT / "m3_benchmark_output" / "graphs"
    base = load_dataset(graphs / "base" / partition / "reconstructed_dataset")
    ref_a = load_dataset(graphs / "reference_a" / partition / "reconstructed_dataset")
    # Reference B dataset = X0 reconstructed
    ref_b = load_dataset(graphs / "x0" / partition / "reconstructed_dataset")
    uni_a = build_query_universe(base, ref_a, "A")
    uni_b = build_query_universe(base, ref_b, "B")

    methods = {}
    for method in ("B0", "X0", "X1", "X2", "X3", "X4"):
        key = "base" if method == "B0" else method.lower()
        pred = load_dataset(graphs / key / partition / "reconstructed_dataset")
        lib_a = evaluate_q4_q7(pred, ref_a, uni_a)
        lib_b = evaluate_q4_q7(pred, ref_b, uni_b)
        ind_a = independent_micro(pred, ref_a, uni_a.all_incident_ids)
        methods[method] = {
            "library_ref_a": {
                "q4": lib_a.get("q4") or lib_a.get("micro", {}).get("q4"),
                "raw_keys": list(lib_a.keys()),
                "full": lib_a,
            },
            "library_ref_b_summary": {
                k: lib_b.get(k) for k in ("q4", "q5", "q6", "q7", "availability", "micro") if k in lib_b
            },
            "independent_ref_a": ind_a,
        }

    b0 = load_dataset(graphs / "base" / partition / "reconstructed_dataset")
    x2 = load_dataset(graphs / "x2" / partition / "reconstructed_dataset")
    diffs = answer_set_diff(b0, x2, ref_a, uni_a.all_incident_ids)
    return {
        "partition": partition,
        "universe_a": {
            "n": len(uni_a.all_incident_ids),
            "base": len(uni_a.base_incident_ids),
            "novel": len(uni_a.novel_incident_ids),
            "ids": uni_a.all_incident_ids,
        },
        "universe_b": {
            "n": len(uni_b.all_incident_ids),
            "base": len(uni_b.base_incident_ids),
            "novel": len(uni_b.novel_incident_ids),
        },
        "methods": methods,
        "b0_to_x2_answer_set_diff_ref_a": diffs,
    }


def main() -> None:
    report = {"heldout_test": audit_partition("heldout_test")}
    # Compare to published
    pub = json.load(open(ROOT / "m3_benchmark_output/metrics/heldout_test/summary.json"))
    published = pub["downstream_summary_ref_a"]
    compare = {}
    for method, claim in published.items():
        ind = report["heldout_test"]["methods"][method]["independent_ref_a"]
        lib = report["heldout_test"]["methods"][method]["library_ref_a"]["full"]
        compare[method] = {
            "published_q4": claim["q4"],
            "independent_q4": ind["q4"],
            "published_availability": claim["availability"],
            "independent_availability": ind["availability"],
            "library_q4_block": lib.get("q4") or (lib.get("micro") or {}).get("q4"),
            "library_top_keys": list(lib.keys()),
        }
    report["vs_published"] = compare
    path = OUT / "03_downstream.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    # compact
    compact = {
        m: {
            "ind_q4": report["heldout_test"]["methods"][m]["independent_ref_a"]["q4"],
            "ind_q5c": report["heldout_test"]["methods"][m]["independent_ref_a"]["q5_customers"],
            "ind_q6": report["heldout_test"]["methods"][m]["independent_ref_a"]["q6"],
            "ind_q7": report["heldout_test"]["methods"][m]["independent_ref_a"]["q7_global_set"],
            "avail": report["heldout_test"]["methods"][m]["independent_ref_a"]["availability"],
        }
        for m in ("B0", "X0", "X1", "X2", "X3", "X4")
    }
    print(json.dumps({
        "wrote": str(path),
        "compact": compact,
        "b0_x2_diff_counts": report["heldout_test"]["b0_to_x2_answer_set_diff_ref_a"]["counts"],
        "new_incorrect": report["heldout_test"]["b0_to_x2_answer_set_diff_ref_a"]["full_new_incorrect"],
        "universe_a_n": report["heldout_test"]["universe_a"]["n"],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
