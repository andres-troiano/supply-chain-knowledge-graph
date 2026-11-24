"""Integration test fixtures for the isolated Neo4j test instance.

Isolation strategy
------------------
Integration tests target the ``neo4j-test`` Docker Compose service
(profile ``test``) on ``bolt://127.0.0.1:7688`` with a dedicated volume
and credentials. Destructive cleanup (DETACH DELETE) is performed only
against this test instance — never against the development database on
port 7687.

Start the test database:
  docker compose --profile test up -d neo4j-test

Stop / remove test resources (destroys test volume data):
  docker compose --profile test down -v
"""

from __future__ import annotations

import pytest
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from supply_chain_kg.config import Settings
from supply_chain_kg.database import clear_graph, create_driver, ensure_constraints
from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg.models import Dataset


def _is_test_uri(settings: Settings) -> bool:
    return "7688" in settings.neo4j_uri


@pytest.fixture(scope="session")
def neo4j_available(neo4j_test_settings: Settings) -> Settings:
    if not _is_test_uri(neo4j_test_settings):
        pytest.fail(
            "Refusing to run integration tests: NEO4J_URI is not the isolated "
            "test instance on port 7688."
        )
    driver = create_driver(neo4j_test_settings)
    try:
        driver.verify_connectivity()
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        pytest.skip(
            f"Neo4j test instance unavailable at {neo4j_test_settings.neo4j_uri}: {exc}. "
            "Start it with: docker compose --profile test up -d neo4j-test"
        )
    finally:
        driver.close()
    return neo4j_test_settings


@pytest.fixture
def neo4j_session(neo4j_available: Settings):
    """Yield a session against a freshly cleared, ingested test database."""
    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        if not _is_test_uri(settings):
            pytest.fail("Safety check failed: refusing destructive ops on non-test URI")
        clear_graph(session)
        ensure_constraints(session)
        ingest_from_directory(session, settings.resolve_data_dir())
        yield session
    finally:
        session.close()
        driver.close()


@pytest.fixture
def ingested_dataset(dataset: Dataset) -> Dataset:
    return dataset
