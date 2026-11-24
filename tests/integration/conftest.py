"""Integration test fixtures for the isolated Neo4j test instance.

Isolation strategy
------------------
Integration tests target the ``neo4j-test`` Docker Compose service
(profile ``test``) on ``bolt://127.0.0.1:7688`` with a dedicated volume
and credentials. Destructive cleanup (DETACH DELETE) runs only through
``clear_test_graph``, which fail-closes unless settings match the approved
local test endpoint *and* Docker confirms container ``sckg-neo4j-test``
with the test data volume.

Start the test database (does not remove volumes)::

  docker compose --profile test up -d neo4j-test

Stop the test container while keeping its named volume::

  docker compose stop neo4j-test

Optional: remove only the stopped test container (volume retained)::

  docker compose rm -f neo4j-test

Do **not** use ``docker compose --profile test down -v``: with the ``test``
profile enabled, Compose also activates the default ``neo4j`` development
service, so ``down -v`` would delete development volumes as well.
"""

from __future__ import annotations

import pytest
from neo4j.exceptions import Neo4jError, ServiceUnavailable

from supply_chain_kg.config import Settings
from supply_chain_kg.database import create_driver, ensure_constraints
from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg.models import Dataset
from supply_chain_kg.safety import (
    UnsafeTestTargetError,
    assert_approved_test_settings,
    assert_docker_test_identity,
    clear_test_graph,
)


@pytest.fixture(scope="session")
def neo4j_available(neo4j_test_settings: Settings) -> Settings:
    try:
        assert_approved_test_settings(neo4j_test_settings)
        assert_docker_test_identity()
    except UnsafeTestTargetError as exc:
        pytest.fail(f"Refusing to run integration tests: {exc}")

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
        clear_test_graph(session, settings, require_docker_identity=True)
        ensure_constraints(session)
        ingest_from_directory(session, settings.resolve_data_dir())
        yield session
    finally:
        session.close()
        driver.close()


@pytest.fixture
def ingested_dataset(dataset: Dataset) -> Dataset:
    return dataset
