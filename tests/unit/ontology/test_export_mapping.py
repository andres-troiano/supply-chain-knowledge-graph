from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import RDF, XSD

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.fidelity import evaluate_fidelity
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.pipeline import (
    assert_reload_equivalent,
    export_snapshot,
    graphs_equivalent,
    reload_turtle,
    serialize_accepted_turtle,
)
from supply_chain_kg.ontology.export.snapshot import (
    CanonicalEntity,
    CanonicalRelationship,
    CanonicalSnapshot,
    snapshot_from_dataset,
)
from supply_chain_kg.ontology.iri import individual_iri, relationship_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "ontology" / "export"


def _tiny_snapshot(world_id: str = "fixture-tiny") -> CanonicalSnapshot:
    raw = json.loads((FIXTURE_DIR / "tiny_snapshot.json").read_text(encoding="utf-8"))
    entities = [
        CanonicalEntity("Supplier", row["id"], row) for row in raw["entities"]["Supplier"]
    ]
    entities += [
        CanonicalEntity("Facility", row["id"], row) for row in raw["entities"]["Facility"]
    ]
    entities += [CanonicalEntity("Item", row["id"], row) for row in raw["entities"]["Item"]]
    entities += [
        CanonicalEntity("Customer", row["id"], row) for row in raw["entities"]["Customer"]
    ]
    entities += [
        CanonicalEntity(
            "Order",
            row["id"],
            {
                "id": row["id"],
                "status": row["status"],
                "due_date": date.fromisoformat(row["due_date"]),
            },
        )
        for row in raw["entities"]["Order"]
    ]
    entities += [
        CanonicalEntity("Incident", row["id"], row) for row in raw["entities"]["Incident"]
    ]
    relationships = [
        CanonicalRelationship("OPERATES", "Supplier", "SUP-A", "Facility", "FAC-A", {}),
        CanonicalRelationship(
            "PRODUCES",
            "Facility",
            "FAC-A",
            "Item",
            "ITM-A",
            {"lead_time_days": 0},
            "FACT-FAC-A-ITM-A-PRODUCES",
        ),
        CanonicalRelationship("PRODUCES", "Facility", "FAC-A", "Item", "ITM-B", {}),
        CanonicalRelationship(
            "USED_IN", "Item", "ITM-A", "Item", "ITM-B", {"quantity": 4.0}
        ),
        CanonicalRelationship(
            "REQUIRED_BY", "Item", "ITM-B", "Order", "ORD-A", {"quantity": 2.0}
        ),
        CanonicalRelationship("PLACES", "Customer", "CUS-A", "Order", "ORD-A", {}),
        CanonicalRelationship("AFFECTS", "Incident", "INC-A", "Facility", "FAC-A", {}),
    ]
    return CanonicalSnapshot(
        world_id=world_id,
        snapshot_id="fixture-tiny-1",
        source_description="hand-built tiny snapshot",
        entities=entities,
        relationships=relationships,
    )


def test_tiny_fixture_matches_independent_expected_turtle() -> None:
    mapped = map_snapshot(_tiny_snapshot()).graph
    expected = Graph()
    expected.parse(FIXTURE_DIR / "tiny_accepted.ttl", format="turtle")
    # Independent expected Turtle omits fact_id, which the mapping fixture includes.
    mapped_without_fact = Graph()
    for triple in mapped:
        if triple[1] != SC.canonicalFactId:
            mapped_without_fact.add(triple)
    assert graphs_equivalent(mapped_without_fact, expected)


def test_all_six_entity_and_relationship_types_are_mapped() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    for cls in (SC.Supplier, SC.Facility, SC.Item, SC.Customer, SC.Order, SC.Incident):
        assert list(graph.subjects(RDF.type, cls))
    for pred in (SC.operates, SC.produces, SC.usedIn, SC.requiredBy, SC.places, SC.affects):
        assert list(graph.triples((None, pred, None)))


def test_known_zero_lead_time_is_distinct_from_missing() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    known = relationship_iri(
        "fixture-tiny", "produces", "facility", "FAC-A", "item", "ITM-A"
    )
    missing = relationship_iri(
        "fixture-tiny", "produces", "facility", "FAC-A", "item", "ITM-B"
    )
    values = list(graph.objects(known, SC.leadTimeDays))
    assert len(values) == 1
    assert int(values[0]) == 0
    assert values[0].datatype == XSD.integer
    assert list(graph.objects(missing, SC.leadTimeDays)) == []
    assert (missing, RDF.type, SC.ProductionRelation) in graph


def test_relationship_identity_is_stable_when_attributes_change() -> None:
    snapshot = _tiny_snapshot()
    first = relationship_iri(
        snapshot.world_id, "used_in", "item", "ITM-A", "item", "ITM-B"
    )
    snapshot.relationships[3] = CanonicalRelationship(
        "USED_IN", "Item", "ITM-A", "Item", "ITM-B", {"quantity": 9.0}
    )
    second = relationship_iri(
        snapshot.world_id, "used_in", "item", "ITM-A", "item", "ITM-B"
    )
    assert first == second
    graph = map_snapshot(snapshot).graph
    assert float(next(graph.objects(first, SC.quantity))) == 9.0


def test_cross_world_identity_isolation() -> None:
    left = individual_iri("world-a", "supplier", "SUP-A")
    right = individual_iri("world-b", "supplier", "SUP-A")
    assert left != right
    rel_left = relationship_iri(
        "world-a", "operates", "supplier", "SUP-A", "facility", "FAC-A"
    )
    rel_right = relationship_iri(
        "world-b", "operates", "supplier", "SUP-A", "facility", "FAC-A"
    )
    assert rel_left != rel_right


def test_snapshot_identity_is_not_part_of_individual_iris() -> None:
    a = _tiny_snapshot()
    b = _tiny_snapshot()
    b.snapshot_id = "another-snapshot"
    assert map_snapshot(a).entity_iris == map_snapshot(b).entity_iris
    assert content_digest(map_snapshot(a).graph) == content_digest(map_snapshot(b).graph)


def test_derived_predicates_are_not_exported() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    for pred in (
        SC.producedBy,
        SC.hasConstituent,
        SC.placedBy,
        SC.usedInTransitively,
        SC.hasProductionAssociation,
        SC.structurallyExposesOrder,
        SC.structurallyExposesCustomer,
    ):
        assert list(graph.triples((None, pred, None))) == []
    supplier = individual_iri("fixture-tiny", "supplier", "SUP-A")
    assert (supplier, RDF.type, SC.Organization) not in graph


def test_unexpected_property_and_invalid_endpoint_fail_explicitly() -> None:
    snapshot = _tiny_snapshot()
    snapshot.entities[0] = CanonicalEntity(
        "Supplier", "SUP-A", {"id": "SUP-A", "name": "Northwind", "country": "DE"}
    )
    with pytest.raises(ExportError):
        map_snapshot(snapshot)
    snapshot = _tiny_snapshot()
    snapshot.relationships[0] = CanonicalRelationship(
        "OPERATES", "Facility", "FAC-A", "Supplier", "SUP-A", {}
    )
    with pytest.raises(ExportError):
        map_snapshot(snapshot)


def test_duplicate_relationship_fails() -> None:
    snapshot = _tiny_snapshot()
    snapshot.relationships.append(snapshot.relationships[0])
    with pytest.raises(ExportError):
        map_snapshot(snapshot)


def test_missing_optional_incident_fields_remain_absent() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    incident = individual_iri("fixture-tiny", "incident", "INC-A")
    assert list(graph.objects(incident, SC.incidentType)) == []
    assert list(graph.objects(incident, SC.incidentStatus)) == []
    assert list(graph.objects(incident, SC.startDate)) == []
    assert [str(v) for v in graph.objects(incident, SC.description)] == ["Line stoppage"]


def test_serialization_reload_and_digest_are_stable() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    assert_reload_equivalent(graph)
    reloaded = reload_turtle(serialize_accepted_turtle(graph))
    assert content_digest(graph) == content_digest(reloaded)
    again = map_snapshot(_tiny_snapshot()).graph
    assert content_digest(graph) == content_digest(again)


def test_fidelity_and_manifest_against_tiny_snapshot() -> None:
    result = export_snapshot(_tiny_snapshot(), run_smoke=True)
    assert result.success
    assert result.fidelity["exact_set_equality"]
    assert result.manifest["entity_counts"]["Supplier"] == 1
    assert result.manifest["direct_relationship_counts"]["PRODUCES"] == 2
    assert result.manifest["missing_optional_attribute_counts"]["produces_lead_time_days"] == 1
    assert result.manifest["content_digest"] == content_digest(result.accepted_graph)
    assert result.smoke is not None
    assert result.smoke["accepted_unchanged"]
    assert result.smoke["status"] == "closure_without_detected_incompatibility"


def test_reasoner_input_immutability_and_incompatibility_handling() -> None:
    graph = map_snapshot(_tiny_snapshot()).graph
    before = set(graph)
    result = reason_accepted_graph(graph)
    assert set(graph) == before
    assert result.incompatible is False

    bad = Graph()
    for triple in graph:
        bad.add(triple)
    facility = individual_iri("fixture-tiny", "facility", "FAC-A")
    bad.add((facility, RDF.type, SC.Organization))
    smoke_graph = bad
    reasoned = reason_accepted_graph(smoke_graph)
    assert reasoned.incompatible
    from supply_chain_kg.ontology.export.smoke import run_reasoning_smoke_test

    report = run_reasoning_smoke_test(smoke_graph)
    assert report["status"] == "incompatible_not_validated"
    assert report["publishable_inferences"] is False


def test_m1_dataset_mapping_is_faithful(dataset) -> None:
    snapshot = snapshot_from_dataset(
        dataset,
        world_id="m1",
        snapshot_id="m1-offline",
        source_description="M1 structured reference",
    )
    result = export_snapshot(snapshot, run_smoke=True)
    assert result.success
    assert result.fidelity["entity_fidelity"]["Supplier"]["expected"] == len(dataset.suppliers)
    assert result.smoke["hasProductionAssociation"] > 0
    assert result.smoke["usedInTransitively"] > 0
    assert result.smoke["structurallyExposesOrder"] > 0
    assert result.smoke["structurallyExposesCustomer"] > 0
    supplier = individual_iri("m1", "supplier", dataset.suppliers[0].id)
    assert (supplier, RDF.type, SC.Organization) not in result.accepted_graph
