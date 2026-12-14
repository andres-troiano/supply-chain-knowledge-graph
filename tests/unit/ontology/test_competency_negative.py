"""Semantic-boundary tests.

Absence of a derived triple means the selected reasoner and configuration did
not derive that conclusion. It is not, by itself, a general proof of logical
non-entailment under every OWL semantics.
"""

from __future__ import annotations

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF

from supply_chain_kg.ontology.graphs import load_ontology_graph
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from tests.unit.ontology.conftest import (
    has_triple,
    inferred,
    iri,
    load_fixture,
    reason_fixture,
    same_as_between,
)


def test_n01_transitive_dependency_does_not_become_direct_used_in() -> None:
    result = reason_fixture("p06_p07_bom.ttl")
    sensor = iri("item", "ITM-SENSOR")
    pump = iri("item", "ITM-PUMP")
    assert inferred(result, sensor, SC.usedInTransitively, pump)
    assert not has_triple(result, sensor, SC.usedIn, pump)


def test_n02_no_self_dependency_without_supporting_facts() -> None:
    result = reason_fixture("p06_p07_bom.ttl")
    for item_id in ("ITM-SENSOR", "ITM-BOARD", "ITM-PUMP"):
        item = iri("item", item_id)
        assert not has_triple(result, item, SC.usedIn, item)
        assert not has_triple(result, item, SC.usedInTransitively, item)


def test_n03_incident_does_not_affect_sibling_facility() -> None:
    result = reason_fixture("n03_sibling_facility.ttl")
    incident = iri("incident", "INC-FIRE")
    sibling = iri("facility", "FAC-B")
    affected = iri("facility", "FAC-A")
    assert has_triple(result, incident, SC.affects, affected)
    assert not has_triple(result, incident, SC.affects, sibling)


def test_n04_missing_producer_is_not_negative_production() -> None:
    result = reason_fixture("n04_unknown_sourcing.ttl")
    item = iri("item", "ITM-UNSOURCED")
    producers = {
        subject
        for subject, predicate, obj in result.closure_graph
        if predicate == SC.produces and obj == item
    }
    inverse_producers = {
        obj
        for subject, predicate, obj in result.closure_graph
        if subject == item and predicate == SC.producedBy
    }
    assert producers == set()
    assert inverse_producers == set()
    ontology = load_ontology_graph()
    assert (SC.doesNotProduce, None, None) not in ontology
    negative_predicates = {
        predicate
        for _, predicate, _ in result.closure_graph
        if "notProduce" in str(predicate) or "noProducer" in str(predicate)
    }
    assert negative_predicates == set()


def test_n05_one_known_producer_does_not_infer_exclusivity() -> None:
    result = reason_fixture("n05_known_single_source.ttl")
    item = iri("item", "ITM-A")
    facility = iri("facility", "FAC-A")
    assert has_triple(result, facility, SC.produces, item)
    ontology = load_ontology_graph()
    exclusivity_terms = [
        SC.exclusivelyProducedBy,
        SC.singleSourced,
        SC.onlyProducer,
    ]
    for term in exclusivity_terms:
        assert (term, RDF.type, None) not in ontology
        assert not any(predicate == term for _, predicate, _ in result.closure_graph)
        assert (item, RDF.type, term) not in result.closure_graph


def test_n06_missing_incident_status_is_not_fabricated() -> None:
    result = reason_fixture("n06_partial_incident.ttl")
    incident = iri("incident", "INC-PARTIAL")
    statuses = {
        obj for _, predicate, obj in result.closure_graph if predicate == SC.incidentStatus
    }
    types = {
        obj for subject, predicate, obj in result.closure_graph
        if subject == incident and predicate == SC.incidentType
    }
    assert statuses == set()
    assert types == set()
    assert (incident, SC.incidentStatus, Literal("open")) not in result.closure_graph
    assert (incident, SC.incidentStatus, Literal("resolved")) not in result.closure_graph


def test_n07_category_does_not_become_subclass_membership() -> None:
    result = reason_fixture("n07_category.ttl")
    item = iri("item", "ITM-PUMP")
    ontology = load_ontology_graph()
    undeclared = (
        URIRef(str(SC) + "FinishedProduct"),
        URIRef(str(SC) + "Component"),
        URIRef(str(SC) + "Subassembly"),
        URIRef(str(SC) + "RawMaterial"),
    )
    for cls in undeclared:
        assert (cls, RDF.type, OWL.Class) not in ontology
        assert (item, RDF.type, cls) not in result.closure_graph
    assert (item, RDF.type, SC.Item) in result.closure_graph
    assert (item, SC.usedIn, iri("item", "ITM-KIT")) in result.closure_graph
    assert (item, SC.requiredBy, iri("order", "ORD-DIRECT")) in result.closure_graph


def test_n08_shared_canonical_ids_do_not_cause_automatic_equality() -> None:
    result = reason_fixture("n08_identity.ttl")
    supplier = iri("supplier", "SHARED")
    customer = iri("customer", "SHARED")
    other_world = iri("supplier", "SHARED", world_id="beta")
    assert supplier != customer != other_world
    assert not same_as_between(result, supplier, customer)
    assert not same_as_between(result, supplier, other_world)
    # Reflexive owl:sameAs may still appear; that is not identity resolution.
    assert (supplier, OWL.sameAs, supplier) in result.closure_graph


def test_n09_structural_exposure_is_not_confirmed_disruption() -> None:
    result = reason_fixture("p09_direct_exposure.ttl")
    incident = iri("incident", "INC-FIRE")
    order = iri("order", "ORD-DIRECT")
    assert inferred(result, incident, SC.structurallyExposesOrder, order)
    ontology = load_ontology_graph()
    disruption_terms = (
        URIRef(str(SC) + "confirmedDelay"),
        URIRef(str(SC) + "confirmedDisruption"),
        URIRef(str(SC) + "inventoryShortage"),
        URIRef(str(SC) + "orderFailure"),
    )
    for term in disruption_terms:
        assert (term, RDF.type, None) not in ontology
        assert not any(
            predicate == term or obj == term for _, predicate, obj in result.closure_graph
        )


def test_n10_no_production_association_without_facility_production_path() -> None:
    result = reason_fixture("n10_unsupported_association.ttl")
    supplier = iri("supplier", "SUP-NORTH")
    item = iri("item", "ITM-A")
    assert not has_triple(result, supplier, SC.hasProductionAssociation, item)


def test_n11_documentary_claim_outside_reasoning_input_does_not_create_domain_fact() -> None:
    accepted = load_fixture("n11_accepted_without_production.ttl")
    claims = load_fixture("n11_claim_only.ttl")
    result = reason_accepted_graph(accepted)
    facility = iri("facility", "FAC-A")
    item = iri("item", "ITM-A")
    assert (facility, SC.produces, item) not in accepted
    assert not has_triple(result, facility, SC.produces, item)
    # The claim graph is independently present and unused.
    assert len(claims) > 0
    union = Graph()
    for triple in accepted:
        union.add(triple)
    for triple in claims:
        union.add(triple)
    leaked = reason_accepted_graph(union)
    # Even if a caller mistakenly unions claims, this fixture stores claims as
    # claim resources rather than domain predicates, so produces is still absent.
    assert not has_triple(leaked, facility, SC.produces, item)


def test_n12_completed_order_can_be_structurally_exposed() -> None:
    result = reason_fixture("n12_completed_order_exposure.ttl")
    incident = iri("incident", "INC-FIRE")
    order = iri("order", "ORD-DONE")
    statuses = {str(value) for value in result.closure_graph.objects(order, SC.orderStatus)}
    assert statuses == {"completed"}
    assert inferred(result, incident, SC.structurallyExposesOrder, order)
