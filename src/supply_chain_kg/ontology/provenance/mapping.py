"""Map a provenance overlay snapshot to assertion and provenance RDF."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, XSD

from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.snapshot import (
    ENTITY_TYPE_TOKENS,
    RELATION_ENDPOINTS,
    CanonicalSnapshot,
)
from supply_chain_kg.ontology.graphs import bind_common_prefixes
from supply_chain_kg.ontology.iri import (
    IriConstructionError,
    individual_iri,
    provenance_iri,
    relationship_iri,
)
from supply_chain_kg.ontology.namespaces import AP, PROV, SC
from supply_chain_kg.ontology.provenance.literals import (
    map_boolean,
    map_non_negative_int,
    map_optional_preserved_text,
    map_preserved_text,
)
from supply_chain_kg.ontology.provenance.snapshot import ProvenanceNode, ProvenanceSnapshot

PREDICATE_TOKEN = {
    "OPERATES": "operates",
    "PRODUCES": "produces",
    "USED_IN": "used_in",
    "REQUIRED_BY": "required_by",
    "PLACES": "places",
    "AFFECTS": "affects",
}
PREDICATE_RDF = {
    "OPERATES": SC.operates,
    "PRODUCES": SC.produces,
    "USED_IN": SC.usedIn,
    "REQUIRED_BY": SC.requiredBy,
    "PLACES": SC.places,
    "AFFECTS": SC.affects,
}
LABEL_TOKEN = {
    "Supplier": "supplier",
    "Facility": "facility",
    "Item": "item",
    "Customer": "customer",
    "Order": "order",
    "Incident": "incident",
}
OFFSET_CONVENTION = "python-unicode-codepoint-zero-based-end-exclusive"
AUTHORIZED_DISPOSITION = "authorized_attribute_update"

STRING_FIELDS = {
    "ProvDocument": {
        "document_id": AP.documentId,
        "content_hash": AP.contentHash,
        "title": AP.documentTitle,
        "publication_date": AP.publicationDate,
        "text": AP.documentText,
        "source_type": AP.sourceType,
    },
    "ProvAssertion": {
        "assertion_uid": AP.assertionUid,
        "document_id": AP.documentId,
        "local_assertion_id": AP.localAssertionId,
        "predicate": AP.assertedPredicate,
        "polarity": AP.polarity,
        "modality": AP.modality,
        "temporal_scope": AP.temporalScope,
        "source_stance": AP.sourceStance,
        "attributed_to": AP.attributedTo,
        "subject_ref_json": AP.subjectRefJson,
        "object_ref_json": AP.objectRefJson,
        "relationship_attributes_json": AP.relationshipAttributesJson,
        "evidence_spans_json": AP.evidenceSpansJson,
        "stance_evidence_json": AP.stanceEvidenceJson,
        "notes": AP.notes,
    },
    "ProvDecision": {
        "decision_uid": AP.decisionUid,
        "candidate_id": AP.candidateId,
        "assertion_uid": AP.assertionUid,
        "document_id": AP.documentId,
        "predicate": AP.assertedPredicate,
        "disposition": AP.disposition,
        "reason_codes_json": AP.reasonCodesJson,
        "materialization_status": AP.materializationStatus,
        "policy_version": AP.policyVersion,
        "subject_canonical_id": AP.subjectCanonicalId,
        "object_canonical_id": AP.objectCanonicalId,
        "subject_resolution_status": AP.subjectResolutionStatus,
        "object_resolution_status": AP.objectResolutionStatus,
        "incident_attributes_json": AP.incidentAttributesJson,
        "relationship_attributes_json": AP.relationshipAttributesJson,
        "evidence_refs_json": AP.evidenceRefsJson,
        "support_role": AP.supportRole,
        "fact_id": AP.canonicalFactId,
        "extraction_configuration_id": AP.extractionConfigurationId,
        "update_attribute": AP.updateAttribute,
        "previous_value": AP.previousValue,
        "new_value": AP.requestedValue,
        "authorization_json": AP.authorizationJson,
    },
    "CanonicalFact": {
        "fact_id": AP.canonicalFactId,
        "predicate": AP.propositionPredicate,
        "subject_id": AP.subjectCanonicalId,
        "object_id": AP.objectCanonicalId,
        "subject_label": AP.subjectLabel,
        "object_label": AP.objectLabel,
    },
    "AttributeFact": {
        "attr_fact_id": AP.attrFactId,
        "owner_kind": AP.ownerKind,
        "owner_id": AP.ownerId,
        "attribute_name": AP.attributeName,
        "value": AP.attributeValue,
        "value_type": AP.attributeValueType,
    },
    "ProvSourceRecord": {
        "record_uid": AP.recordUid,
        "source_system": AP.sourceSystem,
        "record_type": AP.recordType,
        "record_key": AP.recordKey,
        "dataset_id": AP.datasetId,
        "content_json": AP.contentJson,
        "mapping_canonical_id": AP.mappingCanonicalId,
        "mapping_entity_type": AP.mappingEntityType,
        "mapping_method": AP.mappingMethod,
        "mapping_reason": AP.mappingReason,
    },
}


@dataclass
class ProvenanceMappingResult:
    assertion_graph: Graph
    provenance_graph: Graph
    resource_iris: dict[tuple[str, str], URIRef] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    unsupported: list[dict[str, Any]] = field(default_factory=list)
    unavailable: list[dict[str, Any]] = field(default_factory=list)
    linkage: dict[str, Any] = field(default_factory=dict)


def _parse_json(value: Any, *, field: str, issues: list[str]) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        issues.append(f"{field} is not a JSON string")
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        issues.append(f"{field} is not valid JSON")
        return None


def _add_strings(graph: Graph, iri: URIRef, node: ProvenanceNode, issues: list[str]) -> None:
    for key, predicate in STRING_FIELDS[node.label].items():
        if key not in node.properties or node.properties[key] is None:
            continue
        try:
            graph.add((iri, predicate, map_preserved_text(node.properties[key], field=f"{node.label}.{key}")))
        except ExportError as exc:
            issues.extend(exc.issues)


def _entity_iri(world_id: str, label: str, canonical_id: str) -> URIRef:
    token = LABEL_TOKEN.get(label) or ENTITY_TYPE_TOKENS.get(label)
    if token is None:
        raise IriConstructionError(f"unsupported entity label {label}")
    return individual_iri(world_id, token, canonical_id)


def _typed_attribute_value(graph: Graph, iri: URIRef, node: ProvenanceNode) -> None:
    value = node.properties.get("value")
    value_type = node.properties.get("value_type")
    if not isinstance(value, str):
        return
    if value_type == "int":
        try:
            graph.add((iri, AP.attributeValue, Literal(int(value), datatype=XSD.integer)))
            return
        except ValueError:
            pass
    graph.add((iri, AP.attributeValue, map_preserved_text(value, field="attribute value")))


def _evidence_iri(world_id: str, owner_id: str, role: str, index: int) -> URIRef:
    return provenance_iri(world_id, "evidence", f"{owner_id}:{role}:{index}")


def _map_spans(
    *,
    graph: Graph,
    world_id: str,
    owner: URIRef,
    owner_id: str,
    document: URIRef | None,
    raw: Any,
    role: str,
    issues: list[str],
) -> None:
    if raw is None:
        return
    if not isinstance(raw, list):
        issues.append(f"{owner_id} {role} evidence is not a list")
        return
    for index, span in enumerate(raw):
        if not isinstance(span, dict):
            issues.append(f"{owner_id} {role} evidence span {index} is not an object")
            continue
        quote = span.get("quote")
        start = span.get("start")
        end = span.get("end")
        if not isinstance(quote, str) or not isinstance(start, int) or not isinstance(end, int):
            issues.append(f"{owner_id} {role} evidence span {index} is malformed")
            continue
        evidence = _evidence_iri(world_id, owner_id, role, index)
        graph.add((evidence, RDF.type, AP.EvidenceSpan))
        graph.add((evidence, RDF.type, PROV.Entity))
        graph.add((evidence, AP.quote, map_preserved_text(quote, field="quote")))
        graph.add((evidence, AP.startOffset, map_non_negative_int(start, field="start")))
        graph.add((evidence, AP.endOffset, map_non_negative_int(end, field="end")))
        graph.add((evidence, AP.offsetConvention, Literal(OFFSET_CONVENTION, datatype=XSD.string)))
        graph.add((evidence, AP.evidenceRole, Literal(role, datatype=XSD.string)))
        graph.add((owner, AP.hasEvidence, evidence))
        if document is not None:
            graph.add((evidence, AP.evidenceDocument, document))
            graph.add((evidence, PROV.wasDerivedFrom, document))


def _map_endpoint_refs(
    assertion_graph: Graph,
    assertion: URIRef,
    node: ProvenanceNode,
    world_id: str,
    issues: list[str],
) -> None:
    for side, prop_json, resolved_prop in (
        ("subject", "subject_ref_json", AP.resolvedSubject),
        ("object", "object_ref_json", AP.resolvedObject),
    ):
        payload = _parse_json(node.properties.get(prop_json), field=prop_json, issues=issues)
        if not isinstance(payload, dict):
            continue
        canonical_id = payload.get("canonical_id")
        entity_type = payload.get("entity_type")
        resolution = payload.get("resolution_status")
        if canonical_id and entity_type and resolution not in {None, "unresolved", "ambiguous"}:
            try:
                assertion_graph.add(
                    (assertion, resolved_prop, _entity_iri(world_id, str(entity_type), str(canonical_id)))
                )
            except Exception as exc:  # noqa: BLE001
                issues.append(f"{node.identity} {side} canonical endpoint could not be minted: {exc}")
        elif canonical_id and resolution in {"unresolved", "ambiguous"}:
            issues.append(
                f"{node.identity} {side} records a canonical id with unresolved status; endpoint not invented"
            )


def map_provenance_snapshot(
    overlay: ProvenanceSnapshot,
    *,
    accepted: CanonicalSnapshot | None = None,
) -> ProvenanceMappingResult:
    issues: list[str] = list()
    unsupported = list(overlay.unsupported)
    unavailable = list(overlay.unavailable)
    assertion_graph = bind_common_prefixes(Graph())
    provenance_graph = bind_common_prefixes(Graph())
    world_id = overlay.world_id
    iris: dict[tuple[str, str], URIRef] = {}

    snapshot_iri = provenance_iri(world_id, "snapshot", overlay.snapshot_id)
    provenance_graph.add((snapshot_iri, RDF.type, AP.Snapshot))
    provenance_graph.add((snapshot_iri, AP.snapshotId, map_preserved_text(overlay.snapshot_id, field="snapshot_id")))
    provenance_graph.add((snapshot_iri, AP.worldId, map_preserved_text(world_id, field="world_id")))

    documents: dict[str, URIRef] = {}
    for node in overlay.documents:
        try:
            iri = provenance_iri(world_id, "document", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed document identity {node.identity}: {exc}")
            continue
        documents[node.identity] = iri
        iris[("document", node.identity)] = iri
        assertion_graph.add((iri, RDF.type, AP.Document))
        assertion_graph.add((iri, RDF.type, PROV.Entity))
        _add_strings(assertion_graph, iri, node, issues)
        if "text" not in node.properties or not node.properties.get("text"):
            unavailable.append(
                {
                    "kind": "document_text",
                    "document_id": node.identity,
                    "reason": "document text is not present on the persisted overlay",
                }
            )

    assertions: dict[str, URIRef] = {}
    for node in overlay.assertions:
        try:
            iri = provenance_iri(world_id, "assertion", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed assertion identity {node.identity}: {exc}")
            continue
        assertions[node.identity] = iri
        iris[("assertion", node.identity)] = iri
        assertion_graph.add((iri, RDF.type, AP.DocumentaryAssertion))
        assertion_graph.add((iri, RDF.type, PROV.Entity))
        _add_strings(assertion_graph, iri, node, issues)
        document_id = node.properties.get("document_id")
        document = documents.get(document_id) if isinstance(document_id, str) else None
        if document is None:
            issues.append(f"assertion {node.identity} has no represented document")
        else:
            assertion_graph.add((iri, AP.fromDocument, document))
            assertion_graph.add((iri, PROV.wasDerivedFrom, document))
        _map_endpoint_refs(assertion_graph, iri, node, world_id, issues)
        _map_spans(
            graph=assertion_graph,
            world_id=world_id,
            owner=iri,
            owner_id=node.identity,
            document=document,
            raw=_parse_json(node.properties.get("evidence_spans_json"), field="evidence_spans_json", issues=issues),
            role="assertion_evidence",
            issues=issues,
        )
        _map_spans(
            graph=assertion_graph,
            world_id=world_id,
            owner=iri,
            owner_id=node.identity,
            document=document,
            raw=_parse_json(node.properties.get("stance_evidence_json"), field="stance_evidence_json", issues=issues),
            role="stance_evidence",
            issues=issues,
        )

    facts: dict[str, URIRef] = {}
    fact_nodes = {node.identity: node for node in overlay.facts}
    for node in overlay.facts:
        try:
            iri = provenance_iri(world_id, "proposition", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed proposition identity {node.identity}: {exc}")
            continue
        facts[node.identity] = iri
        iris[("proposition", node.identity)] = iri
        provenance_graph.add((iri, RDF.type, AP.CanonicalProposition))
        provenance_graph.add((iri, RDF.type, PROV.Entity))
        _add_strings(provenance_graph, iri, node, issues)
        predicate = node.properties.get("predicate")
        if predicate in PREDICATE_RDF:
            provenance_graph.add((iri, AP.propositionPredicate, PREDICATE_RDF[predicate]))
        subject_id = node.properties.get("subject_id")
        object_id = node.properties.get("object_id")
        subject_label = node.properties.get("subject_label")
        object_label = node.properties.get("object_label")
        if isinstance(subject_id, str) and isinstance(subject_label, str):
            try:
                provenance_graph.add((iri, AP.propositionSubject, _entity_iri(world_id, subject_label, subject_id)))
            except Exception as exc:  # noqa: BLE001
                issues.append(f"proposition {node.identity} subject IRI failed: {exc}")
        if isinstance(object_id, str) and isinstance(object_label, str):
            try:
                provenance_graph.add((iri, AP.propositionObject, _entity_iri(world_id, object_label, object_id)))
            except Exception as exc:  # noqa: BLE001
                issues.append(f"proposition {node.identity} object IRI failed: {exc}")

    attribute_facts: dict[str, URIRef] = {}
    for node in overlay.attribute_facts:
        try:
            iri = provenance_iri(world_id, "attribute-proposition", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed attribute identity {node.identity}: {exc}")
            continue
        attribute_facts[node.identity] = iri
        iris[("attribute-proposition", node.identity)] = iri
        provenance_graph.add((iri, RDF.type, AP.AttributeProposition))
        provenance_graph.add((iri, RDF.type, PROV.Entity))
        for key, predicate in STRING_FIELDS["AttributeFact"].items():
            if key == "value":
                continue
            if key in node.properties and node.properties[key] is not None:
                provenance_graph.add(
                    (iri, predicate, map_preserved_text(str(node.properties[key]), field=key))
                )
        _typed_attribute_value(provenance_graph, iri, node)
        owner_kind = node.properties.get("owner_kind")
        owner_id = node.properties.get("owner_id")
        if owner_kind == "fact" and isinstance(owner_id, str) and owner_id in facts:
            provenance_graph.add((iri, AP.ownerProposition, facts[owner_id]))
        elif owner_kind == "entity" and isinstance(owner_id, str) and accepted is not None:
            owners = [
                entity
                for entity in accepted.entities
                if entity.canonical_id == owner_id
            ]
            if len(owners) == 1:
                provenance_graph.add(
                    (
                        iri,
                        AP.ownerEntity,
                        _entity_iri(world_id, owners[0].label, owner_id),
                    )
                )
            elif len(owners) > 1:
                issues.append(f"attribute {node.identity} owner id {owner_id} is ambiguous across types")
            else:
                unavailable.append(
                    {
                        "kind": "attribute_owner_entity",
                        "attr_fact_id": node.identity,
                        "owner_id": owner_id,
                    }
                )

    source_records: dict[str, URIRef] = {}
    for node in overlay.source_records:
        try:
            iri = provenance_iri(world_id, "source-record", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed source-record identity {node.identity}: {exc}")
            continue
        source_records[node.identity] = iri
        iris[("source-record", node.identity)] = iri
        provenance_graph.add((iri, RDF.type, AP.SourceRecord))
        provenance_graph.add((iri, RDF.type, PROV.Entity))
        _add_strings(provenance_graph, iri, node, issues)
        mapped_id = node.properties.get("mapping_canonical_id")
        mapped_type = node.properties.get("mapping_entity_type")
        if isinstance(mapped_id, str) and isinstance(mapped_type, str) and mapped_type:
            label = mapped_type[:1].upper() + mapped_type[1:]
            if mapped_type.lower() in LABEL_TOKEN.values() or label in LABEL_TOKEN:
                try:
                    type_label = label if label in LABEL_TOKEN else {
                        v: k for k, v in LABEL_TOKEN.items()
                    }[mapped_type.lower()]
                    provenance_graph.add(
                        (iri, AP.mappedCanonicalEntity, _entity_iri(world_id, type_label, mapped_id))
                    )
                except Exception as exc:  # noqa: BLE001
                    issues.append(f"source record {node.identity} mapping IRI failed: {exc}")

    decisions: dict[str, URIRef] = {}
    for node in overlay.decisions:
        try:
            iri = provenance_iri(world_id, "decision", node.identity)
        except IriConstructionError as exc:
            issues.append(f"malformed decision identity {node.identity}: {exc}")
            continue
        decisions[node.identity] = iri
        iris[("decision", node.identity)] = iri
        provenance_graph.add((iri, RDF.type, AP.ConstructionDecision))
        provenance_graph.add((iri, RDF.type, PROV.Entity))
        if node.properties.get("disposition") == AUTHORIZED_DISPOSITION:
            provenance_graph.add((iri, RDF.type, AP.AuthorizedUpdateRecord))
        _add_strings(provenance_graph, iri, node, issues)
        if "eligible_for_materialization" in node.properties:
            provenance_graph.add(
                (
                    iri,
                    AP.eligibleForMaterialization,
                    map_boolean(node.properties["eligible_for_materialization"], field="eligible_for_materialization"),
                )
            )
        reasons = _parse_json(node.properties.get("reason_codes_json"), field="reason_codes_json", issues=issues)
        if isinstance(reasons, list):
            for reason in reasons:
                if isinstance(reason, str) and reason:
                    provenance_graph.add((iri, AP.reasonCode, map_preserved_text(reason, field="reason")))
        assertion_uid = node.properties.get("assertion_uid")
        assertion = assertions.get(assertion_uid) if isinstance(assertion_uid, str) else None
        if assertion is None:
            issues.append(f"decision {node.identity} has no represented assertion")
        else:
            provenance_graph.add((iri, AP.evaluatesAssertion, assertion))
            assertion_graph.add((assertion, AP.hasDecision, iri))
            provenance_graph.add((iri, PROV.wasDerivedFrom, assertion))
        fact_id = node.properties.get("fact_id")
        if isinstance(fact_id, str) and fact_id in facts:
            provenance_graph.add((iri, AP.aboutProposition, facts[fact_id]))
        document_id = node.properties.get("document_id")
        document = documents.get(document_id) if isinstance(document_id, str) else None
        _map_spans(
            graph=provenance_graph,
            world_id=world_id,
            owner=iri,
            owner_id=node.identity,
            document=document,
            raw=_parse_json(node.properties.get("evidence_refs_json"), field="evidence_refs_json", issues=issues),
            role="decision_evidence",
            issues=issues,
        )
        if node.properties.get("disposition") == AUTHORIZED_DISPOSITION:
            incident_id = node.properties.get("subject_canonical_id")
            if isinstance(incident_id, str) and incident_id:
                try:
                    provenance_graph.add((iri, AP.updateTarget, individual_iri(world_id, "incident", incident_id)))
                except Exception as exc:  # noqa: BLE001
                    issues.append(f"authorized update {node.identity} target IRI failed: {exc}")
            auth = _parse_json(node.properties.get("authorization_json"), field="authorization_json", issues=issues)
            if isinstance(auth, dict):
                for key, pred in (
                    ("authorization_id", AP.authorizationId),
                    ("authorized_by", AP.authorizedBy),
                    ("reason", AP.authorizationReason),
                ):
                    value = auth.get(key)
                    if isinstance(value, str) and value:
                        provenance_graph.add((iri, pred, map_preserved_text(value, field=key)))

    role_property = {
        "PROV_SUPPORTS_FACT": AP.supportsFact,
        "PROV_RELATES_TO_FACT": AP.relatesToFact,
        "PROV_NEGATES_FACT": AP.negatesFact,
        "PROV_SUPPORTS_ATTRIBUTE": AP.supportsAttribute,
    }
    for rel in overlay.relationships:
        start = None
        end = None
        if rel.start_label == "ProvDocument":
            start = documents.get(rel.start_id)
        elif rel.start_label == "ProvAssertion":
            start = assertions.get(rel.start_id)
        elif rel.start_label == "ProvDecision":
            start = decisions.get(rel.start_id)
        elif rel.start_label == "ProvSourceRecord":
            start = source_records.get(rel.start_id)
        elif rel.start_label == "CanonicalFact":
            start = facts.get(rel.start_id)
        if rel.end_label == "ProvAssertion":
            end = assertions.get(rel.end_id)
        elif rel.end_label == "ProvDecision":
            end = decisions.get(rel.end_id)
        elif rel.end_label == "CanonicalFact":
            end = facts.get(rel.end_id)
        elif rel.end_label == "AttributeFact":
            end = attribute_facts.get(rel.end_id)
        if start is None or end is None:
            issues.append(
                f"unmapped relationship {rel.rel_type} {rel.start_id}->{rel.end_id}"
            )
            continue
        if rel.rel_type == "PROV_HAS_ASSERTION":
            assertion_graph.add((end, AP.fromDocument, start))
            continue
        if rel.rel_type == "PROV_HAS_DECISION":
            assertion_graph.add((start, AP.hasDecision, end))
            continue
        if rel.rel_type == "PROV_HAS_ATTRIBUTE":
            provenance_graph.add((start, AP.hasAttributeProposition, end))
            continue
        predicate = role_property.get(rel.rel_type)
        if predicate is None:
            unsupported.append({"kind": "unsupported_relationship", "rel_type": rel.rel_type})
            continue
        provenance_graph.add((start, predicate, end))
        contributed = rel.properties.get("contributed_attributes_json")
        if contributed:
            provenance_graph.add(
                (
                    start,
                    AP.contributedAttributesJson,
                    map_preserved_text(str(contributed), field="contributed_attributes_json"),
                )
            )

    accepted_links = []
    unaccepted = []
    missing_fact_id = []
    dangling_fact_id = []
    if accepted is not None:
        accepted_by_fact: dict[str, Any] = {}
        for rel in accepted.relationships:
            if not rel.fact_id:
                missing_fact_id.append(
                    {
                        "predicate": rel.predicate,
                        "subject_id": rel.subject_id,
                        "object_id": rel.object_id,
                    }
                )
                continue
            fact = fact_nodes.get(rel.fact_id)
            if fact is None:
                dangling_fact_id.append(rel.fact_id)
                continue
            expected = RELATION_ENDPOINTS[rel.predicate]
            if (
                fact.properties.get("predicate") != rel.predicate
                or fact.properties.get("subject_id") != rel.subject_id
                or fact.properties.get("object_id") != rel.object_id
                or (rel.subject_label, rel.object_label) != expected
            ):
                issues.append(
                    f"accepted relationship {rel.fact_id} disagrees with proposition endpoints or predicate"
                )
                continue
            rel_iri = relationship_iri(
                world_id,
                PREDICATE_TOKEN[rel.predicate],
                LABEL_TOKEN[rel.subject_label],
                rel.subject_id,
                LABEL_TOKEN[rel.object_label],
                rel.object_id,
            )
            prop = facts[rel.fact_id]
            provenance_graph.add((rel_iri, AP.reifiesProposition, prop))
            provenance_graph.add((prop, AP.acceptedInSnapshot, snapshot_iri))
            accepted_links.append(rel.fact_id)
            accepted_by_fact[rel.fact_id] = rel
        for fact_id in facts:
            if fact_id not in accepted_by_fact:
                unaccepted.append(fact_id)
            if dangling_fact_id:
                unavailable.append(
                    {
                        "kind": "accepted_fact_id_without_proposition",
                        "fact_ids": sorted(set(dangling_fact_id)),
                        "reason": "accepted relationship stores fact_id but the overlay has no CanonicalFact",
                    }
                )

    linkage = {
        "accepted_linked_propositions": sorted(set(accepted_links)),
        "unaccepted_propositions": sorted(unaccepted),
        "accepted_relationships_without_fact_id": missing_fact_id,
        "dangling_accepted_fact_ids": sorted(set(dangling_fact_id)),
    }

    if issues:
        raise ExportError(
            "provenance RDF mapping failed with unresolved fidelity errors",
            issues=issues,
        )
    return ProvenanceMappingResult(
        assertion_graph=assertion_graph,
        provenance_graph=provenance_graph,
        resource_iris=iris,
        issues=issues,
        unsupported=unsupported,
        unavailable=unavailable,
        linkage=linkage,
    )
