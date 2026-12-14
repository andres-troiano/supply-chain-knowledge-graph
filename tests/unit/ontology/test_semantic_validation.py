from __future__ import annotations

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, XSD, SH

from supply_chain_kg.models import ItemCategory, IncidentStatus, IncidentType, OrderStatus
from supply_chain_kg.ontology.iri import individual_iri, relationship_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.validation import (
    EVALUATED_INTEGRITY_SHAPES_DIGEST,
    ValidationProfile,
    evaluated_integrity_shapes_digest,
    load_shapes,
    profile_digest,
    profile_version,
    validate_graph,
    validate_shapes_syntax,
)
from supply_chain_kg.evaluation.m7_4 import build_case_graph, tiny_graph


def test_shapes_load_and_meta_validation() -> None:
    for profile in ValidationProfile:
        shapes = load_shapes(profile)
        assert len(shapes) > 0
        outcome = validate_shapes_syntax(shapes)
        assert outcome.status == "conforming"
        names = {str(value) for value in shapes.objects(None, SH.name)}
        if profile is ValidationProfile.PROVENANCE:
            assert "PROV-ASSERTION-ID" in names
            assert "PROV-DOCUMENT-ID" in names
            assert "PROV-POLARITY" in names
            assert profile_version(profile) == "1.0.1"
        else:
            assert "ENT-ORDER-STATUS" in names
            assert "BOM-ACYCLIC" in names
            assert profile_version(profile) == "1.0.0"


def test_profile_versions_and_frozen_integrity_digest() -> None:
    assert profile_version(ValidationProfile.CANONICAL_EXPORT) == "1.0.0"
    assert profile_version(ValidationProfile.SEMANTIC) == "1.0.0"
    assert profile_version(ValidationProfile.PROVENANCE) == "1.0.1"
    assert evaluated_integrity_shapes_digest() == EVALUATED_INTEGRITY_SHAPES_DIGEST
    assert profile_digest(ValidationProfile.CANONICAL_EXPORT)
    assert profile_digest(ValidationProfile.SEMANTIC)
    assert profile_digest(ValidationProfile.PROVENANCE)
    assert profile_digest(ValidationProfile.CANONICAL_EXPORT) != profile_digest(
        ValidationProfile.SEMANTIC
    )


def test_valid_and_partial_graphs_conform() -> None:
    for case_id in (
        "POS-COMPLETE",
        "POS-LEAD-UNKNOWN",
        "POS-LEAD-ZERO",
        "POS-NO-PRODUCER",
        "POS-BRANCHING-BOM",
    ):
        outcome = validate_graph(build_case_graph(case_id))
        assert outcome.status == "conforming", (case_id, outcome.constraint_ids(), outcome.diagnostics)


def test_semantic_profile_rejects_negative_quantity() -> None:
    outcome = validate_graph(
        build_case_graph("NEG-QUANTITY-NEGATIVE"),
        profile=ValidationProfile.SEMANTIC,
    )
    assert outcome.conforms is False
    assert "NUM-SEMANTIC-QUANTITY" in outcome.constraint_ids()


def test_invalid_numeric_vocabulary_and_cycles() -> None:
    expected = {
        "NEG-QUANTITY-NEGATIVE": "NUM-BOM-QUANTITY",
        "NEG-LEAD-NEGATIVE": "NUM-LEAD-TIME",
        "NEG-CATEGORY-VOCAB": "VOCAB-ITEM-CATEGORY",
        "NEG-BOM-CYCLE": "BOM-ACYCLIC",
        "NEG-ORDER-STATUS-MISSING": "ENT-ORDER-STATUS",
        "NEG-LEAD-ON-FACILITY": "QUAL-ATTRIBUTE-PLACEMENT",
    }
    for case_id, constraint in expected.items():
        outcome = validate_graph(build_case_graph(case_id))
        assert outcome.status == "nonconforming"
        assert constraint in outcome.constraint_ids()


def test_untyped_endpoint_is_targeted() -> None:
    outcome = validate_graph(build_case_graph("NEG-MISSING-ENDPOINT-TYPE"))
    assert outcome.conforms is False
    assert "TYPE-PRODUCES-SUBJECT" in outcome.constraint_ids()
    assert "EXPORT-EXPLICIT-TYPE" in outcome.constraint_ids()
    semantic = validate_graph(build_case_graph("NEG-MISSING-ENDPOINT-TYPE"), profile=ValidationProfile.SEMANTIC)
    assert "EXPORT-EXPLICIT-TYPE" not in semantic.constraint_ids()
    assert "TYPE-PRODUCES-SUBJECT" in semantic.constraint_ids()


def test_scoped_identity_allows_cross_type_ids() -> None:
    graph = tiny_graph()
    collision = individual_iri("fixture-tiny", "facility", "SHARED")
    item = individual_iri("fixture-tiny", "item", "SHARED")
    graph.add((collision, RDF.type, SC.Facility))
    graph.add((collision, SC.canonicalId, Literal("SHARED", datatype=XSD.string)))
    graph.add((collision, SC.name, Literal("Shared facility", datatype=XSD.string)))
    graph.add((collision, SC.country, Literal("DE", datatype=XSD.string)))
    graph.add((collision, SC.city, Literal("Bonn", datatype=XSD.string)))
    supplier = individual_iri("fixture-tiny", "supplier", "SUP-A")
    graph.add((supplier, SC.operates, collision))
    rel = relationship_iri("fixture-tiny", "operates", "supplier", "SUP-A", "facility", "SHARED")
    graph.add((rel, RDF.type, SC.AcceptedRelation))
    graph.add((rel, RDF.type, SC.OperatesRelation))
    graph.add((rel, SC.operatesSupplier, supplier))
    graph.add((rel, SC.operatedFacility, collision))
    graph.add((item, RDF.type, SC.Item))
    graph.add((item, SC.canonicalId, Literal("SHARED", datatype=XSD.string)))
    graph.add((item, SC.name, Literal("Shared item", datatype=XSD.string)))
    graph.add((item, SC.category, Literal("component", datatype=XSD.string)))
    outcome = validate_graph(graph)
    assert "ID-SCOPED-UNIQUENESS" not in outcome.constraint_ids()


def test_reasoning_and_validation_are_distinct() -> None:
    graph = tiny_graph()
    graph.remove((individual_iri("fixture-tiny", "facility", "FAC-A"), RDF.type, SC.Facility))
    before = validate_graph(graph, profile=ValidationProfile.SEMANTIC)
    reasoning = reason_accepted_graph(graph)
    assert before.conforms is False
    assert reasoning.incompatible is False
    bundle = build_semantic_graphs(graph)
    after = validate_graph(bundle.query_materialized, profile=ValidationProfile.SEMANTIC)
    assert after.conforms is True
    canonical = validate_graph(graph, profile=ValidationProfile.CANONICAL_EXPORT)
    assert canonical.conforms is False


def test_incompatibility_is_not_published() -> None:
    graph = tiny_graph()
    facility = individual_iri("fixture-tiny", "facility", "FAC-A")
    graph.add((facility, RDF.type, SC.Organization))
    bundle = build_semantic_graphs(graph)
    assert bundle.incompatible
    assert bundle.publishable is False
    semantic = validate_graph(graph, profile=ValidationProfile.SEMANTIC)
    assert semantic.conforms is False
    assert "LOGIC-ORG-FACILITY-DISJOINT" in semantic.constraint_ids()


def test_graphs_remain_unchanged_and_diagnostics_are_deterministic() -> None:
    graph = build_case_graph("NEG-BOM-SELF-LOOP")
    shapes = load_shapes(ValidationProfile.CANONICAL_EXPORT)
    before_graph = set(graph)
    before_shapes = set(shapes)
    first = validate_graph(graph, shapes=shapes)
    second = validate_graph(graph, shapes=shapes)
    assert set(graph) == before_graph
    assert set(shapes) == before_shapes
    assert first.as_dict()["diagnostics"] == second.as_dict()["diagnostics"]
    assert first.report_graph is not None


def test_invalid_shapes_are_not_reported_as_data_violations() -> None:
    bad = Graph()
    bad.add((URIRef("https://example.invalid/shape"), RDF.type, SH.NodeShape))
    bad.add((URIRef("https://example.invalid/shape"), SH.property, URIRef("https://example.invalid/p")))
    outcome = validate_shapes_syntax(bad)
    assert outcome.status == "invalid_shapes"
    assert outcome.conforms is False


def test_enumeration_values_match_python_models() -> None:
    shapes = load_shapes(ValidationProfile.CANONICAL_EXPORT)
    members = set()
    for head in shapes.objects(None, SH["in"]):
        node = head
        while node and node != RDF.nil:
            members.add(str(shapes.value(node, RDF.first)))
            node = shapes.value(node, RDF.rest)
    assert {item.value for item in ItemCategory} <= members
    assert {item.value for item in OrderStatus} <= members
    assert {item.value for item in IncidentType} <= members
    assert {item.value for item in IncidentStatus} <= members
    assert "widget" not in members
