"""Deterministic incident-status normalization to M1 IncidentStatus vocabulary.

Preserves the original extracted status and records a separate normalized value
when a justified lexical mapping exists. Does not use gold annotations.
Facility operational phrasing alone does not establish incident status.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from supply_chain_kg.models import IncidentStatus

INCIDENT_STATUS_NORMALIZATION_VERSION = "m3.3-incident-status-norm-1.0.0"

NormalizationStatus = Literal[
    "canonical",
    "mapped",
    "abstain_ambiguous",
    "abstain_unsupported",
    "missing",
]


@dataclass(frozen=True)
class IncidentStatusNormalization:
    original: str | None
    normalized: str | None
    status: NormalizationStatus
    rule_id: str | None
    message: str

    def as_dict(self) -> dict[str, str | None]:
        return {
            "original": self.original,
            "normalized": self.normalized,
            "status": self.status,
            "rule_id": self.rule_id,
            "message": self.message,
            "version": INCIDENT_STATUS_NORMALIZATION_VERSION,
        }


_CANONICAL = {s.value for s in IncidentStatus}

# Explicit incident-status lexical variants only (conservative).
_MAPPED: dict[str, tuple[str, str]] = {
    "open": ("open", "lex.open.exact"),
    "ongoing": ("open", "lex.open.ongoing"),
    "active": ("open", "lex.open.active"),
    "unresolved": ("open", "lex.open.unresolved"),
    "remains open": ("open", "lex.open.remains"),
    "still open": ("open", "lex.open.still"),
    "incident remains open": ("open", "lex.open.incident_remains"),
    "incident is ongoing": ("open", "lex.open.incident_ongoing"),
    "resolved": ("resolved", "lex.resolved.exact"),
    "fully resolved": ("resolved", "lex.resolved.fully"),
    "incident has been resolved": ("resolved", "lex.resolved.incident"),
    "fully remediated": ("resolved", "lex.resolved.remediated"),
    "remediated": ("resolved", "lex.resolved.remediated"),
    "closed": ("resolved", "lex.resolved.closed"),
    "mitigated": ("mitigated", "lex.mitigated.exact"),
    "incident has been mitigated": ("mitigated", "lex.mitigated.incident"),
}

# Reporting verbs, occurrence verbs, facility ops, reviews — not incident status.
_AMBIGUOUS = {
    "reported",
    "unconfirmed",
    "negated",
    "under review",
    "under_review",
    "struck",
    "confirmed affected",
    "confirmed_affected",
    "asserted",
    "recorded",
    "assessed",
    "declared force majeure",
    "declared_force_majeure",
    "occurred",
    "suspended",
    "offline",
    "halted",
    "partially operational",
    "expected to resume",
    "recovery expected",
}


def _normalize_key(value: str) -> str:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", value.strip())
    text = text.replace("-", " ").replace("_", " ").lower()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_incident_status(raw: str | None) -> IncidentStatusNormalization:
    """Map an extracted status label to an M1 IncidentStatus when justified."""
    if raw is None or not str(raw).strip():
        return IncidentStatusNormalization(
            original=raw,
            normalized=None,
            status="missing",
            rule_id=None,
            message="no incident status extracted",
        )

    original = str(raw).strip()
    key = _normalize_key(original)

    if original in _CANONICAL or key in _CANONICAL:
        canonical = original if original in _CANONICAL else key
        return IncidentStatusNormalization(
            original=original,
            normalized=canonical,
            status="canonical",
            rule_id="exact.m1_canonical",
            message="already an M1 IncidentStatus value",
        )

    if key in _MAPPED:
        mapped, rule = _MAPPED[key]
        return IncidentStatusNormalization(
            original=original,
            normalized=mapped,
            status="mapped",
            rule_id=rule,
            message=f"lexical variant mapped to {mapped}",
        )

    if key in _AMBIGUOUS:
        return IncidentStatusNormalization(
            original=original,
            normalized=None,
            status="abstain_ambiguous",
            rule_id="abstain.ambiguous_or_facility_state",
            message=(
                "label is a reporting verb, occurrence verb, review state, "
                "or facility operational phrasing — not a justified incident status"
            ),
        )

    return IncidentStatusNormalization(
        original=original,
        normalized=None,
        status="abstain_unsupported",
        rule_id="abstain.unsupported",
        message="no justified mapping to M1 IncidentStatus vocabulary",
    )


def effective_incident_status(raw: str | None) -> str | None:
    return normalize_incident_status(raw).normalized
