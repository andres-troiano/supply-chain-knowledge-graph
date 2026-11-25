"""In-memory provenance payloads for atomic Neo4j persistence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


SupportRole = Literal["supports", "relates_non_supporting", "negative", "unresolved"]


@dataclass
class ProvDocumentRecord:
    document_id: str
    content_hash: str | None = None
    title: str | None = None
    publication_date: str | None = None
    text: str | None = None
    source_type: str | None = None


@dataclass
class ProvAssertionRecord:
    assertion_uid: str
    document_id: str
    local_assertion_id: str
    predicate: str
    polarity: str
    modality: str
    temporal_scope: str
    source_stance: str
    attributed_to: str | None = None
    subject_ref_json: str = "{}"
    object_ref_json: str = "{}"
    relationship_attributes_json: str = "{}"
    evidence_spans_json: str = "[]"
    stance_evidence_json: str = "[]"
    notes: str | None = None


@dataclass
class ProvDecisionRecord:
    decision_uid: str
    candidate_id: str
    assertion_uid: str
    document_id: str
    predicate: str
    disposition: str
    reason_codes_json: str = "[]"
    eligible_for_materialization: bool = False
    materialization_status: str = "pending"
    policy_version: str | None = None
    subject_canonical_id: str | None = None
    object_canonical_id: str | None = None
    subject_resolution_status: str | None = None
    object_resolution_status: str | None = None
    incident_attributes_json: str = "{}"
    relationship_attributes_json: str = "{}"
    evidence_refs_json: str = "[]"
    support_role: SupportRole = "unresolved"
    fact_id: str | None = None
    extraction_configuration_id: str | None = None
    # M4.3 authorized attribute update metadata (optional; absent for ordinary construction).
    update_attribute: str | None = None
    previous_value: str | None = None
    new_value: str | None = None
    authorization_json: str | None = None


@dataclass
class ProvFactRecord:
    fact_id: str
    predicate: str
    subject_id: str
    object_id: str
    subject_label: str
    object_label: str


@dataclass
class ProvAttributeFactRecord:
    attr_fact_id: str
    owner_kind: Literal["entity", "fact"]
    owner_id: str
    attribute_name: str
    value: str
    value_type: str = "string"


@dataclass
class ProvSourceRecord:
    record_uid: str
    source_system: str
    record_type: str
    record_key: str
    dataset_id: str = "default"
    content_json: str = "{}"
    mapping_canonical_id: str | None = None
    mapping_entity_type: str | None = None
    mapping_method: str | None = None
    mapping_reason: str | None = None


@dataclass
class ProvSupportLink:
    """Link from a documentary decision or structured record to a fact/attribute."""

    source_kind: Literal["decision", "source_record"]
    source_id: str
    target_kind: Literal["fact", "attribute"]
    target_id: str
    role: SupportRole = "supports"
    contributed_attributes_json: str = "[]"


@dataclass
class ProvenanceBundle:
    """Complete provenance package for one atomic ingest with a Dataset."""

    documents: list[ProvDocumentRecord] = field(default_factory=list)
    assertions: list[ProvAssertionRecord] = field(default_factory=list)
    decisions: list[ProvDecisionRecord] = field(default_factory=list)
    facts: list[ProvFactRecord] = field(default_factory=list)
    attribute_facts: list[ProvAttributeFactRecord] = field(default_factory=list)
    source_records: list[ProvSourceRecord] = field(default_factory=list)
    support_links: list[ProvSupportLink] = field(default_factory=list)
    # fact_id -> (rel_type, start_id, end_id) for SET r.fact_id
    relationship_fact_bindings: list[tuple[str, str, str, str]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
