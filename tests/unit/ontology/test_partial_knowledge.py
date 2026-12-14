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
    graph = load_ontology_graph()
    from rdflib.namespace import RDFS

    assert (SC.leadTimeDays, RDFS.domain, SC.Facility) not in graph
    assert (SC.leadTimeDays, RDFS.domain, SC.Item) not in graph
    assert (SC.quantity, RDFS.domain, SC.Facility) not in graph
    assert (SC.quantity, RDFS.domain, SC.Item) not in graph
    assert (SC.leadTimeDays, RDFS.range, None) in graph
    assert (SC.quantity, RDFS.range, None) in graph
