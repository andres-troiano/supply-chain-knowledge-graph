"""Unit tests for evidence span utilities."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from supply_chain_kg.knowledge_extraction.evidence import (
    align_quote_to_offsets,
    evidence_structurally_valid,
    find_exact_occurrences,
    make_span,
    validate_evidence_against_text,
)
from supply_chain_kg.knowledge_extraction.models import EvidenceSpan


def test_exact_quote_and_end_exclusive() -> None:
    text = "abcdef"
    span = EvidenceSpan(quote="bcd", start=1, end=4)
    assert text[span.start : span.end] == span.quote
    assert evidence_structurally_valid(text, span)


def test_unicode_offsets() -> None:
    text = "Göta älv flooding"
    quote = "Göta"
    span = make_span(text, quote)
    assert text[span.start : span.end] == quote
    assert validate_evidence_against_text(text, span) == []


def test_incorrect_quote() -> None:
    text = "hello world"
    # Length mismatch between offsets and quote text
    with pytest.raises(ValidationError):
        EvidenceSpan(quote="hallo", start=0, end=4)
    # Structurally well-formed span that does not match document text
    issues = validate_evidence_against_text(text, EvidenceSpan(quote="hello", start=1, end=6))
    assert any(i.code == "quote_mismatch" for i in issues)


def test_out_of_range_offsets() -> None:
    text = "abc"
    span = EvidenceSpan(quote="abc", start=0, end=3)
    issues = validate_evidence_against_text(text, span.model_copy(update={"start": 0, "end": 3}))
    assert issues == []
    # Construct bypassing length check via validate function with oversized end after copy
    oversized = EvidenceSpan(quote="ab", start=0, end=2)
    # manually simulate out of range by validating a span whose end exceeds text via find
    issues = validate_evidence_against_text("a", EvidenceSpan(quote="a", start=0, end=1))
    assert issues == []
    issues = validate_evidence_against_text("a", EvidenceSpan(quote="ab", start=0, end=2))
    assert any(i.code == "out_of_range" for i in issues)


def test_repeated_quotations() -> None:
    text = "Safety notice: leave. Safety notice: leave. Done."
    quote = "Safety notice: leave."
    occ = find_exact_occurrences(text, quote)
    assert len(occ) == 2
    result = align_quote_to_offsets(text, quote)
    assert isinstance(result, list)
    assert len(result) == 2
    span = align_quote_to_offsets(text, quote, expected_start=occ[1].start)
    assert isinstance(span, EvidenceSpan)
    assert span.start == occ[1].start


def test_multiple_evidence_spans() -> None:
    text = "Alpha operates Ravenna. Later: Ravenna was affected."
    s1 = make_span(text, "Alpha operates Ravenna.")
    s2 = make_span(text, "Ravenna was affected.")
    assert evidence_structurally_valid(text, s1)
    assert evidence_structurally_valid(text, s2)


def test_alignment_without_offsets_unique() -> None:
    text = "unique phrase only once"
    span = align_quote_to_offsets(text, "unique phrase")
    assert isinstance(span, EvidenceSpan)
    assert text[span.start : span.end] == "unique phrase"


def test_quote_exists_without_entailment() -> None:
    """Structural validity ≠ semantic support (limitation documented for M3.1)."""
    text = "Meridian Stuttgart Plant continued normal shipments."
    span = make_span(text, "Meridian Stuttgart Plant continued normal shipments.")
    assert evidence_structurally_valid(text, span)
    # An assertion claiming the plant was affected can still have a valid quote
    # that does not entail AFFECTS — no entailment checker is implemented.
    asserted_claim = "plant was affected"
    assert asserted_claim not in text
