"""Deterministic normalization and evidence alignment (raw → grounded)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from supply_chain_kg.knowledge_extraction.evidence import (
    align_quote_to_offsets,
    find_exact_occurrences,
)
from supply_chain_kg.knowledge_extraction.models import (
    AffectsAttributes,
    Assertion,
    Document,
    EntityMention,
    EvidenceSpan,
    ExtractedIncident,
    EventAttributeEvidence,
    LocalEventReference,
    MentionReference,
    OperatesAttributes,
    Predicate,
    ProducesAttributes,
    PREDICATE_ENDPOINT_TYPES,
)
from supply_chain_kg.knowledge_extraction.incident_type_normalize import (
    normalize_incident_type,
)
from supply_chain_kg.knowledge_extraction.normalize import (
    NormalizationCheck,
    check_lead_time_consistency,
    check_occurrence_date_consistency,
)
from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAssertion,
    RawEntityMention,
    RawEvidenceQuote,
    RawExtraction,
    RawIncidentEvent,
    RawProducesAttributes,
)

NORMALIZATION_VERSION = "m3.2-normalization-1.0.0"


RejectionSeverity = Literal["component", "dependent", "document"]


@dataclass
class RejectedComponent:
    component_kind: Literal["mention", "event", "assertion", "evidence", "document"]
    component_id: str | None
    reason_code: str
    message: str
    severity: RejectionSeverity = "component"
    raw_payload: dict[str, Any] | None = None


@dataclass
class AlignmentAmbiguity:
    component_kind: str
    component_id: str | None
    quote: str
    candidate_starts: list[int]
    message: str


@dataclass
class GroundingResult:
    document_id: str
    normalization_version: str = NORMALIZATION_VERSION
    status: Literal["success", "partial", "empty", "document_failure"] = "success"
    mentions: list[EntityMention] = field(default_factory=list)
    events: list[ExtractedIncident] = field(default_factory=list)
    assertions: list[Assertion] = field(default_factory=list)
    rejected: list[RejectedComponent] = field(default_factory=list)
    ambiguities: list[AlignmentAmbiguity] = field(default_factory=list)
    normalization_checks: list[NormalizationCheck] = field(default_factory=list)
    raw_extraction: RawExtraction | None = None


def _disambiguate_quote(
    text: str,
    quote_obj: RawEvidenceQuote,
) -> EvidenceSpan | list[int] | None:
    """Align a raw quote; return span, candidate starts (ambiguous), or None (missing)."""
    quote = quote_obj.quote
    occurrences = find_exact_occurrences(text, quote)
    if not occurrences:
        return None
    if quote_obj.expected_start is not None:
        try:
            aligned = align_quote_to_offsets(
                text, quote, expected_start=quote_obj.expected_start
            )
            if isinstance(aligned, EvidenceSpan):
                return aligned
        except ValueError:
            return None
    if len(occurrences) == 1:
        occ = occurrences[0]
        return EvidenceSpan(quote=quote, start=occ.start, end=occ.end)

    # Optional context disambiguation
    if quote_obj.preceding_context or quote_obj.following_context:
        filtered = []
        for occ in occurrences:
            ok = True
            if quote_obj.preceding_context:
                prefix = text[max(0, occ.start - len(quote_obj.preceding_context)) : occ.start]
                if not prefix.endswith(quote_obj.preceding_context):
                    ok = False
            if quote_obj.following_context and ok:
                suffix = text[occ.end : occ.end + len(quote_obj.following_context)]
                if not suffix.startswith(quote_obj.following_context):
                    ok = False
            if ok:
                filtered.append(occ)
        if len(filtered) == 1:
            occ = filtered[0]
            return EvidenceSpan(quote=quote, start=occ.start, end=occ.end)
        if filtered:
            return [o.start for o in filtered]
    return [o.start for o in occurrences]


def _align_quotes(
    text: str,
    quotes: list[RawEvidenceQuote],
    *,
    component_kind: str,
    component_id: str | None,
    rejected: list[RejectedComponent],
    ambiguities: list[AlignmentAmbiguity],
    require_at_least_one: bool,
) -> list[EvidenceSpan]:
    spans: list[EvidenceSpan] = []
    for quote_obj in quotes:
        result = _disambiguate_quote(text, quote_obj)
        if result is None:
            rejected.append(
                RejectedComponent(
                    component_kind="evidence",
                    component_id=component_id,
                    reason_code="fabricated_or_missing_quote",
                    message=f"quotation not found in document text: {quote_obj.quote!r}",
                    raw_payload=quote_obj.model_dump(mode="json"),
                )
            )
            continue
        if isinstance(result, list):
            ambiguities.append(
                AlignmentAmbiguity(
                    component_kind=component_kind,
                    component_id=component_id,
                    quote=quote_obj.quote,
                    candidate_starts=result,
                    message="quotation occurs multiple times; alignment unresolved",
                )
            )
            rejected.append(
                RejectedComponent(
                    component_kind="evidence",
                    component_id=component_id,
                    reason_code="ambiguous_quote_location",
                    message=(
                        f"ambiguous quotation for {component_kind} {component_id}: "
                        f"candidates={result}"
                    ),
                    raw_payload=quote_obj.model_dump(mode="json"),
                )
            )
            continue
        spans.append(result)
    if require_at_least_one and not spans and quotes:
        rejected.append(
            RejectedComponent(
                component_kind=component_kind,  # type: ignore[arg-type]
                component_id=component_id,
                reason_code="missing_valid_evidence",
                message=f"{component_kind} {component_id} has no uniquely aligned evidence",
            )
        )
    return spans


def _coerce_attributes(
    predicate: Predicate, attrs: Any
) -> ProducesAttributes | OperatesAttributes | AffectsAttributes:
    if attrs is None:
        if predicate == Predicate.PRODUCES:
            return ProducesAttributes()
        if predicate == Predicate.OPERATES:
            return OperatesAttributes()
        return AffectsAttributes()
    if isinstance(attrs, (ProducesAttributes, OperatesAttributes, AffectsAttributes)):
        data = attrs.model_dump()
    elif isinstance(attrs, dict):
        data = dict(attrs)
    else:
        data = attrs.model_dump() if hasattr(attrs, "model_dump") else {}
    data.pop("attribute_kind", None)
    if predicate == Predicate.PRODUCES:
        return ProducesAttributes.model_validate(data)
    if predicate == Predicate.OPERATES:
        return OperatesAttributes.model_validate(data)
    return AffectsAttributes.model_validate(data)


def ground_raw_extraction(
    document: Document,
    raw: RawExtraction,
    *,
    reject_on_normalization_inconsistency: bool = False,
) -> GroundingResult:
    """Validate and ground a raw extraction against ``document.text``."""
    result = GroundingResult(document_id=document.document_id, raw_extraction=raw)
    if raw.document_id is not None and raw.document_id != document.document_id:
        result.rejected.append(
            RejectedComponent(
                component_kind="document",
                component_id=raw.document_id,
                reason_code="document_id_mismatch",
                message=(
                    f"raw document_id {raw.document_id!r} does not match "
                    f"input document {document.document_id!r}; input identity wins"
                ),
                severity="document",
            )
        )
        # Continue with input document identity; do not trust model document_id.

    text = document.text
    accepted_mention_ids: set[str] = set()
    accepted_event_ids: set[str] = set()

    # Mentions
    for mention in raw.mentions:
        try:
            spans = _align_quotes(
                text,
                mention.evidence_quotes,
                component_kind="mention",
                component_id=mention.mention_id,
                rejected=result.rejected,
                ambiguities=result.ambiguities,
                require_at_least_one=False,
            )
            grounded = EntityMention(
                mention_id=mention.mention_id,
                entity_type=mention.entity_type,
                surface_form=mention.surface_form,
                evidence_spans=spans,
                extracted_attributes=dict(mention.extracted_attributes),
                contextual_references=list(mention.contextual_references),
                notes=mention.notes,
            )
            # Prefer surface-form span when evidence empty but surface occurs uniquely
            if not grounded.evidence_spans:
                surface_align = _disambiguate_quote(
                    text, RawEvidenceQuote(quote=mention.surface_form)
                )
                if isinstance(surface_align, EvidenceSpan):
                    grounded.evidence_spans = [surface_align]
                elif surface_align is None:
                    result.rejected.append(
                        RejectedComponent(
                            component_kind="mention",
                            component_id=mention.mention_id,
                            reason_code="surface_form_not_found",
                            message=(
                                f"mention surface_form not found in text: "
                                f"{mention.surface_form!r}"
                            ),
                            raw_payload=mention.model_dump(mode="json"),
                        )
                    )
                    continue
                else:
                    result.ambiguities.append(
                        AlignmentAmbiguity(
                            component_kind="mention",
                            component_id=mention.mention_id,
                            quote=mention.surface_form,
                            candidate_starts=surface_align,
                            message="surface_form occurs multiple times without disambiguation",
                        )
                    )
                    # Keep mention without span when surface is ambiguous but present
            result.mentions.append(grounded)
            accepted_mention_ids.add(mention.mention_id)
        except Exception as exc:  # noqa: BLE001 - component isolation
            result.rejected.append(
                RejectedComponent(
                    component_kind="mention",
                    component_id=mention.mention_id,
                    reason_code="mention_grounding_error",
                    message=str(exc),
                    raw_payload=mention.model_dump(mode="json"),
                )
            )

    # Events
    for event in raw.events:
        try:
            evidence = _align_quotes(
                text,
                event.evidence_quotes,
                component_kind="event",
                component_id=event.local_event_id,
                rejected=result.rejected,
                ambiguities=result.ambiguities,
                require_at_least_one=False,
            )
            attr_ev = EventAttributeEvidence(
                event_type=_align_quotes(
                    text,
                    event.attribute_evidence.event_type,
                    component_kind="event",
                    component_id=f"{event.local_event_id}.event_type",
                    rejected=result.rejected,
                    ambiguities=result.ambiguities,
                    require_at_least_one=False,
                ),
                occurrence_date=_align_quotes(
                    text,
                    event.attribute_evidence.occurrence_date,
                    component_kind="event",
                    component_id=f"{event.local_event_id}.occurrence_date",
                    rejected=result.rejected,
                    ambiguities=result.ambiguities,
                    require_at_least_one=False,
                ),
                reported_status=_align_quotes(
                    text,
                    event.attribute_evidence.reported_status,
                    component_kind="event",
                    component_id=f"{event.local_event_id}.reported_status",
                    rejected=result.rejected,
                    ambiguities=result.ambiguities,
                    require_at_least_one=False,
                ),
            )
            date_check = check_occurrence_date_consistency(
                occurrence_date_text=event.occurrence_date_text,
                occurrence_date=event.occurrence_date,
            )
            result.normalization_checks.append(date_check)
            if not date_check.consistent and reject_on_normalization_inconsistency:
                result.rejected.append(
                    RejectedComponent(
                        component_kind="event",
                        component_id=event.local_event_id,
                        reason_code="normalization_inconsistency",
                        message=date_check.message or "occurrence_date inconsistent",
                        raw_payload=event.model_dump(mode="json"),
                    )
                )
                continue
            type_norm = normalize_incident_type(event.event_type)
            grounded_event = ExtractedIncident(
                local_event_id=event.local_event_id,
                event_type=event.event_type,  # preserve original extracted label
                event_type_normalized=type_norm.normalized,
                event_type_normalization=type_norm.as_dict(),
                event_description=event.event_description,
                occurrence_date=event.occurrence_date,
                occurrence_date_text=event.occurrence_date_text,
                reported_status=event.reported_status,
                evidence=evidence,
                attribute_evidence=attr_ev,
                attribute_notes=dict(event.attribute_notes),
            )
            result.events.append(grounded_event)
            accepted_event_ids.add(event.local_event_id)
        except Exception as exc:  # noqa: BLE001
            result.rejected.append(
                RejectedComponent(
                    component_kind="event",
                    component_id=event.local_event_id,
                    reason_code="event_grounding_error",
                    message=str(exc),
                    raw_payload=event.model_dump(mode="json"),
                )
            )

    # Validate contextual references on accepted mentions
    for mention in list(result.mentions):
        bad_refs = [
            ref
            for ref in mention.contextual_references
            if ref not in accepted_mention_ids and ref not in accepted_event_ids
        ]
        if bad_refs:
            result.rejected.append(
                RejectedComponent(
                    component_kind="mention",
                    component_id=mention.mention_id,
                    reason_code="invalid_contextual_reference",
                    message=f"dangling contextual_references: {bad_refs}",
                    raw_payload={"contextual_references": bad_refs},
                )
            )
            # Drop invalid refs but keep mention
            mention.contextual_references = [
                r for r in mention.contextual_references if r not in bad_refs
            ]

    # Assertions
    for assertion in raw.assertions:
        try:
            _ground_assertion(
                document=document,
                assertion=assertion,
                accepted_mention_ids=accepted_mention_ids,
                accepted_event_ids=accepted_event_ids,
                result=result,
                reject_on_normalization_inconsistency=reject_on_normalization_inconsistency,
            )
        except Exception as exc:  # noqa: BLE001
            result.rejected.append(
                RejectedComponent(
                    component_kind="assertion",
                    component_id=assertion.assertion_id,
                    reason_code="assertion_grounding_error",
                    message=str(exc),
                    raw_payload=assertion.model_dump(mode="json"),
                )
            )

    if not result.mentions and not result.events and not result.assertions:
        if raw.mentions or raw.events or raw.assertions:
            result.status = "document_failure" if any(
                r.severity == "document" for r in result.rejected
            ) else "partial"
            if not result.assertions and (raw.assertions or raw.events or raw.mentions):
                # All components rejected
                result.status = "partial"
        else:
            result.status = "empty"
    elif result.rejected:
        result.status = "partial"
    else:
        result.status = "success"
    return result


def _ground_assertion(
    *,
    document: Document,
    assertion: RawAssertion,
    accepted_mention_ids: set[str],
    accepted_event_ids: set[str],
    result: GroundingResult,
    reject_on_normalization_inconsistency: bool,
) -> None:
    # Endpoint existence
    def _endpoint_ok(kind: str, mid: str | None, eid: str | None) -> bool:
        if kind == "mention":
            return bool(mid and mid in accepted_mention_ids)
        return bool(eid and eid in accepted_event_ids)

    if not _endpoint_ok(
        assertion.subject.kind, assertion.subject.mention_id, assertion.subject.local_event_id
    ):
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="invalid_subject_reference",
                message="subject references a rejected or unknown mention/event",
                severity="dependent",
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return
    if not _endpoint_ok(
        assertion.object.kind, assertion.object.mention_id, assertion.object.local_event_id
    ):
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="invalid_object_reference",
                message="object references a rejected or unknown mention/event",
                severity="dependent",
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return

    expected_subj, expected_obj = PREDICATE_ENDPOINT_TYPES[assertion.predicate]
    if assertion.subject.entity_type != expected_subj or assertion.object.entity_type != expected_obj:
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="predicate_endpoint_type_mismatch",
                message=(
                    f"{assertion.predicate} requires {expected_subj}->{expected_obj}, "
                    f"got {assertion.subject.entity_type}->{assertion.object.entity_type}"
                ),
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return

    if assertion.predicate == Predicate.AFFECTS and assertion.subject.kind != "local_event":
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="affects_subject_must_be_event",
                message="AFFECTS subject must be a local_event reference",
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return

    evidence = _align_quotes(
        document.text,
        assertion.evidence_quotes,
        component_kind="assertion",
        component_id=assertion.assertion_id,
        rejected=result.rejected,
        ambiguities=result.ambiguities,
        require_at_least_one=True,
    )
    if not evidence:
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="assertion_rejected_invalid_evidence",
                message="assertion lacks uniquely aligned evidence spans",
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return

    stance_evidence = _align_quotes(
        document.text,
        assertion.stance_evidence_quotes,
        component_kind="assertion",
        component_id=f"{assertion.assertion_id}.stance",
        rejected=result.rejected,
        ambiguities=result.ambiguities,
        require_at_least_one=False,
    )

    try:
        attrs = _coerce_attributes(assertion.predicate, assertion.relationship_attributes)
    except Exception as exc:  # noqa: BLE001
        result.rejected.append(
            RejectedComponent(
                component_kind="assertion",
                component_id=assertion.assertion_id,
                reason_code="invalid_relationship_attributes",
                message=str(exc),
                raw_payload=assertion.model_dump(mode="json"),
            )
        )
        return

    if isinstance(attrs, ProducesAttributes) or (
        assertion.predicate == Predicate.PRODUCES
        and isinstance(assertion.relationship_attributes, (dict, RawProducesAttributes))
    ):
        produces = attrs if isinstance(attrs, ProducesAttributes) else ProducesAttributes()
        check = check_lead_time_consistency(
            lead_time_text=produces.lead_time_text,
            lead_time_days=produces.lead_time_days,
            lead_time_status=produces.lead_time_status,
        )
        result.normalization_checks.append(check)
        if not check.consistent and reject_on_normalization_inconsistency:
            result.rejected.append(
                RejectedComponent(
                    component_kind="assertion",
                    component_id=assertion.assertion_id,
                    reason_code="normalization_inconsistency",
                    message=check.message or "lead_time inconsistency",
                    raw_payload=assertion.model_dump(mode="json"),
                )
            )
            return
        # Record inconsistency but preserve proposed value (do not silently correct)
        attrs = produces

    if assertion.subject.kind == "mention":
        subject_ref: MentionReference | LocalEventReference = MentionReference(
            entity_type=assertion.subject.entity_type,
            mention_id=assertion.subject.mention_id,  # type: ignore[arg-type]
        )
    else:
        subject_ref = LocalEventReference(
            local_event_id=assertion.subject.local_event_id,  # type: ignore[arg-type]
        )

    if assertion.object.kind == "mention":
        object_ref: MentionReference | LocalEventReference = MentionReference(
            entity_type=assertion.object.entity_type,
            mention_id=assertion.object.mention_id,  # type: ignore[arg-type]
        )
    else:
        object_ref = LocalEventReference(
            local_event_id=assertion.object.local_event_id,  # type: ignore[arg-type]
        )

    grounded = Assertion(
        assertion_id=assertion.assertion_id,
        document_id=document.document_id,
        subject_reference=subject_ref,
        predicate=assertion.predicate,
        object_reference=object_ref,
        polarity=assertion.polarity,
        modality=assertion.modality,
        temporal_scope=assertion.temporal_scope,
        source_stance=assertion.source_stance,
        attributed_to=assertion.attributed_to,
        relationship_attributes=attrs,
        evidence_spans=evidence,
        stance_evidence_spans=stance_evidence,
        notes=assertion.notes,
    )
    result.assertions.append(grounded)


def grounded_to_raw(grounding: GroundingResult) -> RawExtraction:
    """Convert grounded components back to raw quote form (for evaluation/replay)."""
    mentions = []
    for m in grounding.mentions:
        mentions.append(
            RawEntityMention(
                mention_id=m.mention_id,
                entity_type=m.entity_type,
                surface_form=m.surface_form,
                evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                    for s in m.evidence_spans
                ],
                extracted_attributes=dict(m.extracted_attributes),
                contextual_references=list(m.contextual_references),
                notes=m.notes,
            )
        )
    events = []
    for e in grounding.events:
        events.append(
            RawIncidentEvent(
                local_event_id=e.local_event_id,
                event_type=e.event_type,
                event_description=e.event_description,
                occurrence_date=e.occurrence_date,
                occurrence_date_text=e.occurrence_date_text,
                reported_status=e.reported_status,
                evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start) for s in e.evidence
                ],
                attribute_notes=dict(e.attribute_notes),
            )
        )
    assertions = []
    for a in grounding.assertions:
        subj = a.subject_reference
        obj = a.object_reference
        if subj.kind == "mention":
            subject = {
                "kind": "mention",
                "entity_type": subj.entity_type,
                "mention_id": subj.mention_id,
            }
        else:
            subject = {
                "kind": "local_event",
                "entity_type": "Incident",
                "local_event_id": subj.local_event_id,
            }
        if obj.kind == "mention":
            object_ = {
                "kind": "mention",
                "entity_type": obj.entity_type,
                "mention_id": obj.mention_id,
            }
        else:
            object_ = {
                "kind": "local_event",
                "entity_type": "Incident",
                "local_event_id": obj.local_event_id,
            }
        assertions.append(
            RawAssertion(
                assertion_id=a.assertion_id,
                subject=subject,  # type: ignore[arg-type]
                predicate=a.predicate,
                object=object_,  # type: ignore[arg-type]
                polarity=a.polarity,
                modality=a.modality,
                temporal_scope=a.temporal_scope,
                source_stance=a.source_stance,
                attributed_to=a.attributed_to,
                relationship_attributes=(
                    a.relationship_attributes.model_dump()
                    if a.relationship_attributes is not None
                    and hasattr(a.relationship_attributes, "model_dump")
                    else a.relationship_attributes
                ),
                evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                    for s in a.evidence_spans
                ],
                stance_evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                    for s in a.stance_evidence_spans
                ],
                notes=a.notes,
            )
        )
    return RawExtraction(
        document_id=grounding.document_id,
        mentions=mentions,
        events=events,
        assertions=assertions,
    )
