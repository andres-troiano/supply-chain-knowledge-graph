"""Offline provenance consistency checks against frozen M5.0 artifacts."""

from __future__ import annotations

from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.provenance_consistency import (
    check_graph_provenance_consistency,
)

_WORLD = REPO_ROOT / "data" / "m5_world" / "development"
_GRAPH = _WORLD / "combined_graph"
_BASE = _WORLD / "base_graph"
_BUNDLE = _WORLD / "provenance" / "combined_provenance_bundle.json"


@pytest.mark.skipif(not _BUNDLE.exists(), reason="frozen M5.0 world not present")
def test_m5_0_combined_graph_provenance_consistency():
    report = check_graph_provenance_consistency(
        graph_dir=_GRAPH,
        provenance_bundle=_BUNDLE,
        base_graph_dir=_BASE,
    )
    assert report.n_expected_edges > 0
    assert report.n_bindings == report.n_expected_edges
    assert report.missing_bindings == []
    assert report.missing_facts_for_bindings == []
    assert report.endpoint_disagreements == []
    assert report.fact_id_disagreements == []
    assert report.extra_bindings == []
    assert report.attribute_mismatches == []
    assert report.novel_edges_without_accepted_support == []
    assert report.nonaccepted_only_positive_edges == []
    assert report.ok is True
    # Provenance-only anchors exist for withheld non-accepted claims; informational only.
    assert report.n_facts >= report.n_bindings
    assert isinstance(report.provenance_only_anchors, list)


@pytest.mark.skipif(not _BUNDLE.exists(), reason="frozen M5.0 world not present")
def test_provenance_only_anchors_are_not_graph_edges():
    report = check_graph_provenance_consistency(
        graph_dir=_GRAPH,
        provenance_bundle=_BUNDLE,
        base_graph_dir=_BASE,
    )
    from supply_chain_kg.evaluation.provenance_consistency import _load_edges, _edge_keys

    edge_keys = _edge_keys(_load_edges(_GRAPH))
    for anchor in report.provenance_only_anchors:
        key = (anchor["predicate"], anchor["subject_id"], anchor["object_id"])
        assert key not in edge_keys
