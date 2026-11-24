"""Unit tests for raw extraction models, grounding, and provider conversion."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from supply_chain_kg.knowledge_extraction.evidence import make_span
from supply_chain_kg.knowledge_extraction.grounding import (
    ground_raw_extraction,
    grounded_to_raw,
)
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    MentionEntityType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.knowledge_extraction.normalize import check_lead_time_consistency
from supply_chain_kg.knowledge_extraction.provider_schema import (
    ProviderAssertion,
    ProviderEndpoint,
    ProviderEvidenceQuote,
    ProviderExtraction,
    ProviderMention,
    ProviderProducesAttributes,
    provider_to_raw,
)
from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAssertion,
    RawEndpointReference,
    RawEntityMention,
    RawEvidenceQuote,
    RawExtraction,
    RawProducesAttributes,
)


def _doc(text: str, *, document_id: str = "UT01") -> Document:
    return Document(
        document_id=document_id,
        document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
        title="Unit test",
        publication_date=date(2026, 3, 1),
        source_name="tests",
        text=text,
    )


def test_valid_raw_grounding_exact_quotes() -> None:
    text = "Nordic Precision AB operates the Bergen Depot in western Norway."
    doc = _doc(text)
    quote = text
    raw = RawExtraction(
        document_id=doc.document_id,
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.SUPPLIER,
                surface_form="Nordic Precision AB",
                evidence_quotes=[RawEvidenceQuote(quote="Nordic Precision AB")],
            ),
            RawEntityMention(
                mention_id="M2",
                entity_type=MentionEntityType.FACILITY,
                surface_form="Bergen Depot",
                evidence_quotes=[RawEvidenceQuote(quote="Bergen Depot")],
            ),
        ],
        assertions=[
            RawAssertion(
                assertion_id="A1",
                subject=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.SUPPLIER,
                    mention_id="M1",
                ),
                predicate=Predicate.OPERATES,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id="M2",
                ),
                polarity=Polarity.POSITIVE,
                modality=Modality.ASSERTED,
                temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                evidence_quotes=[RawEvidenceQuote(quote=quote)],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert result.status == "success"
    assert len(result.mentions) == 2
    assert len(result.assertions) == 1
    span = result.assertions[0].evidence_spans[0]
    assert doc.text[span.start : span.end] == quote


def test_unicode_offsets_in_grounding() -> None:
    text = "Göta älv flooding disrupted the Göteborg Works last week."
    doc = _doc(text)
    quote = "Göteborg Works"
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.FACILITY,
                surface_form=quote,
                evidence_quotes=[RawEvidenceQuote(quote=quote)],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert len(result.mentions) == 1
    span = result.mentions[0].evidence_spans[0]
    assert text[span.start : span.end] == quote
    assert span.quote == quote


def test_repeated_quotation_ambiguous_no_silent_pick() -> None:
    text = "Alpha cited Beta. Alpha cited Beta. End."
    doc = _doc(text)
    quote = "Alpha cited Beta."
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.SUPPLIER,
                surface_form="Alpha",
                evidence_quotes=[RawEvidenceQuote(quote=quote)],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert any(a.quote == quote for a in result.ambiguities)
    assert any(r.reason_code == "ambiguous_quote_location" for r in result.rejected)
    # Mention kept without uniquely aligned span when surface is ambiguous
    assert len(result.mentions) == 1
    assert result.mentions[0].evidence_spans == []


def test_invalid_quotation_rejected_other_components_preserved() -> None:
    text = "ValidCorp operates Riverside Plant."
    doc = _doc(text)
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.SUPPLIER,
                surface_form="ValidCorp",
                evidence_quotes=[RawEvidenceQuote(quote="ValidCorp")],
            ),
            RawEntityMention(
                mention_id="M2",
                entity_type=MentionEntityType.FACILITY,
                surface_form="Ghost Site",
                evidence_quotes=[RawEvidenceQuote(quote="Ghost Site")],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert any(
        r.component_id == "M2" and r.reason_code == "surface_form_not_found" for r in result.rejected
    )
    assert any(m.mention_id == "M1" for m in result.mentions)
    assert not any(m.mention_id == "M2" for m in result.mentions)


def test_dependent_assertion_rejected_when_mention_missing() -> None:
    text = "Only Supplier X is named here."
    doc = _doc(text)
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.SUPPLIER,
                surface_form="Supplier X",
                evidence_quotes=[RawEvidenceQuote(quote="Supplier X")],
            ),
        ],
        assertions=[
            RawAssertion(
                assertion_id="A1",
                subject=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.SUPPLIER,
                    mention_id="M1",
                ),
                predicate=Predicate.OPERATES,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id="M_MISSING",
                ),
                polarity=Polarity.POSITIVE,
                modality=Modality.ASSERTED,
                temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                evidence_quotes=[RawEvidenceQuote(quote=text)],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert result.assertions == []
    assert any(
        r.component_kind == "assertion"
        and r.reason_code == "invalid_object_reference"
        for r in result.rejected
    )


def test_attribute_normalization_inconsistency_recorded() -> None:
    text = "Mill A manufactures Widget Z with production lead time is two weeks."
    doc = _doc(text)
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.FACILITY,
                surface_form="Mill A",
                evidence_quotes=[RawEvidenceQuote(quote="Mill A")],
            ),
            RawEntityMention(
                mention_id="M2",
                entity_type=MentionEntityType.ITEM,
                surface_form="Widget Z",
                evidence_quotes=[RawEvidenceQuote(quote="Widget Z")],
            ),
        ],
        assertions=[
            RawAssertion(
                assertion_id="A1",
                subject=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id="M1",
                ),
                predicate=Predicate.PRODUCES,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.ITEM,
                    mention_id="M2",
                ),
                polarity=Polarity.POSITIVE,
                modality=Modality.ASSERTED,
                temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                relationship_attributes=RawProducesAttributes(
                    lead_time_text="two weeks",
                    lead_time_days=7,
                    lead_time_status="stated",
                ),
                evidence_quotes=[RawEvidenceQuote(quote=text)],
            ),
        ],
    )
    result = ground_raw_extraction(doc, raw)
    assert len(result.assertions) == 1
    lead_checks = [c for c in result.normalization_checks if c.field == "lead_time_days"]
    assert lead_checks and not lead_checks[0].consistent
    assert check_lead_time_consistency(
        lead_time_text="two weeks",
        lead_time_days=7,
        lead_time_status="stated",
    ).consistent is False


def test_document_id_mismatch_recorded_input_wins() -> None:
    doc = _doc("Short text.", document_id="DOC_A")
    raw = RawExtraction(document_id="DOC_B", mentions=[])
    result = ground_raw_extraction(doc, raw)
    assert result.document_id == "DOC_A"
    assert any(r.reason_code == "document_id_mismatch" for r in result.rejected)


def test_provider_extraction_to_raw_conversion() -> None:
    parsed = ProviderExtraction(
        mentions=[
            ProviderMention(
                mention_id="M1",
                entity_type="Supplier",
                surface_form="Acme Inc.",
                evidence_quotes=[ProviderEvidenceQuote(quote="Acme Inc.")],
            ),
            ProviderMention(
                mention_id="M2",
                entity_type="Facility",
                surface_form="Denver Plant",
                evidence_quotes=[ProviderEvidenceQuote(quote="Denver Plant")],
            ),
        ],
        assertions=[
            ProviderAssertion(
                assertion_id="A1",
                subject=ProviderEndpoint(
                    kind="mention",
                    entity_type="Supplier",
                    mention_id="M1",
                ),
                predicate="OPERATES",
                object=ProviderEndpoint(
                    kind="mention",
                    entity_type="Facility",
                    mention_id="M2",
                ),
                polarity="positive",
                modality="asserted",
                temporal_scope="current_at_publication",
                evidence_quotes=[ProviderEvidenceQuote(quote="Acme Inc. operates Denver Plant.")],
                produces_attributes=None,
            ),
        ],
        extractor_notes="provider test",
    )
    raw = provider_to_raw(parsed, document_id="PRV01")
    assert raw.document_id == "PRV01"
    assert raw.mentions[0].entity_type == MentionEntityType.SUPPLIER
    assert raw.assertions[0].predicate == Predicate.OPERATES


def test_raw_extraction_duplicate_ids_rejected() -> None:
    with pytest.raises(ValidationError):
        RawExtraction(
            mentions=[
                RawEntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.ITEM,
                    surface_form="A",
                ),
                RawEntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.ITEM,
                    surface_form="B",
                ),
            ],
        )


def test_grounded_to_raw_roundtrip_spans() -> None:
    text = "Sigma GmbH operates Munich Hall."
    doc = _doc(text)
    span = make_span(text, "Sigma GmbH operates Munich Hall.")
    raw = RawExtraction(
        mentions=[
            RawEntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.SUPPLIER,
                surface_form="Sigma GmbH",
                evidence_quotes=[RawEvidenceQuote(quote="Sigma GmbH")],
            ),
            RawEntityMention(
                mention_id="M2",
                entity_type=MentionEntityType.FACILITY,
                surface_form="Munich Hall",
                evidence_quotes=[RawEvidenceQuote(quote="Munich Hall")],
            ),
        ],
        assertions=[
            RawAssertion(
                assertion_id="A1",
                subject=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.SUPPLIER,
                    mention_id="M1",
                ),
                predicate=Predicate.OPERATES,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id="M2",
                ),
                polarity=Polarity.POSITIVE,
                modality=Modality.ASSERTED,
                temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                evidence_quotes=[RawEvidenceQuote(quote=span.quote)],
            ),
        ],
    )
    grounded = ground_raw_extraction(doc, raw)
    replay = grounded_to_raw(grounded)
    assert replay.assertions[0].evidence_quotes[0].expected_start is not None