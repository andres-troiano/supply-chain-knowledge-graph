"""Full-content fingerprint determinism and property sensitivity."""

from __future__ import annotations

from types import SimpleNamespace

from supply_chain_kg.evaluation.fingerprint import fingerprint_session


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)


class _FakeSession:
    def __init__(self, node_rows, rel_rows):
        self.node_rows = node_rows
        self.rel_rows = rel_rows

    def run(self, query, **params):
        if "properties(n)" in query:
            return _FakeResult(self.node_rows)
        return _FakeResult(self.rel_rows)


def test_fingerprint_deterministic_regardless_of_row_order() -> None:
    nodes_a = [
        {"labels": ["Item"], "props": {"id": "ITM-2", "name": "B"}},
        {"labels": ["Item"], "props": {"id": "ITM-1", "name": "A"}},
    ]
    nodes_b = list(reversed(nodes_a))
    rels = [
        {
            "type": "USED_IN",
            "start_labels": ["Item"],
            "start_id": "ITM-1",
            "end_labels": ["Item"],
            "end_id": "ITM-2",
            "props": {"quantity": 1.0},
        }
    ]
    fa = fingerprint_session(_FakeSession(nodes_a, rels))
    fb = fingerprint_session(_FakeSession(nodes_b, rels))
    assert fa["digest"] == fb["digest"]


def test_fingerprint_changes_when_property_changes() -> None:
    nodes = [{"labels": ["Facility"], "props": {"id": "FAC-1", "name": "Plant", "city": "A"}}]
    rels = []
    base = fingerprint_session(_FakeSession(nodes, rels))
    changed = fingerprint_session(
        _FakeSession(
            [{"labels": ["Facility"], "props": {"id": "FAC-1", "name": "Plant", "city": "B"}}],
            rels,
        )
    )
    assert base["digest"] != changed["digest"]
    assert base["node_count"] == changed["node_count"]
