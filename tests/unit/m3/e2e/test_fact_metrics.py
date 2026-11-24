"""Hand-authored canonical fact evaluation tests for M3.4."""

from __future__ import annotations

from supply_chain_kg.evaluation.e2e.fact_metrics import (
    b0_novel_metrics,
    novel_fact_metrics,
)
from supply_chain_kg.evaluation.construction.dual_reference import compare_a_vs_b


def test_identical_graph_comparison() -> None:
    edges = {("AFFECTS", "I1", "F1"), ("PRODUCES", "F1", "ITM1")}
    m = novel_fact_metrics(edges, edges)
    assert m["overall"]["tp"] == 2
    assert m["overall"]["fp"] == 0
    assert m["overall"]["fn"] == 0
    assert m["overall"]["f1"] == 1.0
    assert m["overall"]["false_promotion_fraction"] == 0.0


def test_missing_and_incorrect_novel_facts() -> None:
    gold = {("AFFECTS", "I1", "F1"), ("PRODUCES", "F1", "ITM1")}
    pred = {("AFFECTS", "I1", "F1"), ("AFFECTS", "I2", "F9")}
    m = novel_fact_metrics(pred, gold)
    assert m["overall"]["tp"] == 1
    assert m["overall"]["fp"] == 1
    assert m["overall"]["fn"] == 1
    assert abs(m["overall"]["f1"] - 0.5) < 1e-9


def test_empty_prediction_and_b0() -> None:
    gold = {("AFFECTS", "I1", "F1")}
    m = novel_fact_metrics(set(), gold)
    assert m["overall"]["precision"] is None
    assert m["overall"]["recall"] == 0.0
    assert m["overall"]["false_promotion_fraction"] is None
    b0 = b0_novel_metrics(gold)
    assert b0["overall"]["precision"] is None
    assert b0["overall"]["recall"] == 0.0
    assert b0["overall"]["fn"] == 1


def test_reference_a_b_disagreement() -> None:
    a = {("AFFECTS", "I1", "F1"), ("PRODUCES", "F1", "ITM1")}
    b = {("AFFECTS", "I1", "F1")}
    d = compare_a_vs_b(a, b)
    assert d["only_in_reference_a"] == [("PRODUCES", "F1", "ITM1")]
    assert d["only_in_reference_b"] == []
    assert d["intersection_count"] == 1


def test_duplicate_assertions_deduped_by_edge_set() -> None:
    # Metrics operate on unique edges; duplicate supporting assertions do not inflate TP.
    gold = {("AFFECTS", "I1", "F1")}
    pred = {("AFFECTS", "I1", "F1")}
    m = novel_fact_metrics(pred, gold)
    assert m["overall"]["tp"] == 1
