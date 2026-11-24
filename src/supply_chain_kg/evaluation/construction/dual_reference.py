"""Dual-reference novel-fact evaluation for M3.4 diagnostics.

Reference A — frozen corpus expected-final novel edges (independent benchmark).
Reference B — policy-conditioned X0 accepted facts (diagnostic only; not
independent ground truth and not a policy-tuning target).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

from supply_chain_kg.knowledge_extraction.corpus import partition_root


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    def _div(n: float, d: float) -> float | None:
        return None if d == 0 else n / d

    precision = _div(tp, tp + fp)
    recall = _div(tp, tp + fn)
    f1 = None
    if precision is not None and recall is not None and (precision + recall) > 0:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def edge_key(predicate: str, subject: str, obj: str) -> tuple[str, str, str]:
    return (predicate, subject, obj)


def load_reference_a_novel_edges(
    partition: str, *, root: Path | None = None
) -> set[tuple[str, str, str]]:
    """Novel edges = expected_final − base (AFFECTS + PRODUCES)."""
    base_root = partition_root(partition, root) / "base_graph"
    exp_root = partition_root(partition, root) / "expected_final_graph"

    def _csv(path: Path) -> list[dict[str, str]]:
        with path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    base_aff = {
        (r["incident_id"], r["facility_id"])
        for r in _csv(base_root / "incident_facilities.csv")
    }
    base_prod = {
        (r["facility_id"], r["item_id"]) for r in _csv(base_root / "produces.csv")
    }
    edges: set[tuple[str, str, str]] = set()
    for r in _csv(exp_root / "incident_facilities.csv"):
        key = (r["incident_id"], r["facility_id"])
        if key not in base_aff:
            edges.add(edge_key("AFFECTS", r["incident_id"], r["facility_id"]))
    for r in _csv(exp_root / "produces.csv"):
        key = (r["facility_id"], r["item_id"])
        if key not in base_prod:
            edges.add(edge_key("PRODUCES", r["facility_id"], r["item_id"]))
    return edges


def load_accepted_fact_edges(accepted_facts_jsonl: Path) -> set[tuple[str, str, str]]:
    edges: set[tuple[str, str, str]] = set()
    if not accepted_facts_jsonl.exists():
        return edges
    for line in accepted_facts_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        edges.add(
            edge_key(
                row["predicate"],
                row["subject_canonical_id"],
                row["object_canonical_id"],
            )
        )
    return edges


def load_reference_b_from_x0_run(x0_run_dir: Path) -> set[tuple[str, str, str]]:
    """Policy-conditioned oracle graph = X0 accepted novel facts."""
    return load_accepted_fact_edges(x0_run_dir / "accepted_facts.jsonl")


def compare_edges(
    predicted: set[tuple[str, str, str]],
    reference: set[tuple[str, str, str]],
) -> dict[str, Any]:
    tp_set = predicted & reference
    fp_set = predicted - reference
    fn_set = reference - predicted
    return {
        **_prf(len(tp_set), len(fp_set), len(fn_set)),
        "tp_edges": sorted(tp_set),
        "fp_edges": sorted(fp_set),
        "fn_edges": sorted(fn_set),
    }


def compare_a_vs_b(
    reference_a: set[tuple[str, str, str]],
    reference_b: set[tuple[str, str, str]],
) -> dict[str, Any]:
    """Explicit discrepancies between independent and policy-conditioned refs."""
    only_a = reference_a - reference_b
    only_b = reference_b - reference_a
    return {
        "reference_a_count": len(reference_a),
        "reference_b_count": len(reference_b),
        "intersection_count": len(reference_a & reference_b),
        "only_in_reference_a": sorted(only_a),
        "only_in_reference_b": sorted(only_b),
        "note": (
            "Reference A is the primary independent benchmark. "
            "Reference B is diagnostic under the frozen construction policy "
            "and must not be treated as independent ground truth."
        ),
    }


def dual_reference_report(
    *,
    predicted_edges: Iterable[tuple[str, str, str]],
    partition: str,
    x0_run_dir: Path,
    root: Path | None = None,
) -> dict[str, Any]:
    pred = set(predicted_edges)
    ref_a = load_reference_a_novel_edges(partition, root=root)
    ref_b = load_reference_b_from_x0_run(x0_run_dir)
    return {
        "partition": partition,
        "predicted_count": len(pred),
        "against_reference_a_expected_final": compare_edges(pred, ref_a),
        "against_reference_b_x0_policy": compare_edges(pred, ref_b),
        "reference_a_vs_b": compare_a_vs_b(ref_a, ref_b),
    }
