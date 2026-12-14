from __future__ import annotations

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from supply_chain_kg.ontology.graphs import load_ontology_graph, ontology_path
from supply_chain_kg.ontology.namespaces import (
    DOMAIN_CLASS_NAMES,
    DOMAIN_DATATYPE_PROPERTY_NAMES,
    DOMAIN_OBJECT_PROPERTY_NAMES,
    ONTOLOGY_IRI,
    ONTOLOGY_VERSION,
    ONTOLOGY_VERSION_IRI,
    SC,
)
from supply_chain_kg.ontology.reasoning import serialize_graph


def test_ontology_turtle_parses() -> None:
    graph = load_ontology_graph()
    assert len(graph) > 0
    assert ontology_path().is_file()


def test_ontology_metadata() -> None:
    graph = load_ontology_graph()
    assert (ONTOLOGY_IRI, RDF.type, OWL.Ontology) in graph
    assert (ONTOLOGY_IRI, OWL.versionIRI, ONTOLOGY_VERSION_IRI) in graph
    assert (ONTOLOGY_IRI, OWL.versionInfo, None) in graph
    version = next(graph.objects(ONTOLOGY_IRI, OWL.versionInfo))
    assert str(version) == ONTOLOGY_VERSION
    assert (ONTOLOGY_IRI, RDFS.label, None) in graph
    assert (ONTOLOGY_IRI, RDFS.comment, None) in graph


def test_expected_classes_and_properties() -> None:
    graph = load_ontology_graph()
    for name in DOMAIN_CLASS_NAMES:
        assert (SC[name], RDF.type, OWL.Class) in graph
        assert (SC[name], RDFS.label, None) in graph
    for name in DOMAIN_OBJECT_PROPERTY_NAMES:
        assert (SC[name], RDF.type, OWL.ObjectProperty) in graph
    for name in DOMAIN_DATATYPE_PROPERTY_NAMES:
        assert (SC[name], RDF.type, OWL.DatatypeProperty) in graph


def test_approved_hierarchy_and_disjointness() -> None:
    graph = load_ontology_graph()
    assert (SC.Supplier, RDFS.subClassOf, SC.Organization) in graph
    assert (SC.Customer, RDFS.subClassOf, SC.Organization) in graph
    assert (SC.Organization, OWL.disjointWith, SC.Facility) in graph or (
        SC.Facility,
        OWL.disjointWith,
        SC.Organization,
    ) in graph
    assert (SC.Supplier, OWL.disjointWith, SC.Customer) not in graph
    assert (SC.Customer, OWL.disjointWith, SC.Supplier) not in graph


def test_used_in_is_not_transitive() -> None:
    graph = load_ontology_graph()
    assert (SC.usedIn, RDF.type, OWL.TransitiveProperty) not in graph
    assert (SC.usedInTransitively, RDF.type, OWL.TransitiveProperty) in graph
    assert (SC.usedIn, RDFS.subPropertyOf, SC.usedInTransitively) in graph


def test_date_properties_use_xsd_date() -> None:
    graph = load_ontology_graph()
    assert (SC.dueDate, RDFS.range, XSD.date) in graph
    assert (SC.startDate, RDFS.range, XSD.date) in graph


def test_ontology_survives_serialization_and_reload() -> None:
    original = load_ontology_graph()
    reloaded = Graph()
    reloaded.parse(data=serialize_graph(original), format="turtle")
    assert (SC.Supplier, RDFS.subClassOf, SC.Organization) in reloaded
    assert (URIRef(str(ONTOLOGY_IRI)), RDF.type, OWL.Ontology) in reloaded
    assert (SC.structurallyExposesOrder, OWL.propertyChainAxiom, None) in reloaded
