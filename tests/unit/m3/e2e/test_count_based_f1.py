"""F1: consistent empty-prediction count-based F1 (do not overwrite historical artifacts)."""

from __future__ import annotations

from supply_chain_kg.evaluation.construction.dual_reference import _prf as dual_prf
from supply_chain_kg.evaluation.e2e.downstream import _prf_counts
from supply_chain_kg.evaluation.e2e.fact_metrics import _prf, b0_novel_metrics, novel_fact_metrics


def test_count_based_f1_with_fn_only() -> None:
    """B0/X1 with TP=0, FP=0, FN=37 → F1=0, precision undefined, recall=0."""
    m = _prf(0, 0, 37)
    assert m["tp"] == 0 and m["fp"] == 0 and m["fn"] == 37
    assert m["precision"] is None
    assert m["recall"] == 0.0
    assert m["f1"] == 0.0
    assert m["false_promotion_fraction"] is None


def test_b0_and_empty_prediction_agree() -> None:
    ref = {("AFFECTS", f"I{i}", f"F{i}") for i in range(37)}
    b0 = b0_novel_metrics(ref)["overall"]
    x1_like = novel_fact_metrics(set(), ref)["overall"]
    assert b0["tp"] == x1_like["tp"] == 0
    assert b0["fp"] == x1_like["fp"] == 0
    assert b0["fn"] == x1_like["fn"] == 37
    assert b0["f1"] == x1_like["f1"] == 0.0
    assert b0["precision"] is None and x1_like["precision"] is None
    assert b0["recall"] == x1_like["recall"] == 0.0


def test_f1_undefined_when_all_zero() -> None:
    m = _prf(0, 0, 0)
    assert m["f1"] is None
    assert m["precision"] is None
    assert m["recall"] is None


def test_dual_reference_and_downstream_share_convention() -> None:
    assert dual_prf(0, 0, 37)["f1"] == 0.0
    assert _prf_counts(0, 0, 37)["f1"] == 0.0
    assert dual_prf(0, 0, 0)["f1"] is None
    assert _prf_counts(0, 0, 0)["f1"] is None


def test_normal_prf_exact() -> None:
    m = _prf(2, 1, 1)
    assert m["precision"] == 2 / 3
    assert m["recall"] == 2 / 3
    assert m["f1"] == 4 / 6
