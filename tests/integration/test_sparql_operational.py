import pytest

from supply_chain_kg import queries
from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.sparql.normalize import normalize_q1, normalize_q4, normalize_q7
from supply_chain_kg.ontology.sparql.queries import (
    q1_facility_production,
    q4_order_exposure,
    q7_single_source_items,
)
from supply_chain_kg.ontology.sparql.reference_operational import (
    q1_reference,
    q4_reference,
    q7_reference,
)

pytestmark = pytest.mark.integration


def test_live_q1_q4_q7_match_independent_reference(neo4j_session, dataset):
    snapshot = extract_canonical_snapshot(
        neo4j_session,
        world_id="m1",
        snapshot_id="m1-sparql",
        source_description="integration",
    )
    explicit = map_snapshot(snapshot).graph
    bundle = build_semantic_graphs(explicit)
    assert bundle.publishable

    expected_q1 = normalize_q1(q1_reference(dataset, "FAC-001"))
    assert normalize_q1(queries.facility_production(neo4j_session, "FAC-001")) == expected_q1
    assert normalize_q1(q1_facility_production(explicit, "m1", "FAC-001")) == expected_q1
    assert (
        normalize_q1(q1_facility_production(bundle.query_materialized, "m1", "FAC-001"))
        == expected_q1
    )

    expected_q4 = normalize_q4(q4_reference(dataset, "INC-001", 10))
    assert normalize_q4(queries.order_exposure(neo4j_session, "INC-001", 10)) == expected_q4
    assert normalize_q4(q4_order_exposure(explicit, "m1", "INC-001", 10)) == expected_q4

    expected_q7 = normalize_q7(q7_reference(dataset))
    assert normalize_q7(queries.single_source_items(neo4j_session)) == expected_q7
    assert normalize_q7(q7_single_source_items(explicit)) == expected_q7
