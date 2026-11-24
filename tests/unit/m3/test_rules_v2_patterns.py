"""Hand-authored tests for Rules-v2 pattern families (not corpus-derived)."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.knowledge_extraction.extractors.rules import (
    RULES_VERSION,
    RULES_V2_VERSION,
    RuleBasedExtractor,
    RuleBasedExtractorV2,
)
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    Modality,
    Polarity,
    Predicate,
)


def _doc(text: str, doc_id: str = "RV2") -> Document:
    return Document(
        document_id=doc_id,
        document_type=DocumentType.INCIDENT_REPORT,
        title="Rules v2 test",
        publication_date=date(2026, 2, 1),
        source_name="unit",
        text=text,
    )


def test_v1_and_v2_versions_distinct() -> None:
    assert RULES_VERSION == "m3.2-rules-1.0.0"
    assert RULES_V2_VERSION == "m3.2-rules-2.0.0"
    assert RuleBasedExtractor().configuration_id == RULES_VERSION
    assert RuleBasedExtractorV2().configuration_id == RULES_V2_VERSION


def test_v2_active_affecting_construction() -> None:
    text = (
        "Northbridge Toledo Plant has reported a flooding event affecting its production lines."
    )
    v1 = RuleBasedExtractor().extract_raw(_doc(text))
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    assert not any(a.predicate == Predicate.AFFECTS for a in v1.assertions)
    assert any(a.predicate == Predicate.AFFECTS for a in v2.assertions)
    assert v2.events


def test_v2_reported_at_facility() -> None:
    text = "A labor stoppage has been reported at Jade Cleveland Plant."
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    assert any(a.predicate == Predicate.AFFECTS for a in v2.assertions)


def test_v2_output_remains_suspended() -> None:
    text = "Output at Horizon Osaka Plant remains suspended after flooding."
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    affects = [a for a in v2.assertions if a.predicate == Predicate.AFFECTS]
    assert affects
    assert affects[0].polarity == Polarity.POSITIVE


def test_v2_modal_may_face_delays() -> None:
    text = "Keystone Stuttgart Plant may face production delays due to port congestion."
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    affects = [a for a in v2.assertions if a.predicate == Predicate.AFFECTS]
    assert affects
    assert affects[0].modality in {Modality.POSSIBLE, Modality.CONDITIONAL}


def test_v2_iso_date_extraction() -> None:
    v2 = RuleBasedExtractorV2().extract_raw(
        _doc("Horizon Osaka Plant has been affected by flooding on 2026-01-16.")
    )
    assert any(e.occurrence_date == date(2026, 1, 16) for e in v2.events)


def test_v2_produces_progressive() -> None:
    text = "Salem Manufacturing Plant is manufacturing Stator Assembly this quarter."
    v1 = RuleBasedExtractor().extract_raw(_doc(text))
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    assert not any(a.predicate == Predicate.PRODUCES for a in v1.assertions)
    assert any(a.predicate == Predicate.PRODUCES for a in v2.assertions)


def test_v2_conditional_if_clause() -> None:
    text = (
        "If river levels rise further, Riverside Depot may be affected by flooding."
    )
    v2 = RuleBasedExtractorV2().extract_raw(_doc(text))
    affects = [a for a in v2.assertions if a.predicate == Predicate.AFFECTS]
    assert affects
    assert affects[0].modality in {Modality.POSSIBLE, Modality.CONDITIONAL}


def test_v1_unchanged_on_classic_pattern() -> None:
    text = "Salem Manufacturing Plant was affected by flooding."
    v1 = RuleBasedExtractor().extract_raw(_doc(text))
    assert any(a.predicate == Predicate.AFFECTS for a in v1.assertions)
