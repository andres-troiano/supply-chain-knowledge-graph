"""Dual-reference A/B novel-edge comparison helpers."""

from __future__ import annotations

from supply_chain_kg.evaluation.construction.dual_reference import (
    compare_a_vs_b,
    compare_edges,
    edge_key,
)


def test_compare_edges_basic() -> None:
    pred = {
        edge_key("AFFECTS", "I1", "F1"),
        edge_key("PRODUCES", "F2", "IT1"),  # FP vs ref
    }
    ref = {
        edge_key("AFFECTS", "I1", "F1"),
        edge_key("PRODUCES", "F3", "IT2"),  # FN
    }
    m = compare_edges(pred, ref)
    assert m["tp"] == 1
    assert m["fp"] == 1
    assert m["fn"] == 1


def test_a_vs_b_lists_discrepancies() -> None:
    a = {edge_key("PRODUCES", "F1", "IT1")}
    b: set[tuple[str, str, str]] = set()
    d = compare_a_vs_b(a, b)
    assert d["only_in_reference_a"] == [("PRODUCES", "F1", "IT1")]
    assert d["only_in_reference_b"] == []
    assert d["reference_a_count"] == 1
    assert d["reference_b_count"] == 0
