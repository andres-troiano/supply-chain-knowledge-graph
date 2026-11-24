"""Provider-facing DTOs for OpenAI structured outputs.

These types mirror raw extraction semantics with JSON-Schema-friendly
constraints. Conversion into ``RawExtraction`` is deterministic and tested.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAssertion,
    RawEndpointReference,
    RawEntityMention,
    RawEventAttributeEvidence,
    RawEvidenceQuote,
    RawExtraction,
    RawIncidentEvent,
    RawProducesAttributes,
    RawOperatesAttributes,
    RawAffectsAttributes,
)

PROVIDER_SCHEMA_VERSION = "m3.2-provider-schema-1.0.0"


class ProviderEvidenceQuote(BaseModel):
    quote: str = Field(min_length=1)
    preceding_context: str | None = None
    following_context: str | None = None


class ProviderEndpoint(BaseModel):
    kind: Literal["mention", "local_event"]
    entity_type: Literal["Supplier", "Facility", "Item", "Incident"]
    mention_id: str | None = None
    local_event_id: str | None = None


class ProviderProducesAttributes(BaseModel):
    attribute_kind: Literal["produces"] = "produces"
    lead_time_days: int | None = None
    lead_time_text: str | None = None
    lead_time_status: Literal["stated", "missing", "ambiguous"] = "missing"
    ceased_as_of: str | None = None
    ceased_as_of_precision: Literal["year", "date", "unspecified"] | None = None
    notes: str | None = None


class ProviderOperatesAttributes(BaseModel):
    attribute_kind: Literal["operates"] = "operates"
    notes: str | None = None


class ProviderAffectsAttributes(BaseModel):
    attribute_kind: Literal["affects"] = "affects"
    notes: str | None = None


class ProviderMention(BaseModel):
    mention_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
    entity_type: Literal["Supplier", "Facility", "Item", "Incident"]
    surface_form: str = Field(min_length=1)
    evidence_quotes: list[ProviderEvidenceQuote] = Field(default_factory=list)
    extracted_attributes: dict[str, str] = Field(default_factory=dict)
    contextual_references: list[str] = Field(default_factory=list)
    notes: str | None = None


class ProviderEventAttributeEvidence(BaseModel):
    event_type: list[ProviderEvidenceQuote] = Field(default_factory=list)
    occurrence_date: list[ProviderEvidenceQuote] = Field(default_factory=list)
    reported_status: list[ProviderEvidenceQuote] = Field(default_factory=list)


class ProviderEvent(BaseModel):
    local_event_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
    event_type: str | None = None
    event_description: str = Field(min_length=1)
    occurrence_date: str | None = None  # ISO date YYYY-MM-DD or null
    occurrence_date_text: str | None = None
    reported_status: str | None = None
    evidence_quotes: list[ProviderEvidenceQuote] = Field(default_factory=list)
    attribute_evidence: ProviderEventAttributeEvidence = Field(
        default_factory=ProviderEventAttributeEvidence
    )
    attribute_notes: dict[str, str] = Field(default_factory=dict)


class ProviderAssertion(BaseModel):
    assertion_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
    subject: ProviderEndpoint
    predicate: Literal["AFFECTS", "PRODUCES", "OPERATES"]
    object: ProviderEndpoint
    polarity: Literal["positive", "negative"]
    modality: Literal["asserted", "possible", "planned", "conditional", "unknown"]
    temporal_scope: Literal[
        "current_at_publication", "historical", "future", "unspecified"
    ]
    source_stance: Literal["endorsed", "reported", "rejected", "unclear"] = "endorsed"
    attributed_to: str | None = None
    produces_attributes: ProviderProducesAttributes | None = None
    operates_attributes: ProviderOperatesAttributes | None = None
    affects_attributes: ProviderAffectsAttributes | None = None
    evidence_quotes: list[ProviderEvidenceQuote] = Field(min_length=1)
    stance_evidence_quotes: list[ProviderEvidenceQuote] = Field(default_factory=list)
    notes: str | None = None


class ProviderExtraction(BaseModel):
    """Top-level structured output schema for the LLM extractor."""

    mentions: list[ProviderMention] = Field(default_factory=list)
    events: list[ProviderEvent] = Field(default_factory=list)
    assertions: list[ProviderAssertion] = Field(default_factory=list)
    extractor_notes: str | None = None


def provider_schema_hash() -> str:
    schema = ProviderExtraction.model_json_schema()
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _quote(q: ProviderEvidenceQuote) -> RawEvidenceQuote:
    return RawEvidenceQuote(
        quote=q.quote,
        preceding_context=q.preceding_context,
        following_context=q.following_context,
    )


def provider_to_raw(parsed: ProviderExtraction, *, document_id: str) -> RawExtraction:
    mentions = [
        RawEntityMention(
            mention_id=m.mention_id,
            entity_type=m.entity_type,  # type: ignore[arg-type]
            surface_form=m.surface_form,
            evidence_quotes=[_quote(q) for q in m.evidence_quotes],
            extracted_attributes=dict(m.extracted_attributes),
            contextual_references=list(m.contextual_references),
            notes=m.notes,
        )
        for m in parsed.mentions
    ]
    events = []
    for e in parsed.events:
        occurrence_date = None
        if e.occurrence_date:
            from datetime import date as date_cls

            occurrence_date = date_cls.fromisoformat(e.occurrence_date)
        events.append(
            RawIncidentEvent(
                local_event_id=e.local_event_id,
                event_type=e.event_type,
                event_description=e.event_description,
                occurrence_date=occurrence_date,
                occurrence_date_text=e.occurrence_date_text,
                reported_status=e.reported_status,
                evidence_quotes=[_quote(q) for q in e.evidence_quotes],
                attribute_evidence=RawEventAttributeEvidence(
                    event_type=[_quote(q) for q in e.attribute_evidence.event_type],
                    occurrence_date=[
                        _quote(q) for q in e.attribute_evidence.occurrence_date
                    ],
                    reported_status=[
                        _quote(q) for q in e.attribute_evidence.reported_status
                    ],
                ),
                attribute_notes=dict(e.attribute_notes),
            )
        )
    assertions = []
    for a in parsed.assertions:
        attrs: Any = None
        if a.predicate == "PRODUCES":
            attrs = (
                RawProducesAttributes(**a.produces_attributes.model_dump())
                if a.produces_attributes
                else RawProducesAttributes()
            )
        elif a.predicate == "OPERATES":
            attrs = (
                RawOperatesAttributes(**a.operates_attributes.model_dump())
                if a.operates_attributes
                else RawOperatesAttributes()
            )
        else:
            attrs = (
                RawAffectsAttributes(**a.affects_attributes.model_dump())
                if a.affects_attributes
                else RawAffectsAttributes()
            )
        assertions.append(
            RawAssertion(
                assertion_id=a.assertion_id,
                subject=RawEndpointReference(
                    kind=a.subject.kind,
                    entity_type=a.subject.entity_type,  # type: ignore[arg-type]
                    mention_id=a.subject.mention_id,
                    local_event_id=a.subject.local_event_id,
                ),
                predicate=a.predicate,  # type: ignore[arg-type]
                object=RawEndpointReference(
                    kind=a.object.kind,
                    entity_type=a.object.entity_type,  # type: ignore[arg-type]
                    mention_id=a.object.mention_id,
                    local_event_id=a.object.local_event_id,
                ),
                polarity=a.polarity,  # type: ignore[arg-type]
                modality=a.modality,  # type: ignore[arg-type]
                temporal_scope=a.temporal_scope,  # type: ignore[arg-type]
                source_stance=a.source_stance,  # type: ignore[arg-type]
                attributed_to=a.attributed_to,
                relationship_attributes=attrs,
                evidence_quotes=[_quote(q) for q in a.evidence_quotes],
                stance_evidence_quotes=[_quote(q) for q in a.stance_evidence_quotes],
                notes=a.notes,
            )
        )
    return RawExtraction(
        document_id=document_id,
        mentions=mentions,
        events=events,
        assertions=assertions,
        extractor_notes=parsed.extractor_notes,
    )
