"""Build canonical candidate assertions from grounded extractions + resolutions."""

from __future__ import annotations

from datetime import date
from typing import Any

from supply_chain_kg.knowledge_construction.incident_identity import (
    assign_canonical_incident_id,
    check_incident_id_collision,
)
from supply_chain_kg.knowledge_construction.item_linking import (
    ItemCatalogEntry,
    resolve_item,
)
from supply_chain_kg.knowledge_construction.models import (
    ITEM_LINKING_VERSION_1_0_0,
    CanonicalCandidateAssertion,
    EndpointResolution,
    EntityResolutionRecord,
    LocalEntityGroup,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_construction.status_normalize import normalize_incident_status
from supply_chain_kg.knowledge_extraction.incident_type_normalize import normalize_incident_type
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    ExtractedIncident,
    MentionEntityType,
    Predicate,
    ProducesAttributes,
)


def build_candidates_for_document(
    document: Document,
    extraction: ExtractionResult,
    groups: list[LocalEntityGroup],
    resolutions: list[EntityResolutionRecord],
    *,
    item_catalog: list[ItemCatalogEntry],
    existing_incident_ids: set[str],
    oracle_identities: dict[str, tuple[str | None, ResolutionStatus]] | None = None,
    item_linking_version: str = ITEM_LINKING_VERSION_1_0_0,
) -> list[CanonicalCandidateAssertion]:
    if extraction.grounded is None:
        return []
    grounded = extraction.grounded
    mention_to_le = {mid: g.local_entity_id for g in groups for mid in g.mention_ids}
    le_to_res = {r.local_entity_id: r for r in resolutions}
    events_by_id = {e.local_event_id: e for e in grounded.events}
    mentions_by_id = {m.mention_id: m for m in grounded.mentions}

    candidates: list[CanonicalCandidateAssertion] = []
    for assertion in grounded.assertions:
        cand = _build_one(
            document=document,
            extraction=extraction,
            assertion=assertion,
            events_by_id=events_by_id,
            mentions_by_id=mentions_by_id,
            mention_to_le=mention_to_le,
            le_to_res=le_to_res,
            item_catalog=item_catalog,
            existing_incident_ids=existing_incident_ids,
            oracle_identities=oracle_identities,
            item_linking_version=item_linking_version,
        )
        candidates.append(cand)
    return candidates


def _build_one(
    *,
    document: Document,
    extraction: ExtractionResult,
    assertion: Assertion,
    events_by_id: dict[str, ExtractedIncident],
    mentions_by_id: dict,
    mention_to_le: dict[str, str],
    le_to_res: dict[str, EntityResolutionRecord],
    item_catalog: list[ItemCatalogEntry],
    existing_incident_ids: set[str],
    oracle_identities: dict[str, tuple[str | None, ResolutionStatus]] | None,
    item_linking_version: str = ITEM_LINKING_VERSION_1_0_0,
) -> CanonicalCandidateAssertion:
    subject = _resolve_endpoint(
        assertion.subject_reference,
        role="subject",
        events_by_id=events_by_id,
        mentions_by_id=mentions_by_id,
        mention_to_le=mention_to_le,
        le_to_res=le_to_res,
        item_catalog=item_catalog,
        document_id=document.document_id,
        existing_incident_ids=existing_incident_ids,
        oracle_identities=oracle_identities,
        item_linking_version=item_linking_version,
    )
    obj = _resolve_endpoint(
        assertion.object_reference,
        role="object",
        events_by_id=events_by_id,
        mentions_by_id=mentions_by_id,
        mention_to_le=mention_to_le,
        le_to_res=le_to_res,
        item_catalog=item_catalog,
        document_id=document.document_id,
        existing_incident_ids=existing_incident_ids,
        oracle_identities=oracle_identities,
        item_linking_version=item_linking_version,
    )

    rel_attrs: dict[str, Any] = {}
    incident_attrs: dict[str, Any] | None = None
    local_event_id = None

    if assertion.predicate == Predicate.PRODUCES:
        attrs = assertion.relationship_attributes
        if isinstance(attrs, ProducesAttributes):
            rel_attrs = {
                "lead_time_days": attrs.lead_time_days,
                "lead_time_text": attrs.lead_time_text,
                "lead_time_status": attrs.lead_time_status,
                "ceased_as_of": attrs.ceased_as_of,
                "ceased_as_of_precision": attrs.ceased_as_of_precision,
            }
    elif assertion.predicate == Predicate.AFFECTS:
        if assertion.subject_reference.kind == "local_event":
            local_event_id = assertion.subject_reference.local_event_id
            event = events_by_id.get(local_event_id)
            if event is not None:
                type_norm = normalize_incident_type(event.event_type)
                status_norm = normalize_incident_status(event.reported_status)
                incident_attrs = {
                    "type": type_norm.normalized,
                    "type_original": event.event_type,
                    "type_normalization": type_norm.as_dict(),
                    "start_date": (
                        event.occurrence_date.isoformat() if event.occurrence_date else None
                    ),
                    "start_date_text": event.occurrence_date_text,
                    "status": status_norm.normalized,
                    "status_original": event.reported_status,
                    "status_normalization": status_norm.as_dict(),
                    "description": event.event_description,
                }
                # Ensure subject carries assigned incident id
                subject = subject.model_copy(
                    update={
                        "canonical_id": subject.canonical_id
                        or assign_canonical_incident_id(document.document_id, local_event_id),
                        "resolution_status": ResolutionStatus.NEW_INCIDENT,
                    }
                )

    evidence_refs = [
        {"quote": s.quote, "start": s.start, "end": s.end}
        for s in assertion.evidence_spans
    ]
    mention_ids = []
    for ref in (assertion.subject_reference, assertion.object_reference):
        if ref.kind == "mention":
            mention_ids.append(ref.mention_id)

    return CanonicalCandidateAssertion(
        candidate_id=f"{document.document_id}:{assertion.assertion_id}",
        document_id=document.document_id,
        document_content_hash=document.content_hash,
        extraction_configuration_id=extraction.configuration_id,
        assertion_id=assertion.assertion_id,
        predicate=assertion.predicate,
        subject=subject,
        object=obj,
        polarity=assertion.polarity,
        modality=assertion.modality,
        temporal_scope=assertion.temporal_scope,
        source_stance=assertion.source_stance,
        attributed_to=assertion.attributed_to,
        relationship_attributes=rel_attrs,
        incident_attributes=incident_attrs,
        evidence_refs=evidence_refs,
        mention_ids=mention_ids,
        local_event_id=local_event_id,
        publication_date=document.publication_date,
    )


def _resolve_endpoint(
    ref,
    *,
    role: str,
    events_by_id: dict[str, ExtractedIncident],
    mentions_by_id: dict,
    mention_to_le: dict[str, str],
    le_to_res: dict[str, EntityResolutionRecord],
    item_catalog: list[ItemCatalogEntry],
    document_id: str,
    existing_incident_ids: set[str],
    oracle_identities: dict[str, tuple[str | None, ResolutionStatus]] | None,
    item_linking_version: str = ITEM_LINKING_VERSION_1_0_0,
) -> EndpointResolution:
    if ref.kind == "local_event":
        eid = ref.local_event_id
        proposed = assign_canonical_incident_id(document_id, eid)
        collision = check_incident_id_collision(proposed, existing_incident_ids)
        return EndpointResolution(
            role=role,  # type: ignore[arg-type]
            entity_type=MentionEntityType.INCIDENT.value,
            local_ref_kind="local_event",
            local_ref_id=eid,
            resolution_status=ResolutionStatus.NEW_INCIDENT,
            canonical_id=None if collision else proposed,
            reason=collision or "new_document_incident",
            resolver_version="m3.3-incident-id-1.0.0",
        )

    mid = ref.mention_id
    mention = mentions_by_id.get(mid)
    etype = ref.entity_type.value if hasattr(ref.entity_type, "value") else str(ref.entity_type)

    if oracle_identities and mid in oracle_identities:
        cid, status = oracle_identities[mid]
        return EndpointResolution(
            role=role,  # type: ignore[arg-type]
            entity_type=etype,
            local_ref_kind="mention",
            local_ref_id=mid,
            resolution_status=status,
            canonical_id=cid,
            reason="oracle_identity",
            resolver_version="eval-oracle",
        )

    if etype == MentionEntityType.ITEM.value or etype == "Item":
        surface = mention.surface_form if mention else mid
        attrs = dict(mention.extracted_attributes or {}) if mention else {}
        item_res = resolve_item(
            surface_form=surface,
            extracted_attributes=attrs,
            entries=item_catalog,
            linking_version=item_linking_version,
        )
        return EndpointResolution(
            role=role,  # type: ignore[arg-type]
            entity_type="Item",
            local_ref_kind="mention",
            local_ref_id=mid,
            resolution_status=item_res.status,
            canonical_id=item_res.canonical_id,
            candidates=[{"canonical_id": c} for c in item_res.candidates],
            reason=item_res.reason,
            resolver_version=item_res.version,
        )

    le = mention_to_le.get(mid)
    if le and le in le_to_res:
        r = le_to_res[le]
        return EndpointResolution(
            role=role,  # type: ignore[arg-type]
            entity_type=etype,
            local_ref_kind="local_entity",
            local_ref_id=le,
            resolution_status=r.resolution_status,
            canonical_id=r.selected_canonical_id,
            candidates=list(r.candidates),
            score=r.top_score,
            margin=r.score_margin,
            reason=r.decision_reason,
            resolver_version=r.resolver_configuration_id,
        )

    return EndpointResolution(
        role=role,  # type: ignore[arg-type]
        entity_type=etype,
        local_ref_kind="mention",
        local_ref_id=mid,
        resolution_status=ResolutionStatus.UNRESOLVED,
        canonical_id=None,
        reason="no_resolution_record",
    )
