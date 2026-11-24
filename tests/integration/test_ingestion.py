"""Neo4j ingestion integration tests (isolated test instance only)."""

from __future__ import annotations

import pytest
from neo4j import Session

from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg.config import Settings
from tests.fixtures.ground_truth import NODE_COUNTS, RELATIONSHIP_COUNTS

pytestmark = pytest.mark.integration


def _count(session: Session, cypher: str) -> int:
    return session.run(cypher).single()["c"]


def test_connection(neo4j_available: Settings) -> None:
    from supply_chain_kg.database import verify_connectivity

    assert verify_connectivity(neo4j_available)


def test_successful_ingestion_and_counts(neo4j_session: Session) -> None:
    for label, expected in NODE_COUNTS.items():
        actual = _count(neo4j_session, f"MATCH (n:{label}) RETURN count(n) AS c")
        assert actual == expected, f"{label}: {actual} != {expected}"

    for rel, expected in RELATIONSHIP_COUNTS.items():
        actual = _count(neo4j_session, f"MATCH ()-[r:{rel}]->() RETURN count(r) AS c")
        assert actual == expected, f"{rel}: {actual} != {expected}"


def test_idempotent_repeated_ingestion(
    neo4j_session: Session, neo4j_available: Settings
) -> None:
    ingest_from_directory(neo4j_session, neo4j_available.resolve_data_dir())
    ingest_from_directory(neo4j_session, neo4j_available.resolve_data_dir())

    for label, expected in NODE_COUNTS.items():
        actual = _count(neo4j_session, f"MATCH (n:{label}) RETURN count(n) AS c")
        assert actual == expected

    for rel, expected in RELATIONSHIP_COUNTS.items():
        actual = _count(neo4j_session, f"MATCH ()-[r:{rel}]->() RETURN count(r) AS c")
        assert actual == expected


def test_uniqueness_constraint_enforcement(neo4j_session: Session) -> None:
    with pytest.raises(Exception):
        neo4j_session.run(
            "CREATE (s:Supplier {id: 'SUP-001', name: 'Duplicate'})"
        ).consume()
