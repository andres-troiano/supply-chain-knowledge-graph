from __future__ import annotations

from rdflib.namespace import OWL, RDF

from dataclasses import replace

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.graphs import (
    PARTITION_GRAPH_IRIS,
    SemanticGraphPartition,
    load_assertion_provenance_ontology,
)
from supply_chain_kg.ontology.iri import provenance_iri
from supply_chain_kg.ontology.namespaces import AP, AP_ONTOLOGY_VERSION, SC
from supply_chain_kg.ontology.provenance.dataset import default_graph_empty, partition_graph
from supply_chain_kg.ontology.provenance.pipeline import export_provenance_dataset, reload_equivalent
from supply_chain_kg.ontology.provenance import queries as pq
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.validation import ValidationProfile, validate_graph
from tests.unit.ontology.provenance_fixtures import (
    WORLD,
    empty_overlay,
    overlay_with_update_document,
    tiny_accepted,
)


def _exported():
    accepted = tiny_accepted()
    overlay = overlay_with_update_document()
    return accepted, overlay, export_provenance_dataset(accepted, overlay)


def test_ontology_module_loads() -> None:
    graph = load_assertion_provenance_ontology()
    assert AP_ONTOLOGY_VERSION == "1.0.0"
    assert (AP.Document, RDF.type, OWL.Class) in graph
    assert (AP.DocumentaryAssertion, RDF.type, OWL.Class) in graph
    assert (AP.CanonicalProposition, RDF.type, OWL.Class) in graph
    assert (AP.ConstructionDecision, RDF.type, OWL.Class) in graph


def test_stable_world_scoped_identities() -> None:
    left = provenance_iri("alpha", "assertion", "DOC-1:A1")
    right = provenance_iri("alpha", "assertion", "DOC-1:A1")
    other = provenance_iri("beta", "assertion", "DOC-1:A1")
    assert left == right
    assert left != other
    assert provenance_iri("alpha", "document", "DOC-1") != provenance_iri("alpha", "assertion", "DOC-1")


def test_export_preserves_qualifiers_and_roles() -> None:
    accepted, overlay, result = _exported()
    assert result.success, result.fidelity
    assertion = provenance_iri(WORLD, "assertion", "DOC-2:A1")
    graph = result.assertion_graph
    assert str(graph.value(assertion, AP.polarity)) == "positive"
    assert str(graph.value(assertion, AP.modality)) == "asserted"
    assert str(graph.value(assertion, AP.sourceStance)) == "reported"
    assert str(graph.value(assertion, AP.attributedTo)) == "trade directory"
    unresolved = provenance_iri(WORLD, "assertion", "DOC-5:A1")
    assert graph.value(unresolved, AP.resolvedSubject) is None
    prop = provenance_iri(WORLD, "proposition", "FACT-FAC-A-ITM-A-PRODUCES")
    facility = None
    from supply_chain_kg.ontology.iri import individual_iri

    facility = individual_iri(WORLD, "facility", "FAC-A")
    item = individual_iri(WORLD, "item", "ITM-A")
    assert (facility, SC.produces, item) in result.accepted_graph
    assert (facility, SC.produces, item) not in result.assertion_graph
    assert (facility, SC.produces, item) not in result.provenance_graph
    assert (prop, AP.acceptedInSnapshot, None) in result.provenance_graph
    unaccepted = provenance_iri(WORLD, "proposition", "FACT-FAC-A-ITM-B-PRODUCES")
    assert (unaccepted, AP.acceptedInSnapshot, None) not in result.provenance_graph


def test_alternate_attribute_does_not_replace_accepted_value() -> None:
    accepted, overlay, result = _exported()
    payload = pq.p2_p5_attribute_evidence(
        result.dataset,
        accepted,
        owner_kind="fact",
        owner_id="FACT-FAC-A-ITM-A-PRODUCES",
        attribute_name="lead_time_days",
    )
    assert payload["canonical_value"] == 15
    assert {item["value"] for item in payload["canonical_support"]} == {"15"}
    assert {item["value"] for item in payload["alternate_claims"]} == {"23"}


def test_p1_does_not_treat_negative_as_support() -> None:
    _, _, result = _exported()
    payload = pq.p1_supporting_sources(result.dataset, WORLD, "FACT-FAC-A-ITM-A-PRODUCES")
    supporting_ids = {item["assertion_uid"] for item in payload["supporting_assertions"]}
    assert "DOC-1:A1" in supporting_ids
    assert "DOC-3:A1" not in supporting_ids
    assert payload["structured_records"]
    negative_ids = {item["assertion_uid"] for item in payload["negative_claims"]}
    assert "DOC-3:A1" in negative_ids


def test_authorized_update_and_missing_provenance() -> None:
    accepted, overlay, result = _exported()
    update = pq.p8_authorized_update(
        result.dataset, WORLD, "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1"
    )
    assert update["found"] is True
    assert update["previous_value"] == "open"
    assert update["requested_value"] == "resolved"
    assert update["accepted_current_value"] == "resolved"
    source = tiny_accepted(fact_id=None)
    unprovenanced = replace(
        source,
        world_id="m1",
        relationships=[replace(rel, fact_id=None) for rel in source.relationships],
    )
    empty = export_provenance_dataset(unprovenanced, empty_overlay())
    missing = pq.p1_supporting_sources(empty.dataset, "m1", "FACT-MISSING")
    assert missing["found"] is False
    assert missing["supporting_assertions"] == []


def test_partitioning_reload_and_isolation() -> None:
    accepted, overlay, result = _exported()
    assert default_graph_empty(result.dataset)
    assert reload_equivalent(result.dataset)
    accepted_only = map_snapshot(accepted).graph
    assert content_digest(accepted_only) == content_digest(result.accepted_graph)
    before = build_semantic_graphs(accepted_only)
    after = build_semantic_graphs(result.accepted_graph)
    assert before.inferred_domain == after.inferred_domain
    assert pq.implicit_union_would_assert_claim(result.dataset) is False
    union = result.assertion_graph + result.provenance_graph + result.accepted_graph
    # Closed canonical shapes must not be applied to this union as if it were G-explicit.
    canonical_before = validate_graph(accepted_only, profile=ValidationProfile.CANONICAL_EXPORT)
    canonical_after = validate_graph(result.accepted_graph, profile=ValidationProfile.CANONICAL_EXPORT)
    overlay_validation = validate_graph(
        partition_graph(result.dataset, SemanticGraphPartition.ASSERTION)
        + partition_graph(result.dataset, SemanticGraphPartition.PROVENANCE),
        profile=ValidationProfile.PROVENANCE,
    )
    assert canonical_before.conforms == canonical_after.conforms
    assert canonical_before.constraint_ids() == canonical_after.constraint_ids()
    assert overlay_validation.conforms is True
    assert union  # union exists only as a diagnostic construction
    reasoned = reason_accepted_graph(result.accepted_graph)
    assert reasoned.incompatible is False


def test_negative_claim_is_not_owl_negative_property_assertion() -> None:
    _, _, result = _exported()
    npa = list(result.provenance_graph.subjects(RDF.type, OWL.NegativePropertyAssertion))
    assert npa == []
    from supply_chain_kg.ontology.iri import individual_iri

    facility = individual_iri(WORLD, "facility", "FAC-A")
    item = individual_iri(WORLD, "item", "ITM-A")
    assert (facility, SC.produces, item) in result.accepted_graph
