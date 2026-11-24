"""Raw extraction artifacts (quotes without required offsets).

Raw extraction captures propositions found in a document. It does not decide
canonical entity identity, promotion eligibility, or graph updates.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, model_validator

from supply_chain_kg.knowledge_extraction.models import (
    LocalId,
    MentionEntityType,
    Modality,
    NonEmptyStr,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)


class RawEvidenceQuote(BaseModel):
    """Exact textual quotation; offsets are recovered during grounding."""

    quote: NonEmptyStr
    preceding_context: str | None = None
    following_context: str | None = None
    expected_start: int | None = None


class RawEndpointReference(BaseModel):
    kind: Literal["mention", "local_event"]
    entity_type: MentionEntityType
    mention_id: LocalId | None = None
    local_event_id: LocalId | None = None

    @model_validator(mode="after")
    def check_ids(self) -> RawEndpointReference:
        if self.kind == "mention":
            if not self.mention_id:
                raise ValueError("mention endpoint requires mention_id")
        elif self.kind == "local_event":
            if not self.local_event_id:
                raise ValueError("local_event endpoint requires local_event_id")
            if self.entity_type != MentionEntityType.INCIDENT:
                raise ValueError("local_event endpoint entity_type must be Incident")
        return self


class RawProducesAttributes(BaseModel):
    attribute_kind: Literal["produces"] = "produces"
    lead_time_days: int | None = None
    lead_time_text: str | None = None
    lead_time_status: Literal["stated", "missing", "ambiguous"] = "missing"
    ceased_as_of: str | None = None
    ceased_as_of_precision: Literal["year", "date", "unspecified"] | None = None
    notes: str | None = None


class RawOperatesAttributes(BaseModel):
    attribute_kind: Literal["operates"] = "operates"
    notes: str | None = None


class RawAffectsAttributes(BaseModel):
    attribute_kind: Literal["affects"] = "affects"
    notes: str | None = None


RawRelationshipAttributes = Annotated[
    RawProducesAttributes | RawOperatesAttributes | RawAffectsAttributes,
    Field(discriminator="attribute_kind"),
]


class RawEntityMention(BaseModel):
    mention_id: LocalId
    entity_type: MentionEntityType
    surface_form: NonEmptyStr
    evidence_quotes: list[RawEvidenceQuote] = Field(default_factory=list)
    extracted_attributes: dict[str, Any] = Field(default_factory=dict)
    contextual_references: list[LocalId] = Field(default_factory=list)
    notes: str | None = None


class RawEventAttributeEvidence(BaseModel):
    event_type: list[RawEvidenceQuote] = Field(default_factory=list)
    occurrence_date: list[RawEvidenceQuote] = Field(default_factory=list)
    reported_status: list[RawEvidenceQuote] = Field(default_factory=list)


class RawIncidentEvent(BaseModel):
    local_event_id: LocalId
    event_type: str | None = None
    event_description: NonEmptyStr
    occurrence_date: date | None = None
    occurrence_date_text: str | None = None
    reported_status: str | None = None
    evidence_quotes: list[RawEvidenceQuote] = Field(default_factory=list)
    attribute_evidence: RawEventAttributeEvidence = Field(
        default_factory=RawEventAttributeEvidence
    )
    attribute_notes: dict[str, str] = Field(default_factory=dict)


class RawAssertion(BaseModel):
    assertion_id: LocalId
    subject: RawEndpointReference
    predicate: Predicate
    object: RawEndpointReference
    polarity: Polarity
    modality: Modality
    temporal_scope: TemporalScope
    source_stance: SourceStance = SourceStance.ENDORSED
    attributed_to: str | None = None
    relationship_attributes: RawRelationshipAttributes | dict[str, Any] | None = None
    evidence_quotes: list[RawEvidenceQuote] = Field(min_length=1)
    stance_evidence_quotes: list[RawEvidenceQuote] = Field(default_factory=list)
    notes: str | None = None


class RawExtraction(BaseModel):
    """Document-local raw extraction (no offsets required)."""

    document_id: LocalId | None = None
    mentions: list[RawEntityMention] = Field(default_factory=list)
    events: list[RawIncidentEvent] = Field(default_factory=list)
    assertions: list[RawAssertion] = Field(default_factory=list)
    extractor_notes: str | None = None

    @model_validator(mode="after")
    def check_unique_ids(self) -> RawExtraction:
        mention_ids = [m.mention_id for m in self.mentions]
        if len(set(mention_ids)) != len(mention_ids):
            raise ValueError("duplicate mention_id in raw extraction")
        event_ids = [e.local_event_id for e in self.events]
        if len(set(event_ids)) != len(event_ids):
            raise ValueError("duplicate local_event_id in raw extraction")
        assertion_ids = [a.assertion_id for a in self.assertions]
        if len(set(assertion_ids)) != len(assertion_ids):
            raise ValueError("duplicate assertion_id in raw extraction")
        return self
