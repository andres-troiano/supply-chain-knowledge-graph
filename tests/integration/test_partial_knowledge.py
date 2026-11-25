"""Neo4j persistence and query tests for M4.1 incomplete knowledge."""

from __future__ import annotations

from copy import deepcopy
from datetime import date

import pytest
from neo4j import Session

from supply_chain_kg import queries
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.models import (
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    ProducesRecord,
    SupplierRecord,
)

pytestmark = pytest.mark.integration


def _partial_dataset() -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id="SUP-P1", name="Partial Sup")],
        facilities=[
            FacilityRecord(
                id="FAC-P1",
                name="Partial Plant",
                country="DE",
                city="Munich",
                supplier_id="SUP-P1",
            ),
            FacilityRecord(
                id="FAC-P2",
                name="Alt Plant",
                country="DE",
                city="Berlin",
                supplier_id="SUP-P1",
            ),
        ],
        items=[ItemRecord(id="ITM-P1", name="Partial Item", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        incidents=[
            IncidentRecord(
                id="INC-P1",
                type=IncidentType.NATURAL_DISASTER,
                start_date=date(2026, 1, 24),
                status=None,
                description="Flooding event in the Munich area",
            ),
            IncidentRecord(
                id="INC-P2",
                type=None,
                start_date=None,
                status=None,
                description="Unclassified disruption at Alt Plant",
            ),
        ],
        produces=[
            ProducesRecord(facility_id="FAC-P1", item_id="ITM-P1", lead_time_days=None),
            ProducesRecord(facility_id="FAC-P2", item_id="ITM-P1", lead_time_days=9),
        ],
        used_in=[],
        order_items=[],
        incident_facilities=[
            IncidentFacilityRecord(incident_id="INC-P1", facility_id="FAC-P1"),
            IncidentFacilityRecord(incident_id="INC-P2", facility_id="FAC-P2"),
        ],
    )


@pytest.fixture
def partial_session(neo4j_available):
    """Cleared test DB with only the partial-knowledge dataset (no synthetic seed)."""
    from supply_chain_kg.database import create_driver, ensure_constraints
    from supply_chain_kg.safety import clear_test_graph

    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        clear_test_graph(session, settings, require_docker_identity=True)
        ensure_constraints(session)
        ingest_dataset(session, _partial_dataset())
        yield session
    finally:
        session.close()
        driver.close()


def test_incomplete_incidents_and_produces_persist(partial_session: Session) -> None:
    row = partial_session.run(
        """
        MATCH (inc:Incident {id: 'INC-P1'})
        RETURN inc.type AS type, inc.status AS status, inc.description AS description,
               toString(inc.start_date) AS start_date
        """
    ).single()
    assert row["type"] == "natural_disaster"
    assert row["status"] is None
    assert row["description"] == "Flooding event in the Munich area"
    assert row["start_date"] == "2026-01-24"

    row2 = partial_session.run(
        """
        MATCH (inc:Incident {id: 'INC-P2'})
        RETURN inc.type AS type, inc.start_date AS start_date, inc.status AS status,
               inc.description AS description
        """
    ).single()
    assert row2["type"] is None
    assert row2["start_date"] is None
    assert row2["status"] is None
    assert row2["description"]

    lt = partial_session.run(
        """
        MATCH (:Facility {id: 'FAC-P1'})-[r:PRODUCES]->(:Item {id: 'ITM-P1'})
        RETURN r.lead_time_days AS lead_time_days
        """
    ).single()
    assert lt["lead_time_days"] is None


def test_missing_incoming_does_not_erase_known_values(partial_session: Session) -> None:
    # First establish a known status, then re-ingest with status unknown.
    known = _partial_dataset()
    known.incidents[0] = IncidentRecord(
        id="INC-P1",
        type=IncidentType.NATURAL_DISASTER,
        start_date=date(2026, 1, 24),
        status=IncidentStatus.OPEN,
        description="Flooding event in the Munich area",
    )
    known.produces[0] = ProducesRecord(
        facility_id="FAC-P1", item_id="ITM-P1", lead_time_days=12
    )
    ingest_dataset(partial_session, known)

    incomplete = deepcopy(known)
    incomplete.incidents[0] = IncidentRecord(
        id="INC-P1",
        type=IncidentType.NATURAL_DISASTER,
        start_date=date(2026, 1, 24),
        status=None,
        description=None,
    )
    incomplete.produces[0] = ProducesRecord(
        facility_id="FAC-P1", item_id="ITM-P1", lead_time_days=None
    )
    ingest_dataset(partial_session, incomplete)

    row = partial_session.run(
        """
        MATCH (inc:Incident {id: 'INC-P1'})
        OPTIONAL MATCH (:Facility {id: 'FAC-P1'})-[r:PRODUCES]->(:Item {id: 'ITM-P1'})
        RETURN inc.status AS status, inc.description AS description,
               r.lead_time_days AS lead_time_days
        """
    ).single()
    assert row["status"] == "open"
    assert row["description"] == "Flooding event in the Munich area"
    assert row["lead_time_days"] == 12


def test_idempotent_incomplete_ingest_no_duplicates(partial_session: Session) -> None:
    ingest_dataset(partial_session, _partial_dataset())
    ingest_dataset(partial_session, _partial_dataset())
    counts = partial_session.run(
        """
        MATCH (inc:Incident) RETURN count(inc) AS incidents
        """
    ).single()
    assert counts["incidents"] == 2
    prod = partial_session.run(
        "MATCH ()-[r:PRODUCES]->() RETURN count(r) AS c"
    ).single()
    assert prod["c"] == 2
    affects = partial_session.run(
        "MATCH ()-[r:AFFECTS]->() RETURN count(r) AS c"
    ).single()
    assert affects["c"] == 2


def test_structural_queries_with_unknown_lead_time_and_status(partial_session: Session) -> None:
    q1 = queries.facility_production(partial_session, "FAC-P1")
    assert q1["found"] is True
    assert len(q1["items"]) == 1
    assert q1["items"][0]["lead_time_days"] is None

    q6 = queries.alternative_sources(partial_session, "INC-P1")
    assert q6["found"] is True
    assert len(q6["items"]) == 1
    alts = q6["items"][0]["alternatives"]
    assert any(a["facility_id"] == "FAC-P2" for a in alts)

    q7 = queries.single_source_items(partial_session)
    # ITM-P1 has two producers → not single-source
    assert all(i["item_id"] != "ITM-P1" for i in q7["items"])

    # Incident with unknown status remains structurally queryable (no status filter).
    assert queries.entity_exists(partial_session, "Incident", "INC-P1")
