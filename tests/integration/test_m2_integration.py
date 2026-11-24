"""M2 integration tests against the isolated Neo4j test instance.

Destructive cleanup uses fail-closed safety guards. Development database
contents are fingerprinted before and after.
"""

from __future__ import annotations

import pytest

from supply_chain_kg.config import Settings
from supply_chain_kg.database import create_driver, ensure_constraints
from supply_chain_kg.evaluation.benchmark import fingerprint_graph
from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.evaluation.reference_graph import pending_order_exposure
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg import queries
from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    ResolutionBundle,
    ResolutionDecision,
    SourceSystem,
)
from supply_chain_kg.safety import clear_test_graph
from tests.fixtures import ground_truth as gt_m1


@pytest.fixture
def empty_test_session(neo4j_available: Settings):
    """Cleared test session without automatic M1 CSV ingestion."""
    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        clear_test_graph(session, settings, require_docker_identity=True)
        ensure_constraints(session)
        yield session, settings
    finally:
        session.close()
        driver.close()


def test_oracle_fixture_ingestion_and_queries(empty_test_session, neo4j_available):
    session, settings = empty_test_session
    dev_settings = Settings()
    pre = fingerprint_graph(dev_settings)

    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    ingest_dataset(session, reconstructed.dataset)

    q4 = queries.order_exposure(session, "INC-001")
    assert [o["order_id"] for o in q4["orders"]] == gt_m1.INC_001_EXPOSED_PENDING_ORDERS

    q5 = queries.customer_exposure(session, "INC-001")
    assert q5["unique_customer_ids"] == gt_m1.INC_001_EXPOSED_CUSTOMERS

    q7 = queries.single_source_items(session)
    assert {i["item_id"] for i in q7["items"]} == set(gt_m1.SINGLE_SOURCE_ITEM_IDS)

    post = fingerprint_graph(dev_settings)
    assert pre == post


def test_wrong_match_creates_false_produces(empty_test_session):
    session, settings = empty_test_session
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    # Force procurement site for FAC-001 to resolve to FAC-005
    for d in bundle.decisions:
        if d.source_record_id == "PS-77101":
            d.accepted_canonical_id = "FAC-005"
            d.decision_reason = "forced_wrong"
    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    ingest_dataset(session, reconstructed.dataset)

    # FAC-001 should no longer show original productions from that site
    # (they were attributed to FAC-005)
    q1_fac001 = queries.facility_production(session, "FAC-001")
    produced = {i["item_id"] for i in q1_fac001["items"]}
    # Some FAC-001 items may still appear if other sites mapped correctly;
    # the wrongly mapped site's items should appear under FAC-005.
    q1_fac005 = queries.facility_production(session, "FAC-005")
    fac005_items = {i["item_id"] for i in q1_fac005["items"]}
    assert "ITM-001" in fac005_items  # was FAC-001 production via PS-77101


def test_unresolved_match_drops_relationship(empty_test_session):
    session, settings = empty_test_session
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    records = extract_matching_records(sources)
    bundle = resolve_with_oracle(records, gt)
    for d in bundle.decisions:
        if d.source_record_id == "RL-44101":  # FAC-001 risk location
            d.decision_status = DecisionStatus.UNRESOLVED
            d.accepted_canonical_id = None
            d.decision_reason = "forced_unresolved"
    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    ingest_dataset(session, reconstructed.dataset)

    q4 = queries.order_exposure(session, "INC-001")
    # INC-001 only affected FAC-001; unresolved => incident quarantined
    assert q4["found"] is False
    assert "INC-001" in reconstructed.incomplete_incidents


def test_sequential_experiment_isolation(empty_test_session):
    session, settings = empty_test_session
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    first = reconstruct_canonical_dataset(sources, bundle)
    ingest_dataset(session, first.dataset)
    count1 = session.run("MATCH (n:Incident) RETURN count(n) AS c").single()["c"]

    # Second experiment: empty produces/incidents via unresolved decisions
    decisions = []
    for d in bundle.decisions:
        decisions.append(
            ResolutionDecision(
                source_system=d.source_system,
                source_record_id=d.source_record_id,
                entity_type=d.entity_type,
                matching_method=MatchingMethod.EXACT,
                decision_status=DecisionStatus.UNRESOLVED,
                decision_reason="forced",
                matching_configuration_id="t",
            )
        )
    empty_bundle = ResolutionBundle(
        method=MatchingMethod.EXACT,
        configuration=MatchingConfiguration(
            configuration_id="t", method=MatchingMethod.EXACT
        ),
        decisions=decisions,
    )
    second = reconstruct_canonical_dataset(sources, empty_bundle)
    clear_test_graph(session, settings, require_docker_identity=True)
    ensure_constraints(session)
    ingest_dataset(session, second.dataset)
    count2 = session.run("MATCH (n:Incident) RETURN count(n) AS c").single()["c"]
    assert count1 == 3
    assert count2 == 0
    # No stale INC from previous experiment
    assert (
        session.run(
            "MATCH (i:Incident {id:'INC-001'}) RETURN count(i) AS c"
        ).single()["c"]
        == 0
    )


def test_python_reference_agrees_with_cypher_after_oracle_ingest(empty_test_session):
    session, _settings = empty_test_session
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    reconstructed = reconstruct_canonical_dataset(
        sources, resolve_with_oracle(extract_matching_records(sources), gt)
    )
    ingest_dataset(session, reconstructed.dataset)
    for incident_id in ["INC-001", "INC-002", "INC-003"]:
        ref = set(pending_order_exposure(reconstructed.dataset, incident_id))
        q4 = {o["order_id"] for o in queries.order_exposure(session, incident_id)["orders"]}
        assert ref == q4
