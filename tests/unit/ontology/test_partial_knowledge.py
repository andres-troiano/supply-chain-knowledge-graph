from __future__ import annotations

from rdflib import Literal
from rdflib.namespace import XSD

from supply_chain_kg.ontology.graphs import load_ontology_graph
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from tests.unit.ontology.conftest import iri, load_fixture


def test_partial_incident_attributes_remain_absent() -> None:
    accepted = load_fixture("partial_attributes.ttl")
    incident = iri("incident", "INC-PARTIAL")
    assert (incident, SC.incidentStatus, None) not in accepted
    assert (incident, SC.incidentType, None) not in accepted
    assert (incident, SC.startDate, None) not in accepted
    result = reason_accepted_graph(accepted)
    assert (incident, SC.incidentStatus, None) not in result.closure_graph
    assert (incident, SC.incidentType, None) not in result.closure_graph
    assert (incident, SC.startDate, None) not in result.closure_graph
    assert (incident, SC.description, Literal("Unclassified event.")) in result.closure_graph


def test_known_dates_and_categories_are_preserved() -> None:
    result = reason_accepted_graph(load_fixture("partial_attributes.ttl"))
    order = iri("order", "ORD-DIRECT")
    item = iri("item", "ITM-A")
    due = Literal("2026-06-01", datatype=XSD.date)
    assert (order, SC.dueDate, due) in result.closure_graph
    assert (item, SC.category, Literal("component")) in result.closure_graph


def test_lead_time_and_quantity_are_not_facility_or_item_attributes() -> None:
    """Lead time and quantity qualify relationships; they are not entity attributes.

    The vocabulary now declares these properties for qualified relationship
    resources. That extension does not attach them to Facility or Item.
    """
    from rdflib.namespace import RDF, RDFS

    graph = load_ontology_graph()
    assert (SC.leadTimeDays, RDFS.domain, SC.Facility) not in graph
    assert (SC.leadTimeDays, RDFS.domain, SC.Item) not in graph
    assert (SC.quantity, RDFS.domain, SC.Facility) not in graph
    assert (SC.quantity, RDFS.domain, SC.Item) not in graph
    accepted = load_fixture("partial_attributes.ttl")
    facility = iri("facility", "FAC-A")
    item = iri("item", "ITM-A")
    assert (facility, SC.leadTimeDays, None) not in accepted
    assert (item, SC.leadTimeDays, None) not in accepted
    assert (facility, SC.quantity, None) not in accepted
    assert (item, SC.quantity, None) not in accepted
    assert (facility, RDF.type, SC.Facility) in accepted
    assert (item, RDF.type, SC.Item) in accepted
