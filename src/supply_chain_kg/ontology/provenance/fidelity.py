"""Fidelity comparison of a provenance overlay snapshot against RDF."""

from __future__ import annotations

from typing import Any

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from supply_chain_kg.ontology.iri import provenance_iri
from supply_chain_kg.ontology.namespaces import AP
from supply_chain_kg.ontology.provenance.mapping import ProvenanceMappingResult
from supply_chain_kg.ontology.provenance.snapshot import ProvenanceSnapshot
from supply_chain_kg.ontology.sparql.metrics import compare_sets

LABEL_TO_KIND = {
    "ProvDocument": ("document", AP.Document, AP.documentId),
    "ProvAssertion": ("assertion", AP.DocumentaryAssertion, AP.assertionUid),
    "ProvDecision": ("decision", AP.ConstructionDecision, AP.decisionUid),
    "CanonicalFact": ("proposition", AP.CanonicalProposition, AP.canonicalFactId),
    "AttributeFact": ("attribute-proposition", AP.AttributeProposition, AP.attrFactId),
    "ProvSourceRecord": ("source-record", AP.SourceRecord, AP.recordUid),
}

ASSERTION_QUALIFIERS = (
    ("polarity", AP.polarity),
    ("modality", AP.modality),
    ("temporal_scope", AP.temporalScope),
    ("source_stance", AP.sourceStance),
    ("attributed_to", AP.attributedTo),
    ("predicate", AP.assertedPredicate),
    ("document_id", AP.documentId),
    ("local_assertion_id", AP.localAssertionId),
    ("subject_ref_json", AP.subjectRefJson),
    ("object_ref_json", AP.objectRefJson),
    ("relationship_attributes_json", AP.relationshipAttributesJson),
    ("evidence_spans_json", AP.evidenceSpansJson),
    ("stance_evidence_json", AP.stanceEvidenceJson),
    ("notes", AP.notes),
)

DECISION_FIELDS = (
    ("disposition", AP.disposition),
    ("reason_codes_json", AP.reasonCodesJson),
    ("policy_version", AP.policyVersion),
    ("materialization_status", AP.materializationStatus),
    ("support_role", AP.supportRole),
    ("fact_id", AP.canonicalFactId),
    ("extraction_configuration_id", AP.extractionConfigurationId),
    ("update_attribute", AP.updateAttribute),
    ("previous_value", AP.previousValue),
    ("new_value", AP.requestedValue),
    ("authorization_json", AP.authorizationJson),
    ("subject_canonical_id", AP.subjectCanonicalId),
    ("object_canonical_id", AP.objectCanonicalId),
    ("subject_resolution_status", AP.subjectResolutionStatus),
    ("object_resolution_status", AP.objectResolutionStatus),
)


def _literal(graph: Graph, iri: URIRef, predicate) -> str | None:
    values = list(graph.objects(iri, predicate))
    if not values:
        return None
    return str(values[0])


def evaluate_provenance_fidelity(
    overlay: ProvenanceSnapshot,
    mapped: ProvenanceMappingResult,
) -> dict[str, Any]:
    assertion = mapped.assertion_graph
    provenance = mapped.provenance_graph
    resource_results = {}
    missing_total = 0
    unexpected_total = 0
    for label, (kind, rdf_class, id_pred) in LABEL_TO_KIND.items():
        expected = overlay.identities(label)
        graph = assertion if label in {"ProvDocument", "ProvAssertion"} else provenance
        observed = {
            str(graph.value(iri, id_pred))
            for iri in graph.subjects(RDF.type, rdf_class)
            if graph.value(iri, id_pred) is not None
        }
        comparison = compare_sets(expected, observed)
        resource_results[label] = comparison
        missing_total += comparison["false_negatives"]
        unexpected_total += comparison["false_positives"]

    attribute_discrepancies: list[dict[str, Any]] = []
    for node in overlay.assertions:
        iri = provenance_iri(overlay.world_id, "assertion", node.identity)
        for field, predicate in ASSERTION_QUALIFIERS:
            expected = node.properties.get(field)
            observed = _literal(assertion, iri, predicate)
            if expected is None:
                if observed is not None:
                    attribute_discrepancies.append(
                        {
                            "resource": node.identity,
                            "field": field,
                            "expected": None,
                            "observed": observed,
                        }
                    )
                continue
            if observed != str(expected):
                attribute_discrepancies.append(
                    {
                        "resource": node.identity,
                        "field": field,
                        "expected": expected,
                        "observed": observed,
                    }
                )

    for node in overlay.decisions:
        iri = provenance_iri(overlay.world_id, "decision", node.identity)
        for field, predicate in DECISION_FIELDS:
            expected = node.properties.get(field)
            observed = _literal(provenance, iri, predicate)
            if expected is None:
                continue
            if observed != str(expected):
                attribute_discrepancies.append(
                    {
                        "resource": node.identity,
                        "field": field,
                        "expected": expected,
                        "observed": observed,
                    }
                )

    expected_rels = {
        (rel.rel_type, rel.start_id, rel.end_id) for rel in overlay.relationships
    }
    observed_rels: set[tuple[str, str, str]] = set()
    rel_map = {
        AP.supportsFact: "PROV_SUPPORTS_FACT",
        AP.relatesToFact: "PROV_RELATES_TO_FACT",
        AP.negatesFact: "PROV_NEGATES_FACT",
        AP.supportsAttribute: "PROV_SUPPORTS_ATTRIBUTE",
        AP.hasAttributeProposition: "PROV_HAS_ATTRIBUTE",
    }
    id_by_iri: dict[URIRef, str] = {}
    for node in overlay.documents:
        id_by_iri[provenance_iri(overlay.world_id, "document", node.identity)] = node.identity
    for node in overlay.assertions:
        id_by_iri[provenance_iri(overlay.world_id, "assertion", node.identity)] = node.identity
    for node in overlay.decisions:
        id_by_iri[provenance_iri(overlay.world_id, "decision", node.identity)] = node.identity
    for node in overlay.facts:
        id_by_iri[provenance_iri(overlay.world_id, "proposition", node.identity)] = node.identity
    for node in overlay.attribute_facts:
        id_by_iri[provenance_iri(overlay.world_id, "attribute-proposition", node.identity)] = node.identity
    for node in overlay.source_records:
        id_by_iri[provenance_iri(overlay.world_id, "source-record", node.identity)] = node.identity

    for document in overlay.documents:
        doc_iri = provenance_iri(overlay.world_id, "document", document.identity)
        for assertion_iri in assertion.subjects(AP.fromDocument, doc_iri):
            observed_rels.add(("PROV_HAS_ASSERTION", document.identity, id_by_iri.get(assertion_iri, str(assertion_iri))))
    for assertion_node in overlay.assertions:
        a_iri = provenance_iri(overlay.world_id, "assertion", assertion_node.identity)
        for decision_iri in assertion.objects(a_iri, AP.hasDecision):
            observed_rels.add(("PROV_HAS_DECISION", assertion_node.identity, id_by_iri.get(decision_iri, str(decision_iri))))
    for predicate, rel_type in rel_map.items():
        for start, end in provenance.subject_objects(predicate):
            observed_rels.add(
                (
                    rel_type,
                    id_by_iri.get(start, str(start)),
                    id_by_iri.get(end, str(end)),
                )
            )

    relationship_comparison = compare_sets(expected_rels, observed_rels)
    exact = (
        missing_total == 0
        and unexpected_total == 0
        and not attribute_discrepancies
        and relationship_comparison["exact_set_equality"]
    )
    return {
        "resource_fidelity": resource_results,
        "attribute_discrepancies": attribute_discrepancies,
        "relationship_fidelity": relationship_comparison,
        "exact_set_equality": exact,
        "unsupported": mapped.unsupported,
        "unavailable": mapped.unavailable,
        "linkage": mapped.linkage,
        "denominators": {
            "precision": "true_positives + false_positives",
            "recall": "true_positives + false_negatives",
        },
    }
