"""Unit tests for the X1 rule-based extractor (hand-authored inputs)."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.knowledge_extraction.extractors.rules import RuleBasedExtractor
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)


def _doc(text: str, doc_id: str = "R1") -> Document:
    return Document(
        document_id=doc_id,
        document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
        title="Rules test",
        publication_date=date(2026, 2, 1),
        source_name="unit",
        text=text,
    )


def _extract(text: str):
    extractor = RuleBasedExtractor()
    doc = _doc(text)
    return extractor.extract_raw(doc), extractor.extract(doc)


def test_positive_operates() -> None:
    text = "Harbor Components LLC operates the Salem Manufacturing Plant in Oregon."
    raw, _ = _extract(text)
    operates = [a for a in raw.assertions if a.predicate == Predicate.OPERATES]
    assert len(operates) >= 1
    a = operates[0]
    assert a.polarity == Polarity.POSITIVE
    assert a.modality == Modality.ASSERTED


def test_positive_produces() -> None:
    text = "Salem Manufacturing Plant manufactures Stator Assembly."
    raw, _ = _extract(text)
    produces = [a for a in raw.assertions if a.predicate == Predicate.PRODUCES]
    assert produces
    assert produces[0].polarity == Polarity.POSITIVE


def test_positive_affects() -> None:
    text = "Heavy rains flooded parts of town. Salem Manufacturing Plant was affected by flooding."
    raw, _ = _extract(text)
    affects = [a for a in raw.assertions if a.predicate == Predicate.AFFECTS]
    assert affects
    assert affects[0].polarity == Polarity.POSITIVE
    assert raw.events


def test_negation_does_not_manufacture() -> None:
    text = "Salem Manufacturing Plant does not manufacture Legacy Coupler."
    raw, _ = _extract(text)
    produces = [a for a in raw.assertions if a.predicate == Predicate.PRODUCES]
    assert any(a.polarity == Polarity.NEGATIVE for a in produces)


def test_passive_manufacture() -> None:
    text = "Stator Assembly is manufactured at Salem Manufacturing Plant."
    raw, _ = _extract(text)
    produces = [a for a in raw.assertions if a.predicate == Predicate.PRODUCES]
    assert produces
    assert produces[0].polarity == Polarity.POSITIVE


def test_possible_and_conditional_affected() -> None:
    text = (
        "If river levels rise further, weather analysts said the "
        "Riverside Depot may be affected by flooding."
    )
    raw, _ = _extract(text)
    affects = [a for a in raw.assertions if a.predicate == Predicate.AFFECTS]
    assert affects
    assert affects[0].modality in {Modality.POSSIBLE, Modality.CONDITIONAL}
    assert affects[0].source_stance == SourceStance.REPORTED


def test_lead_time_two_weeks_normalized() -> None:
    text = (
        "Salem Manufacturing Plant manufactures Stator Assembly. "
        "Production lead time is two weeks for Stator Assembly."
    )
    raw, _ = _extract(text)
    produces = [a for a in raw.assertions if a.predicate == Predicate.PRODUCES]
    assert produces
    attrs = produces[0].relationship_attributes
    assert attrs is not None
    assert getattr(attrs, "lead_time_days", None) == 14
    assert getattr(attrs, "lead_time_status", None) == "stated"


def test_unrelated_text_empty_extraction() -> None:
    text = "The regional weather remained mild with no supply-chain relevance."
    raw, result = _extract(text)
    assert raw.assertions == []
    assert raw.events == []
    assert result.grounded is not None
    assert result.grounded.status == "empty"


def test_rejected_stance_incorrectly_states() -> None:
    text = (
        "A trade directory incorrectly states that Harbor Components LLC "
        "operates the Fresno Depot."
    )
    raw, _ = _extract(text)
    operates = [a for a in raw.assertions if a.predicate == Predicate.OPERATES]
    assert operates
    assert operates[0].source_stance == SourceStance.REJECTED
    assert operates[0].stance_evidence_quotes


def test_historical_discontinued_production() -> None:
    text = (
        "Salem Manufacturing Plant manufactured Legacy Coupler until "
        "production was discontinued in 2022."
    )
    raw, _ = _extract(text)
    produces = [a for a in raw.assertions if a.predicate == Predicate.PRODUCES]
    assert produces
    assert any(a.temporal_scope == TemporalScope.HISTORICAL for a in produces)