"""Typed models for knowledge construction candidates and decisions."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_extraction.models import (
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)

# Live construction / M4.1 policy identifier recorded on promotion decisions.
CONSTRUCTION_POLICY_VERSION = "m4.1-promotion-1.0.0"
# Historical M3.3 identifier retained for documentation and frozen artifact interpretation.
M3_CONSTRUCTION_POLICY_VERSION = "m3.3-promotion-1.0.0"
LOCAL_GROUPING_VERSION = "m3.3-local-grouping-1.0.0"
ITEM_LINKING_VERSION_1_0_0 = "m3.3-item-link-1.0.0"
ITEM_LINKING_VERSION_1_1_0 = "m3.3-item-link-1.1.0"
# Default / historical (construction config ≤1.1.0)
ITEM_LINKING_VERSION = ITEM_LINKING_VERSION_1_0_0
INCIDENT_IDENTITY_VERSION = "m3.3-incident-id-1.0.0"
BENCHMARK_AS_OF_DATE = date(2026, 6, 1)


class ResolutionStatus(StrEnum):
    ACCEPTED = "accepted"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"
    ORACLE = "oracle"
    NEW_INCIDENT = "new_incident"
    NOT_APPLICABLE = "not_applicable"


class EndpointResolution(BaseModel):
    role: Literal["subject", "object"]
    entity_type: str
    local_ref_kind: Literal["mention", "local_event", "local_entity"]
    local_ref_id: str
    resolution_status: ResolutionStatus
    canonical_id: str | None = None
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    score: float | None = None
    margin: float | None = None
    reason: str | None = None
    resolver_version: str | None = None


class ValidationOutcome(BaseModel):
    check_id: str
    passed: bool
    severity: Literal["info", "block", "warn"] = "block"
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class PromotionDecision(BaseModel):
    candidate_id: str
    primary_disposition: IntegrationDisposition
    reason_codes: list[str] = Field(default_factory=list)
    eligible_for_materialization: bool = False
    conflict_group_id: str | None = None
    policy_version: str = CONSTRUCTION_POLICY_VERSION
    validation_outcomes: list[ValidationOutcome] = Field(default_factory=list)
    notes: str | None = None


class CanonicalCandidateAssertion(BaseModel):
    """Canonically linked candidate assertion (may be incomplete or unresolved)."""

    candidate_id: str
    document_id: str
    document_content_hash: str | None = None
    extraction_configuration_id: str | None = None
    extraction_run_id: str | None = None
    assertion_id: str
    predicate: Predicate
    subject: EndpointResolution
    object: EndpointResolution
    polarity: Polarity
    modality: Modality
    temporal_scope: TemporalScope
    source_stance: SourceStance
    attributed_to: str | None = None
    relationship_attributes: dict[str, Any] = Field(default_factory=dict)
    incident_attributes: dict[str, Any] | None = None
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)
    mention_ids: list[str] = Field(default_factory=list)
    local_event_id: str | None = None
    publication_date: date | None = None
    validation_outcomes: list[ValidationOutcome] = Field(default_factory=list)
    conflict_group_ids: list[str] = Field(default_factory=list)
    promotion: PromotionDecision | None = None
    materialization_status: Literal[
        "pending",
        "accepted",
        "corroboration_only",
        "withheld",
        "not_applicable",
    ] = "pending"


class LocalEntityGroup(BaseModel):
    local_entity_id: str
    document_id: str
    entity_type: str
    mention_ids: list[str]
    surface_forms: list[str]
    attributes: dict[str, Any] = Field(default_factory=dict)
    attribute_provenance: dict[str, list[str]] = Field(default_factory=dict)
    conflict_notes: list[str] = Field(default_factory=list)
    grouping_version: str = LOCAL_GROUPING_VERSION


class EntityResolutionRecord(BaseModel):
    document_id: str
    local_entity_id: str
    entity_type: str
    mention_ids: list[str]
    attributes_supplied: dict[str, Any] = Field(default_factory=dict)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    selected_canonical_id: str | None = None
    resolution_status: ResolutionStatus
    min_score: float | None = None
    min_margin: float | None = None
    top_score: float | None = None
    score_margin: float | None = None
    decision_reason: str | None = None
    resolver_method: str | None = None
    resolver_configuration_id: str | None = None
    supplier_context_used: bool = False
    supplier_context_effect: str | None = None


class ConflictGroup(BaseModel):
    conflict_group_id: str
    fact_key: str
    candidate_ids: list[str]
    reason: str
    details: dict[str, Any] = Field(default_factory=dict)


class AcceptedCanonicalFact(BaseModel):
    fact_id: str
    predicate: Predicate
    subject_canonical_id: str
    object_canonical_id: str
    relationship_attributes: dict[str, Any] = Field(default_factory=dict)
    incident_attributes: dict[str, Any] | None = None
    is_novel: bool = True
    supporting_candidate_ids: list[str] = Field(default_factory=list)
    lineage: list[dict[str, Any]] = Field(default_factory=list)


class ConstructionRunResult(BaseModel):
    run_id: str
    partition: str
    configuration_id: str
    extraction_method: str
    linking_method: str
    policy_version: str = CONSTRUCTION_POLICY_VERSION
    as_of_date: date = BENCHMARK_AS_OF_DATE
    document_ids: list[str] = Field(default_factory=list)
    local_entities: list[LocalEntityGroup] = Field(default_factory=list)
    entity_resolutions: list[EntityResolutionRecord] = Field(default_factory=list)
    candidates: list[CanonicalCandidateAssertion] = Field(default_factory=list)
    conflict_groups: list[ConflictGroup] = Field(default_factory=list)
    accepted_facts: list[AcceptedCanonicalFact] = Field(default_factory=list)
    corroborations: list[dict[str, Any]] = Field(default_factory=list)
    withheld_candidates: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
