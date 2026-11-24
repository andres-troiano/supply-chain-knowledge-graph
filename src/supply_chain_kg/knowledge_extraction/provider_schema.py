"""Provider-facing DTOs for OpenAI structured outputs.

These types mirror raw extraction semantics with JSON-Schema constraints that
satisfy OpenAI Structured Outputs (all properties required; no free-form
objects; additionalProperties false). Conversion into ``RawExtraction`` is
deterministic and tested.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAffectsAttributes,
    RawAssertion,
    RawEndpointReference,
    RawEntityMention,
    RawEventAttributeEvidence,
    RawEvidenceQuote,
    RawExtraction,
    RawIncidentEvent,
    RawOperatesAttributes,
    RawProducesAttributes,
)

PROVIDER_SCHEMA_VERSION = "m3.2-provider-schema-1.1.0"


class StrictModel(BaseModel):
    """Base for provider DTOs: forbid extras for OpenAI strict schemas."""

    model_config = ConfigDict(extra="forbid")


class ProviderStringPair(StrictModel):
    """OpenAI-safe substitute for dict[str, str]."""

    key: str
    value: str


class ProviderEvidenceQuote(StrictModel):
    quote: str = Field(min_length=1)
    preceding_context: str | None = None
    following_context: str | None = None


class ProviderEndpoint(StrictModel):
    kind: Literal["mention", "local_event"]
    entity_type: Literal["Supplier", "Facility", "Item", "Incident"]
    mention_id: str | None = None
    local_event_id: str | None = None


class ProviderProducesAttributes(StrictModel):
    attribute_kind: Literal["produces"] = "produces"
    lead_time_days: int | None = None
    lead_time_text: str | None = None
    lead_time_status: Literal["stated", "missing", "ambiguous"] = "missing"
    ceased_as_of: str | None = None
    ceased_as_of_precision: Literal["year", "date", "unspecified"] | None = None
    notes: str | None = None


class ProviderOperatesAttributes(StrictModel):
    attribute_kind: Literal["operates"] = "operates"
    notes: str | None = None


class ProviderAffectsAttributes(StrictModel):
    attribute_kind: Literal["affects"] = "affects"
    notes: str | None = None


class ProviderMention(StrictModel):
    mention_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
    entity_type: Literal["Supplier", "Facility", "Item", "Incident"]
    surface_form: str = Field(min_length=1)
    evidence_quotes: list[ProviderEvidenceQuote] = Field(default_factory=list)
    extracted_attributes: list[ProviderStringPair] = Field(default_factory=list)
    contextual_references: list[str] = Field(default_factory=list)
    notes: str | None = None


class ProviderEventAttributeEvidence(StrictModel):
    event_type: list[ProviderEvidenceQuote] = Field(default_factory=list)
    occurrence_date: list[ProviderEvidenceQuote] = Field(default_factory=list)
    reported_status: list[ProviderEvidenceQuote] = Field(default_factory=list)


class ProviderEvent(StrictModel):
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
    attribute_notes: list[ProviderStringPair] = Field(default_factory=list)


class ProviderAssertion(StrictModel):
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


class ProviderExtraction(StrictModel):
    """Top-level structured output schema for the LLM extractor."""

    mentions: list[ProviderMention] = Field(default_factory=list)
    events: list[ProviderEvent] = Field(default_factory=list)
    assertions: list[ProviderAssertion] = Field(default_factory=list)
    extractor_notes: str | None = None


def provider_schema_hash() -> str:
    schema = ProviderExtraction.model_json_schema()
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def openai_strict_schema() -> dict[str, Any]:
    """Schema after OpenAI strict-mode transforms; used for validation/tests."""
    from openai.lib._pydantic import to_strict_json_schema

    return to_strict_json_schema(ProviderExtraction)


def _pairs_to_dict(pairs: list[ProviderStringPair]) -> dict[str, str]:
    return {p.key: p.value for p in pairs}


def _quote(q: ProviderEvidenceQuote) -> RawEvidenceQuote:
    return RawEvidenceQuote(
        quote=q.quote,
        preceding_context=q.preceding_context,
        following_context=q.following_context,
    )


def _normalize_contextual_references(
    refs: list[str],
    *,
    mention_ids: set[str],
    surface_to_id: dict[str, str],
) -> list[str]:
    """Map surface-form refs to mention IDs; drop unresolved/invalid values.

    Models sometimes emit entity names instead of local mention IDs. That must
    not fail the entire document conversion.
    """
    import re

    local_id_re = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
    out: list[str] = []
    for ref in refs:
        if ref in mention_ids:
            out.append(ref)
            continue
        mapped = surface_to_id.get(ref) or surface_to_id.get(ref.strip())
        if mapped and mapped in mention_ids:
            out.append(mapped)
            continue
        # Ignore non-local-id / unresolved surface forms rather than aborting.
        if local_id_re.match(ref) and ref in mention_ids:
            out.append(ref)
    # Preserve order, drop duplicates
    seen: set[str] = set()
    deduped: list[str] = []
    for ref in out:
        if ref not in seen:
            seen.add(ref)
            deduped.append(ref)
    return deduped


_LOCAL_ID_RE = __import__("re").compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")


def _valid_local_id(value: str | None) -> bool:
    return bool(value and _LOCAL_ID_RE.match(value))


def _resolve_endpoint_id(
    value: str | None,
    *,
    known_ids: set[str],
    surface_to_id: dict[str, str],
) -> str | None:
    if value is None:
        return None
    if value in known_ids and _valid_local_id(value):
        return value
    mapped = surface_to_id.get(value) or surface_to_id.get(value.strip())
    if mapped and mapped in known_ids and _valid_local_id(mapped):
        return mapped
    return None


def provider_to_raw(parsed: ProviderExtraction, *, document_id: str) -> RawExtraction:
    """Convert provider output to raw extraction, skipping invalid components.

    Malformed local IDs or endpoints must not discard an otherwise usable document.
    """
    surface_to_id: dict[str, str] = {}
    mentions: list[RawEntityMention] = []
    for m in parsed.mentions:
        if not _valid_local_id(m.mention_id):
            continue
        surface_to_id.setdefault(m.surface_form, m.mention_id)
        surface_to_id.setdefault(m.surface_form.strip(), m.mention_id)
        mentions.append(
            RawEntityMention(
                mention_id=m.mention_id,
                entity_type=m.entity_type,  # type: ignore[arg-type]
                surface_form=m.surface_form,
                evidence_quotes=[_quote(q) for q in m.evidence_quotes],
                extracted_attributes=_pairs_to_dict(m.extracted_attributes),
                contextual_references=[],  # filled after mention_ids known
                notes=m.notes,
            )
        )
    mention_ids = {m.mention_id for m in mentions}
    # Second pass for contextual references against accepted mentions only.
    accepted_by_id = {m.mention_id: m for m in mentions}
    for src in parsed.mentions:
        if src.mention_id not in accepted_by_id:
            continue
        accepted_by_id[src.mention_id].contextual_references = (
            _normalize_contextual_references(
                list(src.contextual_references),
                mention_ids=mention_ids,
                surface_to_id=surface_to_id,
            )
        )

    events: list[RawIncidentEvent] = []
    for e in parsed.events:
        if not _valid_local_id(e.local_event_id):
            continue
        occurrence_date = None
        if e.occurrence_date:
            from datetime import date as date_cls

            try:
                occurrence_date = date_cls.fromisoformat(e.occurrence_date)
            except ValueError:
                occurrence_date = None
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
                attribute_notes=_pairs_to_dict(e.attribute_notes),
            )
        )
    event_ids = {e.local_event_id for e in events}

    assertions: list[RawAssertion] = []
    for a in parsed.assertions:
        if not _valid_local_id(a.assertion_id):
            continue
        try:
            if a.subject.kind == "mention":
                subj_id = _resolve_endpoint_id(
                    a.subject.mention_id,
                    known_ids=mention_ids,
                    surface_to_id=surface_to_id,
                )
                if not subj_id:
                    continue
                subject = RawEndpointReference(
                    kind="mention",
                    entity_type=a.subject.entity_type,  # type: ignore[arg-type]
                    mention_id=subj_id,
                )
            else:
                eid = _resolve_endpoint_id(
                    a.subject.local_event_id,
                    known_ids=event_ids,
                    surface_to_id={},
                )
                if not eid:
                    continue
                subject = RawEndpointReference(
                    kind="local_event",
                    entity_type="Incident",  # type: ignore[arg-type]
                    local_event_id=eid,
                )

            if a.object.kind == "mention":
                obj_id = _resolve_endpoint_id(
                    a.object.mention_id,
                    known_ids=mention_ids,
                    surface_to_id=surface_to_id,
                )
                if not obj_id:
                    continue
                object_ = RawEndpointReference(
                    kind="mention",
                    entity_type=a.object.entity_type,  # type: ignore[arg-type]
                    mention_id=obj_id,
                )
            else:
                eid = _resolve_endpoint_id(
                    a.object.local_event_id,
                    known_ids=event_ids,
                    surface_to_id={},
                )
                if not eid:
                    continue
                object_ = RawEndpointReference(
                    kind="local_event",
                    entity_type="Incident",  # type: ignore[arg-type]
                    local_event_id=eid,
                )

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
                    subject=subject,
                    predicate=a.predicate,  # type: ignore[arg-type]
                    object=object_,
                    polarity=a.polarity,  # type: ignore[arg-type]
                    modality=a.modality,  # type: ignore[arg-type]
                    temporal_scope=a.temporal_scope,  # type: ignore[arg-type]
                    source_stance=a.source_stance,  # type: ignore[arg-type]
                    attributed_to=a.attributed_to,
                    relationship_attributes=attrs,
                    evidence_quotes=[_quote(q) for q in a.evidence_quotes],
                    stance_evidence_quotes=[
                        _quote(q) for q in a.stance_evidence_quotes
                    ],
                    notes=a.notes,
                )
            )
        except Exception:
            # Skip malformed assertion rather than failing the document.
            continue

    notes = parsed.extractor_notes
    skipped = len(parsed.mentions) - len(mentions) + len(parsed.events) - len(events) + (
        len(parsed.assertions) - len(assertions)
    )
    if skipped:
        skip_note = f"provider_to_raw skipped {skipped} invalid component(s)"
        notes = f"{notes}; {skip_note}" if notes else skip_note

    return RawExtraction(
        document_id=document_id,
        mentions=mentions,
        events=events,
        assertions=assertions,
        extractor_notes=notes,
    )
