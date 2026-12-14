from __future__ import annotations

import pytest

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.provenance.extract import extract_accepted_and_provenance
from supply_chain_kg.ontology.provenance.pipeline import export_provenance_dataset

pytestmark = pytest.mark.integration


def test_m1_provenance_overlay_is_unavailable(neo4j_session) -> None:
    canonical, overlay = extract_accepted_and_provenance(
        neo4j_session,
        world_id="m1",
        snapshot_id="m1-m7-5-integration",
        source_description="M1 integration provenance extraction",
    )
    assert overlay.provenance_present() is False
    result = export_provenance_dataset(canonical, overlay)
    accepted = map_snapshot(canonical).graph
    assert content_digest(accepted) == content_digest(result.accepted_graph)
    assert result.manifest["resource_counts"]["assertions"] == 0
    assert result.success
