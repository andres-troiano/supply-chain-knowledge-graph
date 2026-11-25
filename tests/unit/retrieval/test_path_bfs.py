"""Unit tests for bounded BOM BFS path selection (no Neo4j)."""

from __future__ import annotations

from supply_chain_kg.retrieval.paths import BomEdge, shortest_bom_paths_to_items


def _adj(edges: list[tuple[str, str]]) -> dict[str, list[BomEdge]]:
    from collections import defaultdict

    adj: dict[str, list[BomEdge]] = defaultdict(list)
    for a, b in edges:
        adj[a].append(BomEdge(parent_id=b, quantity=1, fact_id=f"USED_IN:{a}:{b}"))
    return adj


def test_diamond_two_shortest_paths_when_k_allows():
    # A -> B -> D
    # A -> C -> D
    adj = _adj([("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
    paths = shortest_bom_paths_to_items(
        starts=["A"], targets={"D"}, adj=adj, max_depth=3, max_paths_per_target=2
    )
    got = sorted(tuple(p) for p in paths["D"])
    assert got == [("A", "B", "D"), ("A", "C", "D")]


def test_single_path_when_k_is_one():
    adj = _adj([("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
    paths = shortest_bom_paths_to_items(
        starts=["A"], targets={"D"}, adj=adj, max_depth=3, max_paths_per_target=1
    )
    assert len(paths["D"]) == 1
    assert paths["D"][0][0] == "A" and paths["D"][0][-1] == "D"


def test_depth_zero_start_is_target():
    adj = _adj([("A", "B")])
    paths = shortest_bom_paths_to_items(
        starts=["A"], targets={"A", "B"}, adj=adj, max_depth=0, max_paths_per_target=1
    )
    assert paths["A"] == [["A"]]
    assert "B" not in paths or not paths["B"]


def test_depth_bound_excludes_deeper():
    adj = _adj([("A", "B"), ("B", "C"), ("C", "D")])
    shallow = shortest_bom_paths_to_items(
        starts=["A"], targets={"D"}, adj=adj, max_depth=2, max_paths_per_target=1
    )
    deep = shortest_bom_paths_to_items(
        starts=["A"], targets={"D"}, adj=adj, max_depth=3, max_paths_per_target=1
    )
    assert "D" not in shallow or not shallow["D"]
    assert deep["D"] == [["A", "B", "C", "D"]]


def test_multi_source_converges():
    # S1 -> M -> T and S2 -> M -> T
    adj = _adj([("S1", "M"), ("S2", "M"), ("M", "T")])
    paths = shortest_bom_paths_to_items(
        starts=["S1", "S2"], targets={"T"}, adj=adj, max_depth=5, max_paths_per_target=2
    )
    starts_seen = {p[0] for p in paths["T"]}
    assert starts_seen <= {"S1", "S2"}
    assert all(p[-1] == "T" for p in paths["T"])
