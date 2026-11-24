"""Deterministic evidence span validation and quotation alignment utilities.

Exact quote validation proves that text occurs in the document. It does **not**
prove that the quotation entails an assertion, establish source reliability, or
establish real-world truth.
"""

from __future__ import annotations

from dataclasses import dataclass

from supply_chain_kg.knowledge_extraction.models import EvidenceSpan


@dataclass(frozen=True)
class EvidenceValidationIssue:
    code: str
    message: str


@dataclass(frozen=True)
class EvidenceOccurrence:
    start: int
    end: int
    quote: str


def validate_evidence_against_text(
    text: str, span: EvidenceSpan
) -> list[EvidenceValidationIssue]:
    """Validate that ``text[start:end] == quote`` under Python Unicode slicing."""
    issues: list[EvidenceValidationIssue] = []
    if span.start < 0 or span.end < 0:
        issues.append(
            EvidenceValidationIssue("negative_offset", "evidence offsets must be non-negative")
        )
        return issues
    if span.end < span.start:
        issues.append(
            EvidenceValidationIssue("inverted_range", "evidence end must be >= start")
        )
        return issues
    if span.end > len(text):
        issues.append(
            EvidenceValidationIssue(
                "out_of_range",
                f"evidence end {span.end} exceeds document text length {len(text)}",
            )
        )
        return issues
    slice_text = text[span.start : span.end]
    if slice_text != span.quote:
        issues.append(
            EvidenceValidationIssue(
                "quote_mismatch",
                "document.text[start:end] does not equal evidence quote",
            )
        )
    if span.end - span.start != len(span.quote):
        issues.append(
            EvidenceValidationIssue(
                "length_mismatch",
                "end - start must equal len(quote)",
            )
        )
    return issues


def find_exact_occurrences(text: str, quote: str) -> list[EvidenceOccurrence]:
    """Return all non-overlapping? No — all overlapping-capable exact matches.

    Uses successive ``str.find`` from each start+1 so repeated identical
    substrings are all reported. Empty quotes are rejected.
    """
    if not quote:
        raise ValueError("quote must be non-empty")
    occurrences: list[EvidenceOccurrence] = []
    start = 0
    while True:
        idx = text.find(quote, start)
        if idx < 0:
            break
        end = idx + len(quote)
        occurrences.append(EvidenceOccurrence(start=idx, end=end, quote=quote))
        start = idx + 1
    return occurrences


def align_quote_to_offsets(
    text: str,
    quote: str,
    *,
    expected_start: int | None = None,
) -> EvidenceSpan | list[EvidenceOccurrence]:
    """Recover offsets for an exact quotation.

    - If ``expected_start`` is provided and matches, return that span.
    - If the quotation occurs exactly once, return that span.
    - If it occurs multiple times and no disambiguating start is provided,
      return the candidate list (caller must not silently pick one).
    - If it does not occur, raise ``ValueError``.
    """
    occurrences = find_exact_occurrences(text, quote)
    if not occurrences:
        raise ValueError("quotation does not occur in document text")
    if expected_start is not None:
        for occ in occurrences:
            if occ.start == expected_start:
                return EvidenceSpan(quote=quote, start=occ.start, end=occ.end)
        raise ValueError(
            f"quotation does not occur at expected_start={expected_start}; "
            f"candidates={[o.start for o in occurrences]}"
        )
    if len(occurrences) == 1:
        occ = occurrences[0]
        return EvidenceSpan(quote=quote, start=occ.start, end=occ.end)
    return occurrences


def evidence_structurally_valid(text: str, span: EvidenceSpan) -> bool:
    return not validate_evidence_against_text(text, span)


def make_span(text: str, quote: str, *, occurrence_index: int = 0) -> EvidenceSpan:
    """Build a span for the Nth exact occurrence (0-based). Raises if missing."""
    occurrences = find_exact_occurrences(text, quote)
    if not occurrences:
        raise ValueError(f"quote not found: {quote!r}")
    if occurrence_index < 0 or occurrence_index >= len(occurrences):
        raise ValueError(
            f"occurrence_index {occurrence_index} out of range for {len(occurrences)} matches"
        )
    occ = occurrences[occurrence_index]
    return EvidenceSpan(quote=quote, start=occ.start, end=occ.end)
