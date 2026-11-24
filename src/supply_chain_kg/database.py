"""Neo4j driver helpers and constraint management."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from neo4j import Driver, GraphDatabase, Session

from supply_chain_kg.config import Settings

CONSTRAINTS_PATH = Path(__file__).resolve().parents[2] / "queries" / "constraints.cypher"

CONSTRAINT_STATEMENTS = [
    "CREATE CONSTRAINT supplier_id IF NOT EXISTS FOR (n:Supplier) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT facility_id IF NOT EXISTS FOR (n:Facility) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT item_id IF NOT EXISTS FOR (n:Item) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (n:Customer) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT incident_id IF NOT EXISTS FOR (n:Incident) REQUIRE n.id IS UNIQUE",
]


def create_driver(settings: Settings) -> Driver:
    """Create a Neo4j driver from settings. Caller must close the driver."""
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )


@contextmanager
def neo4j_session(settings: Settings) -> Iterator[Session]:
    """Yield a Neo4j session and ensure the driver/session are closed."""
    driver = create_driver(settings)
    try:
        with driver.session(database=settings.neo4j_database) as session:
            yield session
    finally:
        driver.close()


def verify_connectivity(settings: Settings) -> bool:
    """Return True if Bolt connectivity succeeds."""
    driver = create_driver(settings)
    try:
        driver.verify_connectivity()
        return True
    finally:
        driver.close()


def ensure_constraints(session: Session) -> None:
    """Create uniqueness constraints for canonical entity identifiers.

    These statements match ``queries/constraints.cypher``.
    """
    for statement in CONSTRAINT_STATEMENTS:
        session.run(statement).consume()


def clear_graph(session: Session) -> None:
    """Delete all nodes and relationships.

    Intended only for explicitly identified test databases.
    """
    session.run("MATCH (n) DETACH DELETE n").consume()
