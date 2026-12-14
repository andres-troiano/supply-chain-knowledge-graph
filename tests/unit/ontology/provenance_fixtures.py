"""Independently specified provenance fixtures for semantic export tests."""

from __future__ import annotations

import json

from supply_chain_kg.ontology.export.snapshot import (
    CanonicalEntity,
    CanonicalRelationship,
    CanonicalSnapshot,
)
from supply_chain_kg.ontology.provenance.snapshot import (
    ProvenanceNode,
    ProvenanceRelationship,
    ProvenanceSnapshot,
)

WORLD = "fixture-prov"


def tiny_accepted(*, with_lead_time: bool = True, fact_id: str | None = "FACT-FAC-A-ITM-A-PRODUCES") -> CanonicalSnapshot:
    attrs = {"lead_time_days": 15} if with_lead_time else {}
    return CanonicalSnapshot(
        world_id=WORLD,
        snapshot_id="fixture-prov-1",
        source_description="tiny provenance fixture",
        entities=[
            CanonicalEntity("Supplier", "SUP-A", {"id": "SUP-A", "name": "Supplier A"}),
            CanonicalEntity(
                "Facility",
                "FAC-A",
                {"id": "FAC-A", "name": "Plant A", "country": "DE", "city": "Berlin"},
            ),
            CanonicalEntity("Item", "ITM-A", {"id": "ITM-A", "name": "Sensor", "category": "component"}),
            CanonicalEntity("Incident", "INC-A", {"id": "INC-A", "status": "resolved", "type": "disruption"}),
        ],
        relationships=[
            CanonicalRelationship("OPERATES", "Supplier", "SUP-A", "Facility", "FAC-A", {}, None),
            CanonicalRelationship(
                "PRODUCES",
                "Facility",
                "FAC-A",
                "Item",
                "ITM-A",
                attrs,
                fact_id,
            ),
            CanonicalRelationship("AFFECTS", "Incident", "INC-A", "Facility", "FAC-A", {}, "FACT-INC-A-FAC-A"),
        ],
        provenance_present=True,
    )


def _span(text: str) -> str:
    return json.dumps([{"quote": text, "start": 0, "end": len(text)}], sort_keys=True)


def documentary_overlay() -> ProvenanceSnapshot:
    text = "Plant A produces Sensor with lead time 15 days."
    alt = "A directory claims Plant A produces Sensor with lead time 23 days."
    neg = "Plant A no longer produces Sensor."
    withheld = "Plant A may produce Sensor next year."
    unresolved = "An unnamed plant produces an unknown sensor."
    return ProvenanceSnapshot(
        world_id=WORLD,
        snapshot_id="fixture-prov-1",
        source_description="adversarial documentary overlay",
        documents=[
            ProvenanceNode("ProvDocument", "DOC-1", {"document_id": "DOC-1", "title": "Ops note", "text": text, "content_hash": "h1", "publication_date": "2024-01-01", "source_type": "supplier_announcement"}),
            ProvenanceNode("ProvDocument", "DOC-2", {"document_id": "DOC-2", "title": "Directory", "text": alt, "content_hash": "h2", "publication_date": "2024-02-01", "source_type": "supplier_announcement"}),
            ProvenanceNode("ProvDocument", "DOC-3", {"document_id": "DOC-3", "title": "Denial", "text": neg, "content_hash": "h3", "publication_date": "2024-03-01", "source_type": "risk_bulletin"}),
            ProvenanceNode("ProvDocument", "DOC-4", {"document_id": "DOC-4", "title": "Plan", "text": withheld, "content_hash": "h4", "publication_date": "2024-04-01", "source_type": "supplier_announcement"}),
            ProvenanceNode("ProvDocument", "DOC-5", {"document_id": "DOC-5", "title": "Unresolved", "text": unresolved, "content_hash": "h5", "publication_date": "2024-05-01", "source_type": "risk_bulletin"}),
        ],
        assertions=[
            ProvenanceNode("ProvAssertion", "DOC-1:A1", {
                "assertion_uid": "DOC-1:A1", "document_id": "DOC-1", "local_assertion_id": "A1",
                "predicate": "PRODUCES", "polarity": "positive", "modality": "asserted",
                "temporal_scope": "current_at_publication", "source_stance": "endorsed",
                "subject_ref_json": json.dumps({"entity_type": "Facility", "canonical_id": "FAC-A", "resolution_status": "accepted", "role": "subject"}, sort_keys=True),
                "object_ref_json": json.dumps({"entity_type": "Item", "canonical_id": "ITM-A", "resolution_status": "accepted", "role": "object"}, sort_keys=True),
                "relationship_attributes_json": json.dumps({"lead_time_days": 15, "lead_time_status": "stated"}, sort_keys=True),
                "evidence_spans_json": _span(text), "stance_evidence_json": "[]",
            }),
            ProvenanceNode("ProvAssertion", "DOC-2:A1", {
                "assertion_uid": "DOC-2:A1", "document_id": "DOC-2", "local_assertion_id": "A1",
                "predicate": "PRODUCES", "polarity": "positive", "modality": "asserted",
                "temporal_scope": "current_at_publication", "source_stance": "reported",
                "attributed_to": "trade directory",
                "subject_ref_json": json.dumps({"entity_type": "Facility", "canonical_id": "FAC-A", "resolution_status": "accepted", "role": "subject"}, sort_keys=True),
                "object_ref_json": json.dumps({"entity_type": "Item", "canonical_id": "ITM-A", "resolution_status": "accepted", "role": "object"}, sort_keys=True),
                "relationship_attributes_json": json.dumps({"lead_time_days": 23, "lead_time_status": "stated"}, sort_keys=True),
                "evidence_spans_json": _span(alt), "stance_evidence_json": "[]",
            }),
            ProvenanceNode("ProvAssertion", "DOC-3:A1", {
                "assertion_uid": "DOC-3:A1", "document_id": "DOC-3", "local_assertion_id": "A1",
                "predicate": "PRODUCES", "polarity": "negative", "modality": "asserted",
                "temporal_scope": "current_at_publication", "source_stance": "endorsed",
                "subject_ref_json": json.dumps({"entity_type": "Facility", "canonical_id": "FAC-A", "resolution_status": "accepted", "role": "subject"}, sort_keys=True),
                "object_ref_json": json.dumps({"entity_type": "Item", "canonical_id": "ITM-A", "resolution_status": "accepted", "role": "object"}, sort_keys=True),
                "relationship_attributes_json": "{}",
                "evidence_spans_json": _span(neg), "stance_evidence_json": "[]",
            }),
            ProvenanceNode("ProvAssertion", "DOC-4:A1", {
                "assertion_uid": "DOC-4:A1", "document_id": "DOC-4", "local_assertion_id": "A1",
                "predicate": "PRODUCES", "polarity": "positive", "modality": "possible",
                "temporal_scope": "future", "source_stance": "endorsed",
                "subject_ref_json": json.dumps({"entity_type": "Facility", "canonical_id": "FAC-A", "resolution_status": "accepted", "role": "subject"}, sort_keys=True),
                "object_ref_json": json.dumps({"entity_type": "Item", "canonical_id": "ITM-A", "resolution_status": "accepted", "role": "object"}, sort_keys=True),
                "relationship_attributes_json": json.dumps({"lead_time_status": "ambiguous"}, sort_keys=True),
                "evidence_spans_json": _span(withheld), "stance_evidence_json": "[]",
            }),
            ProvenanceNode("ProvAssertion", "DOC-5:A1", {
                "assertion_uid": "DOC-5:A1", "document_id": "DOC-5", "local_assertion_id": "A1",
                "predicate": "PRODUCES", "polarity": "positive", "modality": "asserted",
                "temporal_scope": "unspecified", "source_stance": "unclear",
                "subject_ref_json": json.dumps({"entity_type": "Facility", "canonical_id": None, "resolution_status": "unresolved", "role": "subject"}, sort_keys=True),
                "object_ref_json": json.dumps({"entity_type": "Item", "canonical_id": None, "resolution_status": "unresolved", "role": "object"}, sort_keys=True),
                "relationship_attributes_json": "{}",
                "evidence_spans_json": _span(unresolved), "stance_evidence_json": "[]",
            }),
        ],
        decisions=[
            ProvenanceNode("ProvDecision", "DEC-DOC-1:A1", {
                "decision_uid": "DEC-DOC-1:A1", "candidate_id": "DOC-1:A1", "assertion_uid": "DOC-1:A1",
                "document_id": "DOC-1", "predicate": "PRODUCES", "disposition": "eligible_novel_fact",
                "reason_codes_json": json.dumps(["novel_supported"], sort_keys=True),
                "eligible_for_materialization": True, "materialization_status": "accepted",
                "policy_version": "m4.1-promotion-1.0.0", "subject_canonical_id": "FAC-A",
                "object_canonical_id": "ITM-A", "subject_resolution_status": "accepted",
                "object_resolution_status": "accepted", "incident_attributes_json": "{}",
                "relationship_attributes_json": json.dumps({"lead_time_days": 15}, sort_keys=True),
                "evidence_refs_json": _span(text), "support_role": "supports",
                "fact_id": "FACT-FAC-A-ITM-A-PRODUCES",
            }),
            ProvenanceNode("ProvDecision", "DEC-DOC-2:A1", {
                "decision_uid": "DEC-DOC-2:A1", "candidate_id": "DOC-2:A1", "assertion_uid": "DOC-2:A1",
                "document_id": "DOC-2", "predicate": "PRODUCES", "disposition": "attribute_conflict",
                "reason_codes_json": json.dumps(["lead_time_conflict"], sort_keys=True),
                "eligible_for_materialization": False, "materialization_status": "withheld",
                "policy_version": "m4.1-promotion-1.0.0", "subject_canonical_id": "FAC-A",
                "object_canonical_id": "ITM-A", "subject_resolution_status": "accepted",
                "object_resolution_status": "accepted", "incident_attributes_json": "{}",
                "relationship_attributes_json": json.dumps({"lead_time_days": 23}, sort_keys=True),
                "evidence_refs_json": _span(alt), "support_role": "relates_non_supporting",
                "fact_id": "FACT-FAC-A-ITM-A-PRODUCES",
            }),
            ProvenanceNode("ProvDecision", "DEC-DOC-3:A1", {
                "decision_uid": "DEC-DOC-3:A1", "candidate_id": "DOC-3:A1", "assertion_uid": "DOC-3:A1",
                "document_id": "DOC-3", "predicate": "PRODUCES", "disposition": "negative_assertion",
                "reason_codes_json": json.dumps(["negative_assertion"], sort_keys=True),
                "eligible_for_materialization": False, "materialization_status": "withheld",
                "policy_version": "m4.1-promotion-1.0.0", "subject_canonical_id": "FAC-A",
                "object_canonical_id": "ITM-A", "subject_resolution_status": "accepted",
                "object_resolution_status": "accepted", "incident_attributes_json": "{}",
                "relationship_attributes_json": "{}", "evidence_refs_json": _span(neg),
                "support_role": "negative", "fact_id": "FACT-FAC-A-ITM-A-PRODUCES",
            }),
            ProvenanceNode("ProvDecision", "DEC-DOC-4:A1", {
                "decision_uid": "DEC-DOC-4:A1", "candidate_id": "DOC-4:A1", "assertion_uid": "DOC-4:A1",
                "document_id": "DOC-4", "predicate": "PRODUCES", "disposition": "possible_only",
                "reason_codes_json": json.dumps(["possible_only"], sort_keys=True),
                "eligible_for_materialization": False, "materialization_status": "withheld",
                "policy_version": "m4.1-promotion-1.0.0", "subject_canonical_id": "FAC-A",
                "object_canonical_id": "ITM-A", "subject_resolution_status": "accepted",
                "object_resolution_status": "accepted", "incident_attributes_json": "{}",
                "relationship_attributes_json": "{}", "evidence_refs_json": _span(withheld),
                "support_role": "relates_non_supporting", "fact_id": "FACT-FAC-A-ITM-A-PRODUCES",
            }),
            ProvenanceNode("ProvDecision", "DEC-DOC-5:A1", {
                "decision_uid": "DEC-DOC-5:A1", "candidate_id": "DOC-5:A1", "assertion_uid": "DOC-5:A1",
                "document_id": "DOC-5", "predicate": "PRODUCES", "disposition": "unresolved_entity",
                "reason_codes_json": json.dumps(["unresolved_entity"], sort_keys=True),
                "eligible_for_materialization": False, "materialization_status": "withheld",
                "policy_version": "m4.1-promotion-1.0.0", "subject_resolution_status": "unresolved",
                "object_resolution_status": "unresolved", "incident_attributes_json": "{}",
                "relationship_attributes_json": "{}", "evidence_refs_json": _span(unresolved),
                "support_role": "unresolved",
            }),
            ProvenanceNode("ProvDecision", "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1", {
                "decision_uid": "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1",
                "candidate_id": "UPD-INC-A:U1", "assertion_uid": "DOC-6:U1", "document_id": "DOC-6",
                "predicate": "AFFECTS", "disposition": "authorized_attribute_update",
                "reason_codes_json": json.dumps(["authorized_incident_status_update", "controller confirmed"], sort_keys=True),
                "eligible_for_materialization": True, "materialization_status": "accepted",
                "policy_version": "m4.3-incident-status-1.0.0", "subject_canonical_id": "INC-A",
                "subject_resolution_status": "accepted",
                "incident_attributes_json": json.dumps({"status": "resolved"}, sort_keys=True),
                "relationship_attributes_json": "{}",
                "evidence_refs_json": json.dumps([{"quote": "Incident INC-A is resolved.", "start": 0, "end": 27}], sort_keys=True),
                "support_role": "supports", "update_attribute": "status", "previous_value": "open",
                "new_value": "resolved",
                "authorization_json": json.dumps({"authorization_id": "AUTH-1", "authorized_by": "ops-controller", "reason": "controller confirmed"}, sort_keys=True),
            }),
        ],
        facts=[
            ProvenanceNode("CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES", {
                "fact_id": "FACT-FAC-A-ITM-A-PRODUCES", "predicate": "PRODUCES",
                "subject_id": "FAC-A", "object_id": "ITM-A", "subject_label": "Facility", "object_label": "Item",
            }),
            ProvenanceNode("CanonicalFact", "FACT-INC-A-FAC-A", {
                "fact_id": "FACT-INC-A-FAC-A", "predicate": "AFFECTS",
                "subject_id": "INC-A", "object_id": "FAC-A", "subject_label": "Incident", "object_label": "Facility",
            }),
            ProvenanceNode("CanonicalFact", "FACT-FAC-A-ITM-B-PRODUCES", {
                "fact_id": "FACT-FAC-A-ITM-B-PRODUCES", "predicate": "PRODUCES",
                "subject_id": "FAC-A", "object_id": "ITM-B", "subject_label": "Facility", "object_label": "Item",
            }),
        ],
        attribute_facts=[
            ProvenanceNode("AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-15", {
                "attr_fact_id": "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-15",
                "owner_kind": "fact", "owner_id": "FACT-FAC-A-ITM-A-PRODUCES",
                "attribute_name": "lead_time_days", "value": "15", "value_type": "int",
            }),
            ProvenanceNode("AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-23", {
                "attr_fact_id": "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-23",
                "owner_kind": "fact", "owner_id": "FACT-FAC-A-ITM-A-PRODUCES",
                "attribute_name": "lead_time_days", "value": "23", "value_type": "int",
            }),
            ProvenanceNode("AttributeFact", "ATTR-entity-INC-A-status-resolved", {
                "attr_fact_id": "ATTR-entity-INC-A-status-resolved",
                "owner_kind": "entity", "owner_id": "INC-A",
                "attribute_name": "status", "value": "resolved", "value_type": "string",
            }),
        ],
        source_records=[
            ProvenanceNode("ProvSourceRecord", "SRC-m2-procurement-sourcing-SITE-1:ITEM-A", {
                "record_uid": "SRC-m2-procurement-sourcing-SITE-1:ITEM-A",
                "source_system": "procurement", "record_type": "sourcing",
                "record_key": "SITE-1:ITEM-A", "dataset_id": "m2",
                "content_json": json.dumps({"site_id": "SITE-1", "item_code": "ITEM-A", "lead_time_days": 15}, sort_keys=True),
            }),
        ],
        relationships=[
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-1", "ProvAssertion", "DOC-1:A1"),
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-2", "ProvAssertion", "DOC-2:A1"),
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-3", "ProvAssertion", "DOC-3:A1"),
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-4", "ProvAssertion", "DOC-4:A1"),
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-5", "ProvAssertion", "DOC-5:A1"),
            ProvenanceRelationship("PROV_HAS_ASSERTION", "ProvDocument", "DOC-6", "ProvAssertion", "DOC-6:U1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-1:A1", "ProvDecision", "DEC-DOC-1:A1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-2:A1", "ProvDecision", "DEC-DOC-2:A1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-3:A1", "ProvDecision", "DEC-DOC-3:A1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-4:A1", "ProvDecision", "DEC-DOC-4:A1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-5:A1", "ProvDecision", "DEC-DOC-5:A1"),
            ProvenanceRelationship("PROV_HAS_DECISION", "ProvAssertion", "DOC-6:U1", "ProvDecision", "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1"),
            ProvenanceRelationship("PROV_SUPPORTS_FACT", "ProvDecision", "DEC-DOC-1:A1", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES"),
            ProvenanceRelationship("PROV_RELATES_TO_FACT", "ProvDecision", "DEC-DOC-2:A1", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES"),
            ProvenanceRelationship("PROV_NEGATES_FACT", "ProvDecision", "DEC-DOC-3:A1", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES"),
            ProvenanceRelationship("PROV_RELATES_TO_FACT", "ProvDecision", "DEC-DOC-4:A1", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES"),
            ProvenanceRelationship("PROV_SUPPORTS_ATTRIBUTE", "ProvDecision", "DEC-DOC-1:A1", "AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-15"),
            ProvenanceRelationship("PROV_SUPPORTS_ATTRIBUTE", "ProvDecision", "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1", "AttributeFact", "ATTR-entity-INC-A-status-resolved"),
            ProvenanceRelationship("PROV_SUPPORTS_FACT", "ProvSourceRecord", "SRC-m2-procurement-sourcing-SITE-1:ITEM-A", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES"),
            ProvenanceRelationship("PROV_SUPPORTS_ATTRIBUTE", "ProvSourceRecord", "SRC-m2-procurement-sourcing-SITE-1:ITEM-A", "AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-15"),
            ProvenanceRelationship("PROV_HAS_ATTRIBUTE", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES", "AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-15"),
            ProvenanceRelationship("PROV_HAS_ATTRIBUTE", "CanonicalFact", "FACT-FAC-A-ITM-A-PRODUCES", "AttributeFact", "ATTR-fact-FACT-FAC-A-ITM-A-PRODUCES-lead_time_days-23"),
        ],
    )


def overlay_with_update_document() -> ProvenanceSnapshot:
    overlay = documentary_overlay()
    overlay.documents.append(
        ProvenanceNode("ProvDocument", "DOC-6", {
            "document_id": "DOC-6", "title": "Status update", "text": "Incident INC-A is resolved.",
            "content_hash": "h6", "publication_date": "2024-06-01", "source_type": "incident_report",
        })
    )
    overlay.assertions.append(
        ProvenanceNode("ProvAssertion", "DOC-6:U1", {
            "assertion_uid": "DOC-6:U1", "document_id": "DOC-6", "local_assertion_id": "U1",
            "predicate": "AFFECTS", "polarity": "positive", "modality": "asserted",
            "temporal_scope": "current_at_publication", "source_stance": "endorsed",
            "subject_ref_json": json.dumps({"entity_type": "Incident", "canonical_id": "INC-A", "role": "subject"}, sort_keys=True),
            "object_ref_json": "{}", "relationship_attributes_json": "{}",
            "evidence_spans_json": json.dumps([{"quote": "Incident INC-A is resolved.", "start": 0, "end": 27}], sort_keys=True),
            "stance_evidence_json": "[]",
        })
    )
    return overlay


def empty_overlay() -> ProvenanceSnapshot:
    return ProvenanceSnapshot(
        world_id="m1",
        snapshot_id="m1-empty-prov",
        source_description="M1 unavailable provenance control",
    )
