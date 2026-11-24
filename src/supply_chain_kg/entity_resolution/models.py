"""Shared entity-resolution data structures.

Matching methods receive only ``MatchingRecord`` / ``MasterCandidate`` inputs.
Evaluation-only identity mappings live in ``evaluation.ground_truth`` and must
not be imported by matcher implementations.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class EntityType(StrEnum):
    SUPPLIER = "supplier"
    FACILITY = "facility"


class MatchingMethod(StrEnum):
    ORACLE = "E0_oracle"
    EXACT = "E1_exact"
    FUZZY = "E2_fuzzy"
    MULTI_ATTRIBUTE = "E3_multi_attribute"
    RELATIONSHIP_AWARE = "E4_relationship_aware"
    RELATIONSHIP_AWARE_ORACLE_SUPPLIER = "E4x_oracle_supplier_ablation"


class DecisionStatus(StrEnum):
    ACCEPTED = "accepted"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"


class SourceSystem(StrEnum):
    PROCUREMENT = "procurement"
    RISK = "risk"


class MatchingRecord(BaseModel):
    """Normalized external record presented to matchers.

    Identity is (source_system, entity_type, source_record_id). Local IDs alone
    are not unique across systems.
    """

    source_system: SourceSystem
    source_record_id: str = Field(min_length=1)
    entity_type: EntityType
    name: str = Field(min_length=1)
    country: str | None = None
    city: str | None = None
    address: str | None = None
    postal_code: str | None = None
    # Soft relational context for facilities (external supplier/org id)
    associated_supplier_source_id: str | None = None
    associated_supplier_source_system: SourceSystem | None = None
    extra: dict[str, Any] = Field(default_factory=dict)

    @property
    def source_key(self) -> tuple[str, str, str]:
        return (self.source_system.value, self.entity_type.value, self.source_record_id)


class MasterCandidate(BaseModel):
    """ERP master catalog entry visible to the resolver."""

    canonical_id: str = Field(min_length=1)
    entity_type: EntityType
    name: str = Field(min_length=1)
    country: str | None = None
    city: str | None = None
    address: str | None = None
    postal_code: str | None = None
    # For facilities: authoritative operator supplier canonical id
    operator_supplier_id: str | None = None
    # For suppliers: registration country (may differ from facility countries)
    registration_country: str | None = None


class CandidateScore(BaseModel):
    canonical_id: str
    score: float
    features: dict[str, float] = Field(default_factory=dict)


class ResolutionDecision(BaseModel):
    source_system: SourceSystem
    source_record_id: str
    entity_type: EntityType
    matching_method: MatchingMethod
    decision_status: DecisionStatus
    accepted_canonical_id: str | None = None
    top_candidate_id: str | None = None
    top_candidate_score: float | None = None
    second_candidate_id: str | None = None
    second_candidate_score: float | None = None
    score_margin: float | None = None
    feature_scores: dict[str, float] = Field(default_factory=dict)
    decision_reason: str
    matching_configuration_id: str

    @property
    def source_key(self) -> tuple[str, str, str]:
        return (self.source_system.value, self.entity_type.value, self.source_record_id)


class MatchingConfiguration(BaseModel):
    """Frozen acceptance / scoring configuration for a matching method."""

    configuration_id: str
    method: MatchingMethod
    min_score: float = 0.0
    min_margin: float = 0.0
    min_evidence_features: int = 0
    weights: dict[str, float] = Field(default_factory=dict)
    similarity_function: str | None = None
    notes: str = ""


class ResolutionBundle(BaseModel):
    """All resolution decisions for one method run."""

    method: MatchingMethod
    configuration: MatchingConfiguration
    decisions: list[ResolutionDecision]

    def accepted_map(self, entity_type: EntityType | None = None) -> dict[tuple[str, str], str]:
        """Map (source_system, source_record_id) -> canonical_id for accepted links."""
        out: dict[tuple[str, str], str] = {}
        for d in self.decisions:
            if d.decision_status != DecisionStatus.ACCEPTED:
                continue
            if entity_type is not None and d.entity_type != entity_type:
                continue
            if d.accepted_canonical_id is None:
                continue
            out[(d.source_system.value, d.source_record_id)] = d.accepted_canonical_id
        return out
