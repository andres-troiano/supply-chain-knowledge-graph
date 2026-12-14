"""Live Neo4j extraction and epistemic-boundary tests for RDF export."""

from __future__ import annotations

from datetime import date

import pytest
from rdflib.namespace import RDF

from supply_chain_kg.database import create_driver
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    ItemCategory,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    OrderStatus,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.fidelity import compare_snapshots, evaluate_fidelity
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.pipeline import export_snapshot
from supply_chain_kg.ontology.export.snapshot import snapshot_from_dataset
from supply_chain_kg.ontology.iri import individual_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.safety import clear_test_graph

pytestmark = pytest.mark.integration


def _tiny_dataset() -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id="SUP-A", name="Northwind")],
        facilities=[
            FacilityRecord(
                id="FAC-A",
                name="Plant A",
                country="DE",
                city="Berlin",
                supplier_id="SUP-A",
            )
        ],
        items=[
            ItemRecord(id="ITM-A", name="Sensor", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-B", name="Pump", category=ItemCategory.FINISHED_PRODUCT),
        ],
        customers=[CustomerRecord(id="CUS-A", name="Buyer")],
        orders=[
            OrderRecord(
                id="ORD-A",
                customer_id="CUS-A",
                status=OrderStatus.PENDING,
                due_date=date(2026, 4, 15),
            )
        ],
        incidents=[IncidentRecord(id="INC-A", description="Line stoppage")],
        produces=[
            ProducesRecord(facility_id="FAC-A", item_id="ITM-A", lead_time_days=0),
            ProducesRecord(facility_id="FAC-A", item_id="ITM-B", lead_time_days=None),
        ],
        used_in=[
            UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=4.0)
        ],
        order_items=[OrderItemRecord(order_id="ORD-A", item_id="ITM-B", quantity=2.0)],
        incident_facilities=[
            IncidentFacilityRecord(incident_id="INC-A", facility_id="FAC-A")
        ],
    )


def test_m1_live_extraction_matches_dataset_and_rdf(neo4j_session, dataset, neo4j_available):
    snapshot = extract_canonical_snapshot(
        neo4j_session,
        world_id="m1",
        snapshot_id="m1-test",
        source_description="integration M1 graph",
    )
    reference = snapshot_from_dataset(
        dataset,
        world_id="m1",
        snapshot_id="m1-test",
        source_description="M1 dataset reference",
    )
    comparison = compare_snapshots(reference, snapshot, ignore_fact_id=True)
    assert comparison["exact_set_equality"], comparison["discrepancies"]
    result = export_snapshot(snapshot, run_smoke=True, reference_snapshot=reference)
    assert result.success
    assert result.smoke["status"] == "closure_without_detected_incompatibility"


def test_extraction_is_read_only(neo4j_session, neo4j_available):
    before = neo4j_session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
    extract_canonical_snapshot(
        neo4j_session,
        world_id="m1",
        snapshot_id="m1-readonly",
        source_description="readonly check",
    )
    after = neo4j_session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
    assert before == after


def test_epistemic_boundary_does_not_promote_claims(neo4j_available):
    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        clear_test_graph(session, settings, require_docker_identity=True)
        ingest_dataset(session, _tiny_dataset())
        session.run(
            """
            MERGE (f:CanonicalFact {fact_id: 'FACT-UNACCEPTED'})
            SET f.predicate = 'PRODUCES', f.subject_id = 'FAC-A', f.object_id = 'ITM-B'
            """
        ).consume()
        session.run(
            """
            MERGE (d:ProvDecision {decision_uid: 'DEC-NEG'})
            SET d.disposition = 'rejected'
            WITH d
            MATCH (f:CanonicalFact {fact_id: 'FACT-FAC-A-ITM-A-PRODUCES'})
            MERGE (d)-[:PROV_NEGATES_FACT]->(f)
            """
        ).consume()
        session.run(
            """
            MERGE (af:AttributeFact {attr_fact_id: 'ATTR-ALT'})
            SET af.attribute_name = 'lead_time_days', af.value = '99'
            """
        ).consume()
        snapshot = extract_canonical_snapshot(
            session,
            world_id="fixture-tiny",
            snapshot_id="epistemic",
            source_description="adversarial overlay",
        )
        graph = map_snapshot(snapshot).graph
        facility = individual_iri("fixture-tiny", "facility", "FAC-A")
        item_a = individual_iri("fixture-tiny", "item", "ITM-A")
        item_b = individual_iri("fixture-tiny", "item", "ITM-B")
        assert (facility, SC.produces, item_a) in graph
        assert (facility, SC.produces, item_b) in graph
        produces = list(graph.triples((None, SC.produces, None)))
        assert len(produces) == 2
        fidelity = evaluate_fidelity(snapshot, graph)
        assert fidelity["exact_set_equality"]
        lead_iris = [
            s
            for s in graph.subjects(RDF.type, SC.ProductionRelation)
            if (s, SC.producedItem, item_a) in graph
        ]
        assert len(lead_iris) == 1
        assert int(next(graph.objects(lead_iris[0], SC.leadTimeDays))) == 0
        assert snapshot.provenance_present
        assert all(entity.canonical_id != "FACT-UNACCEPTED" for entity in snapshot.entities)
    finally:
        session.close()
        driver.close()
