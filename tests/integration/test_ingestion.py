"""Neo4j ingestion integration tests (isolated test instance only)."""

from __future__ import annotations

from copy import deepcopy

import pytest
from neo4j import Session
from neo4j.exceptions import ClientError

from supply_chain_kg.config import Settings
from supply_chain_kg.ingestion import (
    OwnershipConflictError,
    ingest_dataset,
    ingest_from_directory,
    prepare_dataset,
)
from supply_chain_kg.models import FacilityRecord, OrderRecord
from tests.fixtures.ground_truth import NODE_COUNTS, RELATIONSHIP_COUNTS

pytestmark = pytest.mark.integration


def _count(session: Session, cypher: str) -> int:
    return session.run(cypher).single()["c"]


def _fingerprint(session: Session) -> dict[str, object]:
    """Deterministic read-only snapshot of graph identity for preservation checks."""
    nodes = [
        dict(record)
        for record in session.run(
            """
            MATCH (n)
            RETURN labels(n) AS labels, n.id AS id, properties(n) AS props
            ORDER BY labels(n), n.id
            """
        )
    ]
    rels = [
        dict(record)
        for record in session.run(
            """
            MATCH (a)-[r]->(b)
            RETURN type(r) AS type, a.id AS start_id, b.id AS end_id, properties(r) AS props
            ORDER BY type(r), a.id, b.id
            """
        )
    ]
    return {"nodes": nodes, "relationships": rels}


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
    with pytest.raises(ClientError):
        neo4j_session.run(
            "CREATE (s:Supplier {id: 'SUP-001', name: 'Duplicate'})"
        ).consume()


def test_reingest_unchanged_ownership_succeeds(
    neo4j_session: Session, neo4j_available: Settings
) -> None:
    before = _fingerprint(neo4j_session)
    ingest_from_directory(neo4j_session, neo4j_available.resolve_data_dir())
    assert _fingerprint(neo4j_session) == before


def test_reject_order_ownership_change_preserves_graph(
    neo4j_session: Session, neo4j_available: Settings
) -> None:
    before = _fingerprint(neo4j_session)
    dataset = prepare_dataset(neo4j_available.resolve_data_dir())
    mutated = deepcopy(dataset)
    original = mutated.orders[0]
    # Point ORD-001 at a different existing customer
    other_customer = next(c.id for c in mutated.customers if c.id != original.customer_id)
    mutated.orders[0] = OrderRecord(
        id=original.id,
        customer_id=other_customer,
        status=original.status,
        due_date=original.due_date,
    )

    with pytest.raises(OwnershipConflictError, match=original.id):
        ingest_dataset(neo4j_session, mutated)

    assert _fingerprint(neo4j_session) == before
    places = neo4j_session.run(
        """
        MATCH (c:Customer)-[:PLACES]->(o:Order {id: $order_id})
        RETURN collect(c.id) AS customers
        """,
        order_id=original.id,
    ).single()["customers"]
    assert places == [original.customer_id]


def test_reject_facility_ownership_change_preserves_graph(
    neo4j_session: Session, neo4j_available: Settings
) -> None:
    before = _fingerprint(neo4j_session)
    dataset = prepare_dataset(neo4j_available.resolve_data_dir())
    mutated = deepcopy(dataset)
    original = next(f for f in mutated.facilities if f.id == "FAC-001")
    other_supplier = next(s.id for s in mutated.suppliers if s.id != original.supplier_id)
    mutated.facilities = [
        FacilityRecord(
            id=f.id,
            name=f.name,
            country=f.country,
            city=f.city,
            supplier_id=other_supplier if f.id == "FAC-001" else f.supplier_id,
        )
        for f in mutated.facilities
    ]

    with pytest.raises(OwnershipConflictError, match="FAC-001"):
        ingest_dataset(neo4j_session, mutated)

    assert _fingerprint(neo4j_session) == before
    operators = neo4j_session.run(
        """
        MATCH (s:Supplier)-[:OPERATES]->(f:Facility {id: 'FAC-001'})
        RETURN collect(s.id) AS suppliers
        """
    ).single()["suppliers"]
    assert operators == [original.supplier_id]
