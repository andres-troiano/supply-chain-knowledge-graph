"""Integration checks for full-content fingerprint and live parity helpers."""

from __future__ import annotations

import pytest

from supply_chain_kg.config import Settings
from supply_chain_kg.database import create_driver, ensure_constraints
from supply_chain_kg.evaluation.benchmark import fingerprint_graph
from supply_chain_kg.evaluation.fingerprint import fingerprint_graph_full
from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.safety import clear_test_graph


@pytest.fixture
def empty_test_session(neo4j_available: Settings):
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


def test_full_content_fingerprint_stable_and_property_sensitive(
    empty_test_session, neo4j_available
):
    session, settings = empty_test_session
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    reconstructed = reconstruct_canonical_dataset(
        sources, resolve_with_oracle(extract_matching_records(sources), gt)
    )
    ingest_dataset(session, reconstructed.dataset)
    fp1 = fingerprint_graph_full(settings)
    fp2 = fingerprint_graph_full(settings)
    assert fp1["digest"] == fp2["digest"]

    # Property-only change on an existing node
    session.run(
        "MATCH (f:Facility {id: 'FAC-001'}) SET f.city = $city",
        city="PropertyProbeCity",
    ).consume()
    fp3 = fingerprint_graph_full(settings)
    assert fp3["digest"] != fp1["digest"]
    assert fp3["node_count"] == fp1["node_count"]

    # Restore for cleanliness within the isolated test DB
    session.run(
        "MATCH (f:Facility {id: 'FAC-001'}) SET f.city = $city",
        city="Stuttgart",
    ).consume()


def test_dev_fingerprint_helper_includes_digest():
    # Read-only against whatever is configured; just ensure schema of helper
    settings = Settings()
    # May point at development; read-only fingerprint is allowed
    fp = fingerprint_graph(settings)
    assert "digest" in fp
    assert fp.get("algorithm") == "sha256-full-content-v1"
