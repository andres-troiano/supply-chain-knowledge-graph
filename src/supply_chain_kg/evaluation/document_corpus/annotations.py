"""Evaluation-only annotation schemas for the M3 document corpus.

These models must not be imported by ordinary extraction interfaces.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    EntityMention,
    ExtractedIncident,
    LocalId,
    MentionEntityType,
    Predicate,
)


class IdentityStatus(StrEnum):
    MATCH = "match"
    NO_MATCH = "no_match"
    AMBIGUOUS = "ambiguous"


class IntegrationDisposition(StrEnum):
    ELIGIBLE_NOVEL_FACT = "eligible_novel_fact"
    ELIGIBLE_CORROBORATION = "eligible_corroboration"  # legacy umbrella; prefer specific forms
    ELIGIBLE_RELATIONSHIP_CORROBORATION = "eligible_relationship_corroboration"
    ELIGIBLE_ATTRIBUTE_CORROBORATION = "eligible_attribute_corroboration"
    ATTRIBUTE_CONFLICT = "attribute_conflict"
    NEGATIVE_ASSERTION = "negative_assertion"
    NON_ASSERTED = "non_asserted"
    HISTORICAL_NOT_CURRENT = "historical_not_current"
    UNRESOLVED_ENTITY = "unresolved_entity"
    AMBIGUOUS_ENTITY = "ambiguous_entity"
    MISSING_REQUIRED_ATTRIBUTE = "missing_required_attribute"
    CONFLICTING_WITH_AUTHORITATIVE_SOURCE = "conflicting_with_authoritative_source"
    OUTSIDE_MATERIALIZATION_SCOPE = "outside_materialization_scope"
    PLANNED_OR_CONDITIONAL = "planned_or_conditional"
    POSSIBLE_ONLY = "possible_only"
    REJECTED_OR_UNENDORSED = "rejected_or_unendorsed"


class AnnotationProvenance(BaseModel):
    authoring_method: Literal[
        "manual",
        "scenario_authored",
        "programmatic_consistency",
        "ai_assisted_draft",
    ]
    review_status: Literal[
        "draft",
        "author_inspected",
        "programmatically_validated",
        "independent_human_review",
    ]
    notes: str | None = None


class MentionIdentityGold(BaseModel):
    mention_id: LocalId
    entity_type: MentionEntityType
    identity_status: IdentityStatus
    canonical_id: str | None = None
    candidate_canonical_ids: list[str] = Field(default_factory=list)
    underlying_identity: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def check_status_fields(self) -> MentionIdentityGold:
        if self.identity_status == IdentityStatus.MATCH and not self.canonical_id:
            raise ValueError("match identity requires canonical_id")
        if self.identity_status == IdentityStatus.NO_MATCH and self.canonical_id:
            raise ValueError("no_match identity must not set canonical_id")
        if self.identity_status == IdentityStatus.AMBIGUOUS and self.canonical_id:
            raise ValueError("ambiguous identity must not set a unique canonical_id")
        return self


class EventIdentityGold(BaseModel):
    local_event_id: LocalId
    planned_canonical_incident_id: str
    cross_document_group: str | None = None
    notes: str | None = None


class AssertionEligibilityGold(BaseModel):
    assertion_id: LocalId
    disposition: IntegrationDisposition
    notes: str | None = None


class CanonicalFactGold(BaseModel):
    """Expected novel (or corroborating) canonical graph fact."""

    fact_id: LocalId
    predicate: Predicate
    subject_canonical_id: str
    object_canonical_id: str
    relationship_attributes: dict[str, Any] = Field(default_factory=dict)
    incident_attributes: dict[str, Any] | None = None
    source_assertion_ids: list[str] = Field(default_factory=list)
    is_novel: bool = True
    notes: str | None = None


class NegativeCandidateAssertion(BaseModel):
    """Deliberately incorrect candidate for later validation tests."""

    candidate_id: LocalId
    document_id: LocalId
    defect_codes: list[str]
    assertion: dict[str, Any]
    notes: str | None = None


class DocumentExtractionGold(BaseModel):
    """What the document states (extraction ground truth)."""

    document_id: LocalId
    mentions: list[EntityMention] = Field(default_factory=list)
    events: list[ExtractedIncident] = Field(default_factory=list)
    assertions: list[Assertion] = Field(default_factory=list)
    provenance: AnnotationProvenance
    scenarios: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_local_references(self) -> DocumentExtractionGold:
        mention_ids = {m.mention_id for m in self.mentions}
        if len(mention_ids) != len(self.mentions):
            raise ValueError(f"duplicate mention_id in {self.document_id}")
        event_ids = {e.local_event_id for e in self.events}
        if len(event_ids) != len(self.events):
            raise ValueError(f"duplicate local_event_id in {self.document_id}")
        assertion_ids = {a.assertion_id for a in self.assertions}
        if len(assertion_ids) != len(self.assertions):
            raise ValueError(f"duplicate assertion_id in {self.document_id}")
        for mention in self.mentions:
            for ref in mention.contextual_references:
                if ref not in mention_ids and ref not in event_ids:
                    raise ValueError(
                        f"dangling contextual_reference {ref} in mention {mention.mention_id}"
                    )
        for assertion in self.assertions:
            if assertion.document_id != self.document_id:
                raise ValueError(
                    f"assertion {assertion.assertion_id} document_id mismatch"
                )
            _check_endpoint(assertion.subject_reference, mention_ids, event_ids)
            _check_endpoint(assertion.object_reference, mention_ids, event_ids)
        return self


def _check_endpoint(ref: Any, mention_ids: set[str], event_ids: set[str]) -> None:
    if ref.kind == "mention":
        if ref.mention_id not in mention_ids:
            raise ValueError(f"dangling mention reference: {ref.mention_id}")
    elif ref.kind == "local_event":
        if ref.local_event_id not in event_ids:
            raise ValueError(f"dangling local_event reference: {ref.local_event_id}")


class DocumentEvaluationBundle(BaseModel):
    """Full evaluation-only annotation package for one document."""

    extraction: DocumentExtractionGold
    identities: list[MentionIdentityGold] = Field(default_factory=list)
    event_identities: list[EventIdentityGold] = Field(default_factory=list)
    eligibility: list[AssertionEligibilityGold] = Field(default_factory=list)
    canonical_facts: list[CanonicalFactGold] = Field(default_factory=list)
    negative_candidates: list[NegativeCandidateAssertion] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_cross_links(self) -> DocumentEvaluationBundle:
        mention_ids = {m.mention_id for m in self.extraction.mentions}
        event_ids = {e.local_event_id for e in self.extraction.events}
        assertion_ids = {a.assertion_id for a in self.extraction.assertions}
        id_mention_ids = {i.mention_id for i in self.identities}
        if id_mention_ids - mention_ids:
            raise ValueError("identity gold references unknown mentions")
        for ev in self.event_identities:
            if ev.local_event_id not in event_ids:
                raise ValueError(f"unknown event identity: {ev.local_event_id}")
        elig_ids = {e.assertion_id for e in self.eligibility}
        if elig_ids - assertion_ids:
            raise ValueError("eligibility gold references unknown assertions")
        if assertion_ids - elig_ids:
            raise ValueError("every gold assertion requires an eligibility label")
        return self


class ItemAliasEntry(BaseModel):
    item_id: str
    canonical_name: str
    item_code: str | None = None
    aliases: list[str] = Field(default_factory=list)


class ItemAliasCatalog(BaseModel):
    """Visible item identity catalog (not held-out mention gold)."""

    catalog_version: str
    partition: str
    entries: list[ItemAliasEntry]
    ambiguous_aliases: dict[str, list[str]] = Field(default_factory=dict)
    notes: str | None = None


class DownstreamExpectation(BaseModel):
    """Representative expected downstream query changes for a partition."""

    incident_id: str
    pending_order_ids: list[str] = Field(default_factory=list)
    customer_ids: list[str] = Field(default_factory=list)
    notes: str | None = None


class PartitionGraphBundle(BaseModel):
    """Metadata describing base vs expected final graphs for a partition."""

    partition: str
    base_dataset_version: str
    final_dataset_version: str
    novel_fact_ids: list[str] = Field(default_factory=list)
    corroboration_fact_ids: list[str] = Field(default_factory=list)
    downstream_expectations: list[DownstreamExpectation] = Field(default_factory=list)
