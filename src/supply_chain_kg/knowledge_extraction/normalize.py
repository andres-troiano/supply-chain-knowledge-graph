"""Deterministic attribute normalization helpers for raw extraction grounding."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

_WEEK_RE = re.compile(
    r"\b(?P<num>one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+weeks?\b",
    re.IGNORECASE,
)
_DAY_RE = re.compile(
    r"\b(?P<num>one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+days?\b",
    re.IGNORECASE,
)
_WORD_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


@dataclass(frozen=True)
class NormalizationCheck:
    field: str
    proposed_value: Any
    normalized_value: Any
    consistent: bool
    message: str | None = None


def _parse_number(token: str) -> int | None:
    token = token.lower()
    if token in _WORD_NUMBERS:
        return _WORD_NUMBERS[token]
    if token.isdigit():
        return int(token)
    return None


def normalize_lead_time_days(lead_time_text: str | None) -> int | None:
    """Map explicit lead-time wording to days when deterministic."""
    if not lead_time_text:
        return None
    text = lead_time_text.strip()
    week_match = _WEEK_RE.search(text)
    if week_match:
        n = _parse_number(week_match.group("num"))
        return None if n is None else n * 7
    day_match = _DAY_RE.search(text)
    if day_match:
        return _parse_number(day_match.group("num"))
    if text.isdigit():
        return int(text)
    return None


def parse_explicit_date(text: str | None) -> date | None:
    """Parse a small set of explicit date formats; return None if ambiguous."""
    if not text:
        return None
    cleaned = text.strip()
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def check_lead_time_consistency(
    *,
    lead_time_text: str | None,
    lead_time_days: int | None,
    lead_time_status: str,
) -> NormalizationCheck:
    inferred = normalize_lead_time_days(lead_time_text)
    if lead_time_status == "missing":
        ok = lead_time_days is None
        return NormalizationCheck(
            field="lead_time_days",
            proposed_value=lead_time_days,
            normalized_value=None,
            consistent=ok,
            message=None if ok else "missing status must not set lead_time_days",
        )
    if lead_time_status == "ambiguous":
        ok = lead_time_days is None
        return NormalizationCheck(
            field="lead_time_days",
            proposed_value=lead_time_days,
            normalized_value=None,
            consistent=ok,
            message=None if ok else "ambiguous status must not set lead_time_days",
        )
    # stated
    if lead_time_days is None and inferred is None:
        return NormalizationCheck(
            field="lead_time_days",
            proposed_value=None,
            normalized_value=None,
            consistent=False,
            message="stated lead time lacks a deterministically normalized value",
        )
    if lead_time_days is None and inferred is not None:
        return NormalizationCheck(
            field="lead_time_days",
            proposed_value=None,
            normalized_value=inferred,
            consistent=False,
            message="stated lead time missing lead_time_days; deterministic value available",
        )
    if inferred is not None and lead_time_days != inferred:
        return NormalizationCheck(
            field="lead_time_days",
            proposed_value=lead_time_days,
            normalized_value=inferred,
            consistent=False,
            message="proposed lead_time_days disagrees with deterministic normalization",
        )
    return NormalizationCheck(
        field="lead_time_days",
        proposed_value=lead_time_days,
        normalized_value=inferred if inferred is not None else lead_time_days,
        consistent=True,
    )


def check_occurrence_date_consistency(
    *,
    occurrence_date_text: str | None,
    occurrence_date: date | None,
) -> NormalizationCheck:
    inferred = parse_explicit_date(occurrence_date_text)
    if occurrence_date is None and inferred is None:
        return NormalizationCheck(
            field="occurrence_date",
            proposed_value=None,
            normalized_value=None,
            consistent=True,
            message=None,
        )
    if occurrence_date is None and inferred is not None:
        return NormalizationCheck(
            field="occurrence_date",
            proposed_value=None,
            normalized_value=inferred,
            consistent=False,
            message="date text is deterministically parseable but occurrence_date is missing",
        )
    if inferred is not None and occurrence_date != inferred:
        return NormalizationCheck(
            field="occurrence_date",
            proposed_value=occurrence_date.isoformat() if occurrence_date else None,
            normalized_value=inferred.isoformat(),
            consistent=False,
            message="occurrence_date disagrees with deterministic parse of occurrence_date_text",
        )
    return NormalizationCheck(
        field="occurrence_date",
        proposed_value=occurrence_date.isoformat() if occurrence_date else None,
        normalized_value=inferred.isoformat() if inferred else (
            occurrence_date.isoformat() if occurrence_date else None
        ),
        consistent=True,
    )
