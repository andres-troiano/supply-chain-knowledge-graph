import pytest

from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.validation import ValidationProfile, validate_graph

pytestmark = pytest.mark.integration


def test_extracted_m1_graph_conforms_to_canonical_export_profile(neo4j_session):
    snapshot = extract_canonical_snapshot(
        neo4j_session,
        world_id="m1",
        snapshot_id="m1-shacl",
        source_description="integration",
    )
    graph = map_snapshot(snapshot).graph
    outcome = validate_graph(graph, profile=ValidationProfile.CANONICAL_EXPORT)
    assert outcome.status == "conforming"
    assert outcome.conforms is True
