#!/usr/bin/env python3
"""M3.5a — Independently recompute novel canonical fact metrics from graph CSVs/jsonl."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.dataset import load_dataset  # noqa: E402
from supply_chain_kg.evaluation.construction.dual_reference import (  # noqa: E402
    load_accepted_fact_edges,
    load_reference_a_novel_edges,
)
from supply_chain_kg.evaluation.e2e.fact_metrics import (  # noqa: E402
    base_preservation,
    novel_fact_metrics,
)


def edges_from_reconstructed(ds_dir: Path, base_ds_dir: Path) -> set[tuple[str, str, str]]:
    """Independent novel edges = reconstructed − base (AFFECTS + PRODUCES keys)."""
    def read(path: Path) -> list[dict[str, str]]:
        with path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    base_aff = {(r["incident_id"], r["facility_id"]) for r in read(base_ds_dir / "incident_facilities.csv")}
    base_prod = {(r["facility_id"], r["item_id"]) for r in read(base_ds_dir / "produces.csv")}
    edges: set[tuple[str, str, str]] = set()
    for r in read(ds_dir / "incident_facilities.csv"):
        key = (r["incident_id"], r["facility_id"])
        if key not in base_aff:
            edges.add(("AFFECTS", r["incident_id"], r["facility_id"]))
    for r in read(ds_dir / "produces.csv"):
        key = (r["facility_id"], r["item_id"])
        if key not in base_prod:
            edges.add(("PRODUCES", r["facility_id"], r["item_id"]))
    return edges


def prf_simple(pred: set, ref: set) -> dict:
    tp = pred & ref
    fp = pred - ref
    fn = ref - pred
    tp_n, fp_n, fn_n = len(tp), len(fp), len(fn)
    precision = None if tp_n + fp_n == 0 else tp_n / (tp_n + fp_n)
    recall = None if tp_n + fn_n == 0 else tp_n / (tp_n + fn_n)
    if precision is None or recall is None:
        f1 = None
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "tp": tp_n,
        "fp": fp_n,
        "fn": fn_n,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp_edges": sorted(tp),
        "fp_edges": sorted(fp),
        "fn_edges": sorted(fn),
    }


def audit_partition(partition: str) -> dict:
    graphs = ROOT / "m3_benchmark_output" / "graphs"
    base_dir = graphs / "base" / partition / "reconstructed_dataset"
    ref_a = load_reference_a_novel_edges(partition)
    # Also compute from reference_a reconstructed vs base
    ref_a_from_recon = edges_from_reconstructed(
        graphs / "reference_a" / partition / "reconstructed_dataset", base_dir
    )
    x0_accepted = load_accepted_fact_edges(graphs / "x0" / partition / "accepted_facts.jsonl")
    ref_b = x0_accepted

    methods = {}
    for method in ("B0", "X0", "X1", "X2", "X3", "X4"):
        key = "base" if method == "B0" else method.lower()
        accepted_path = graphs / key / partition / "accepted_facts.jsonl"
        recon_dir = graphs / key / partition / "reconstructed_dataset"
        accepted = load_accepted_fact_edges(accepted_path) if accepted_path.exists() else set()
        recon_novel = edges_from_reconstructed(recon_dir, base_dir)
        # Independent set comparison (not using summary helpers for headline)
        against_a_accepted = prf_simple(accepted, ref_a)
        against_a_recon = prf_simple(recon_novel, ref_a)
        against_b_accepted = prf_simple(accepted, ref_b)
        against_b_recon = prf_simple(recon_novel, ref_b)
        # Library cross-check
        lib_a = novel_fact_metrics(accepted, ref_a)["overall"]
        base_ds = load_dataset(base_dir)
        recon_ds = load_dataset(recon_dir)
        preserv = base_preservation(base_ds, recon_ds)
        methods[method] = {
            "accepted_count": len(accepted),
            "recon_novel_count": len(recon_novel),
            "accepted_vs_recon_novel_diff": {
                "only_accepted": sorted(accepted - recon_novel),
                "only_recon": sorted(recon_novel - accepted),
            },
            "against_reference_a_from_accepted": against_a_accepted,
            "against_reference_a_from_recon": against_a_recon,
            "against_reference_b_from_accepted": against_b_accepted,
            "against_reference_b_from_recon": against_b_recon,
            "library_against_a_overall": {
                k: lib_a[k] for k in ("tp", "fp", "fn", "precision", "recall", "f1", "false_promotion_fraction")
            },
            "base_preservation": preserv,
        }

    # X1 F1 semantics note
    x1 = methods["X1"]["against_reference_a_from_accepted"]
    x1_note = {
        "tp": x1["tp"],
        "fp": x1["fp"],
        "fn": x1["fn"],
        "count_based_f1_if_forced": (
            0.0 if (x1["tp"] + x1["fp"] + x1["fn"]) > 0 and x1["tp"] == 0 else x1["f1"]
        ),
        "precision_undefined": x1["precision"] is None,
        "protocol_says_f1_null_when_precision_or_recall_undefined": True,
        "headline_reports_f1_null_for_x1": True,
        "b0_reports_f1_0_despite_same_tp_fp_pattern": True,
        "inconsistency": "B0 uses f1=0.0 via b0_novel_metrics when n>0; X1 uses novel_fact_metrics yielding f1=None when precision undefined",
    }

    a_vs_b = {
        "ref_a_count": len(ref_a),
        "ref_b_count": len(ref_b),
        "ref_a_from_recon_count": len(ref_a_from_recon),
        "ref_a_equals_recon_derived": ref_a == ref_a_from_recon,
        "only_in_a": sorted(ref_a - ref_b),
        "only_in_b": sorted(ref_b - ref_a),
        "intersection": len(ref_a & ref_b),
    }

    # X4 vs X2 recovered facts
    x2_acc = load_accepted_fact_edges(graphs / "x2" / partition / "accepted_facts.jsonl")
    x4_acc = load_accepted_fact_edges(graphs / "x4" / partition / "accepted_facts.jsonl")
    x4_vs_x2 = {
        "x4_only": sorted(x4_acc - x2_acc),
        "x2_only": sorted(x2_acc - x4_acc),
        "recovered_vs_ref_a": sorted((x4_acc - x2_acc) & ref_a),
        "lost_vs_ref_a": sorted((x2_acc - x4_acc) & ref_a),
    }

    return {
        "partition": partition,
        "reference_a_vs_b": a_vs_b,
        "methods": methods,
        "x1_f1_semantics": x1_note,
        "x4_vs_x2": x4_vs_x2,
        "published_heldout_ref_a_claims": {
            "B0": {"tp": 0, "fp": 0, "fn": 37},
            "X0": {"tp": 35, "fp": 0, "fn": 2},
            "X1": {"tp": 0, "fp": 0, "fn": 37},
            "X2": {"tp": 16, "fp": 0, "fn": 21},
            "X3": {"tp": 32, "fp": 0, "fn": 5},
            "X4": {"tp": 19, "fp": 0, "fn": 18},
        },
    }


def main() -> None:
    report = {
        "heldout_test": audit_partition("heldout_test"),
        "development": audit_partition("development"),
        "fixture": audit_partition("fixture"),
    }
    # Diff vs published held-out
    diffs = {}
    for method, claim in report["heldout_test"]["published_heldout_ref_a_claims"].items():
        got = report["heldout_test"]["methods"][method]["against_reference_a_from_accepted"]
        diffs[method] = {
            "claim": claim,
            "audit_accepted": {k: got[k] for k in ("tp", "fp", "fn", "f1", "precision")},
            "match": all(got[k] == claim[k] for k in ("tp", "fp", "fn")),
            "accepted_recon_agree": report["heldout_test"]["methods"][method][
                "accepted_vs_recon_novel_diff"
            ]["only_accepted"]
            == []
            and report["heldout_test"]["methods"][method]["accepted_vs_recon_novel_diff"][
                "only_recon"
            ]
            == [],
        }
    report["heldout_vs_published_diffs"] = diffs
    path = OUT / "01_construction_facts.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"wrote": str(path), "heldout_diffs": diffs, "x4_vs_x2": report["heldout_test"]["x4_vs_x2"], "a_vs_b": report["heldout_test"]["reference_a_vs_b"]}, indent=2, default=str))


if __name__ == "__main__":
    main()
