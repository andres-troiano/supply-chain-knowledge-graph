"""Unit tests for M3.1 document and assertion models."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    DocumentType,
    EntityMention,
    EvidenceSpan,
    ExtractedIncident,
    LocalEventReference,
    MentionEntityType,
    MentionReference,
    Modality,
    Polarity,
    Predicate,
    TemporalScope,
    planned_canonical_incident_id,
)


def _span(quote: str, start: int = 0) -> EvidenceSpan:
    return EvidenceSpan(quote=quote, start=start, end=start + len(quote))


def test_valid_document_and_hash() -> None:
    doc = Document(
        document_id="DOC1",
        document_type=DocumentType.INCIDENT_REPORT,
        title="T",
        publication_date=date(2026, 1, 1),
        source_name="S",
        text="Hello world",
    )
    assert doc.content_hash is not None
    assert len(doc.content_hash) == 64


def test_content_hash_mismatch_rejected() -> None:
    with pytest.raises(ValidationError):
        Document(
            document_id="DOC1",
            document_type=DocumentType.INCIDENT_REPORT,
            title="T",
            publication_date=date(2026, 1, 1),
            source_name="S",
            text="Hello",
            content_hash="0" * 64,
        )


def test_duplicate_local_ids_in_bundle() -> None:
    from supply_chain_kg.evaluation.document_corpus.annotations import (
        AnnotationProvenance,
        DocumentExtractionGold,
    )

    with pytest.raises(ValidationError):
        DocumentExtractionGold(
            document_id="D1",
            mentions=[
                EntityMention(mention_id="M1", entity_type=MentionEntityType.FACILITY, surface_form="A"),
                EntityMention(mention_id="M1", entity_type=MentionEntityType.FACILITY, surface_form="B"),
            ],
            provenance=AnnotationProvenance(
                authoring_method="manual",
                review_status="draft",
            ),
        )


def test_dangling_assertion_reference() -> None:
    from supply_chain_kg.evaluation.document_corpus.annotations import (
        AnnotationProvenance,
        DocumentExtractionGold,
    )

    text = "The plant was affected."
    with pytest.raises(ValidationError):
        DocumentExtractionGold(
            document_id="D1",
            mentions=[],
            events=[
                ExtractedIncident(
                    local_event_id="EV1",
                    event_description="x",
                    evidence=[_span("x")],
                )
            ],
            assertions=[
                Assertion(
                    assertion_id="A1",
                    document_id="D1",
                    subject_reference=LocalEventReference(local_event_id="EV1"),
                    predicate=Predicate.AFFECTS,
                    object_reference=MentionReference(
                        entity_type=MentionEntityType.FACILITY,
                        mention_id="MISSING",
                    ),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[_span(text)],
                )
            ],
            provenance=AnnotationProvenance(
                authoring_method="manual",
                review_status="draft",
            ),
        )


def test_invalid_predicate_endpoints() -> None:
    with pytest.raises(ValidationError):
        Assertion(
            assertion_id="A1",
            document_id="D1",
            subject_reference=MentionReference(
                entity_type=MentionEntityType.FACILITY,
                mention_id="M1",
            ),
            predicate=Predicate.AFFECTS,
            object_reference=MentionReference(
                entity_type=MentionEntityType.ITEM,
                mention_id="M2",
            ),
            polarity=Polarity.POSITIVE,
            modality=Modality.ASSERTED,
            temporal_scope=TemporalScope.HISTORICAL,
            evidence_spans=[_span("quote")],
        )


def test_positive_and_negative_assertions() -> None:
    pos = Assertion(
        assertion_id="A1",
        document_id="D1",
        subject_reference=LocalEventReference(local_event_id="EV1"),
        predicate=Predicate.AFFECTS,
        object_reference=MentionReference(
            entity_type=MentionEntityType.FACILITY, mention_id="M1"
        ),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.HISTORICAL,
        evidence_spans=[_span("affected")],
    )
    neg = pos.model_copy(update={"assertion_id": "A2", "polarity": Polarity.NEGATIVE})
    assert pos.polarity == Polarity.POSITIVE
    assert neg.polarity == Polarity.NEGATIVE


def test_modality_and_temporal_variants() -> None:
    for modality in Modality:
        for temporal in TemporalScope:
            Assertion(
                assertion_id="A1",
                document_id="D1",
                subject_reference=MentionReference(
                    entity_type=MentionEntityType.FACILITY, mention_id="M1"
                ),
                predicate=Predicate.PRODUCES,
                object_reference=MentionReference(
                    entity_type=MentionEntityType.ITEM, mention_id="M2"
                ),
                polarity=Polarity.POSITIVE,
                modality=modality,
                temporal_scope=temporal,
                evidence_spans=[_span("manufactures")],
                relationship_attributes={"lead_time_status": "missing"},
            )


def test_missing_attributes_allowed() -> None:
    a = Assertion(
        assertion_id="A1",
        document_id="D1",
        subject_reference=MentionReference(
            entity_type=MentionEntityType.FACILITY, mention_id="M1"
        ),
        predicate=Predicate.PRODUCES,
        object_reference=MentionReference(
            entity_type=MentionEntityType.ITEM, mention_id="M2"
        ),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        relationship_attributes={"lead_time_status": "missing"},
        evidence_spans=[_span("manufactures")],
    )
    assert a.relationship_attributes.lead_time_status == "missing"


def test_multiple_incidents_model() -> None:
    events = [
        ExtractedIncident(local_event_id="EV1", event_description="one", evidence=[_span("one")]),
        ExtractedIncident(local_event_id="EV2", event_description="two", evidence=[_span("two")]),
    ]
    assert {e.local_event_id for e in events} == {"EV1", "EV2"}


def test_planned_canonical_incident_id() -> None:
    assert planned_canonical_incident_id("FXDOC01", "EV1") == "DOCINC-FXDOC01-EV1"
