"""Typed provenance overlay snapshot independent of RDF mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


PROVENANCE_NODE_LABELS: tuple[str, ...] = (
    "ProvDocument",
    "ProvAssertion",
    "ProvDecision",
    "CanonicalFact",
    "AttributeFact",
    "ProvSourceRecord",
)

PROVENANCE_REL_TYPES: tuple[str, ...] = (
    "PROV_HAS_ASSERTION",
    "PROV_HAS_DECISION",
    "PROV_SUPPORTS_FACT",
    "PROV_RELATES_TO_FACT",
    "PROV_NEGATES_FACT",
    "PROV_SUPPORTS_ATTRIBUTE",
    "PROV_HAS_ATTRIBUTE",
)

DOCUMENT_PROPERTIES = frozenset(
    {"document_id", "content_hash", "title", "publication_date", "text", "source_type"}
)
ASSERTION_PROPERTIES = frozenset(
    {
        "assertion_uid",
        "document_id",
        "local_assertion_id",
        "predicate",
        "polarity",
        "modality",
        "temporal_scope",
        "source_stance",
        "attributed_to",
        "subject_ref_json",
        "object_ref_json",
        "relationship_attributes_json",
        "evidence_spans_json",
        "stance_evidence_json",
        "notes",
    }
)
DECISION_PROPERTIES = frozenset(
    {
        "decision_uid",
        "candidate_id",
        "assertion_uid",
        "document_id",
        "predicate",
        "disposition",
        "reason_codes_json",
        "eligible_for_materialization",
        "materialization_status",
        "policy_version",
        "subject_canonical_id",
        "object_canonical_id",
        "subject_resolution_status",
        "object_resolution_status",
        "incident_attributes_json",
        "relationship_attributes_json",
        "evidence_refs_json",
        "support_role",
        "fact_id",
        "extraction_configuration_id",
        "update_attribute",
        "previous_value",
        "new_value",
        "authorization_json",
    }
)
FACT_PROPERTIES = frozenset(
    {"fact_id", "predicate", "subject_id", "object_id", "subject_label", "object_label"}
)
ATTRIBUTE_PROPERTIES = frozenset(
    {"attr_fact_id", "owner_kind", "owner_id", "attribute_name", "value", "value_type"}
)
SOURCE_PROPERTIES = frozenset(
    {
        "record_uid",
        "source_system",
        "record_type",
        "record_key",
        "dataset_id",
        "content_json",
        "mapping_canonical_id",
        "mapping_entity_type",
        "mapping_method",
        "mapping_reason",
    }
)

LABEL_PROPERTIES = {
    "ProvDocument": DOCUMENT_PROPERTIES,
    "ProvAssertion": ASSERTION_PROPERTIES,
    "ProvDecision": DECISION_PROPERTIES,
    "CanonicalFact": FACT_PROPERTIES,
    "AttributeFact": ATTRIBUTE_PROPERTIES,
    "ProvSourceRecord": SOURCE_PROPERTIES,
}

IDENTITY_PROPERTY = {
    "ProvDocument": "document_id",
    "ProvAssertion": "assertion_uid",
    "ProvDecision": "decision_uid",
    "CanonicalFact": "fact_id",
    "AttributeFact": "attr_fact_id",
    "ProvSourceRecord": "record_uid",
}


@dataclass(frozen=True)
class ProvenanceNode:
    label: str
    identity: str
    properties: dict[str, Any]


@dataclass(frozen=True)
class ProvenanceRelationship:
    rel_type: str
    start_label: str
    start_id: str
    end_label: str
    end_id: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProvenanceSnapshot:
    world_id: str
    snapshot_id: str
    source_description: str
    documents: list[ProvenanceNode] = field(default_factory=list)
    assertions: list[ProvenanceNode] = field(default_factory=list)
    decisions: list[ProvenanceNode] = field(default_factory=list)
    facts: list[ProvenanceNode] = field(default_factory=list)
    attribute_facts: list[ProvenanceNode] = field(default_factory=list)
    source_records: list[ProvenanceNode] = field(default_factory=list)
    relationships: list[ProvenanceRelationship] = field(default_factory=list)
    extraction_assumptions: tuple[str, ...] = ()
    warnings: list[str] = field(default_factory=list)
    unsupported: list[dict[str, Any]] = field(default_factory=list)
    unavailable: list[dict[str, Any]] = field(default_factory=list)

    def nodes_by_label(self) -> dict[str, list[ProvenanceNode]]:
        return {
            "ProvDocument": self.documents,
            "ProvAssertion": self.assertions,
            "ProvDecision": self.decisions,
            "CanonicalFact": self.facts,
            "AttributeFact": self.attribute_facts,
            "ProvSourceRecord": self.source_records,
        }

    def identities(self, label: str) -> set[str]:
        return {node.identity for node in self.nodes_by_label()[label]}

    def provenance_present(self) -> bool:
        return any(self.nodes_by_label().values()) or bool(self.relationships)
