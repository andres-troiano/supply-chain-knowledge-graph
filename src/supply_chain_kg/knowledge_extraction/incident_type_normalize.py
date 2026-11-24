"""Deterministic incident-type normalization to M1 IncidentType vocabulary.

Preserves the original extracted label and records a separate normalized value
when a justified lexical mapping exists. Does not use gold annotations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from supply_chain_kg.models import IncidentType

INCIDENT_TYPE_NORMALIZATION_VERSION = "m3.2-incident-type-norm-1.0.0"

NormalizationStatus = Literal[
    "canonical",
    "mapped",
    "abstain_ambiguous",
    "abstain_unsupported",
    "missing",
]


@dataclass(frozen=True)
class IncidentTypeNormalization:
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
            "version": INCIDENT_TYPE_NORMALIZATION_VERSION,
        }


# Exact M1 canonical values
_CANONICAL = {t.value for t in IncidentType}

# Justified lexical variants → M1 category (conservative).
# Underscores/spaces/hyphens normalized before matching.
_MAPPED: dict[str, tuple[str, str]] = {
    # natural_disaster
    "earthquake": ("natural_disaster", "lex.natural.earthquake"),
    "flood": ("natural_disaster", "lex.natural.flood"),
    "flooding": ("natural_disaster", "lex.natural.flood"),
    "flooding event": ("natural_disaster", "lex.natural.flood"),
    "flooding_event": ("natural_disaster", "lex.natural.flood"),
    "storm": ("natural_disaster", "lex.natural.storm"),
    "storms": ("natural_disaster", "lex.natural.storm"),
    "hurricane": ("natural_disaster", "lex.natural.hurricane"),
    "typhoon": ("natural_disaster", "lex.natural.typhoon"),
    "tsunami": ("natural_disaster", "lex.natural.tsunami"),
    "wildfire": ("natural_disaster", "lex.natural.wildfire"),
    # labor_strike
    "labor stoppage": ("labor_strike", "lex.labor.stoppage"),
    "labor_stoppage": ("labor_strike", "lex.labor.stoppage"),
    "labor disruption": ("labor_strike", "lex.labor.disruption"),
    "labor_disruption": ("labor_strike", "lex.labor.disruption"),
    "labour disruption": ("labor_strike", "lex.labor.disruption"),
    "strike": ("labor_strike", "lex.labor.strike"),
    "labor strike": ("labor_strike", "lex.labor.strike"),
    # quality_issue
    "quality failure": ("quality_issue", "lex.quality.failure"),
    "quality_failure": ("quality_issue", "lex.quality.failure"),
    "quality stoppage": ("quality_issue", "lex.quality.stoppage"),
    "quality_stoppage": ("quality_issue", "lex.quality.stoppage"),
    "quality issue": ("quality_issue", "lex.quality.issue"),
    # outage
    "production outage": ("outage", "lex.outage.production"),
    "production_outage": ("outage", "lex.outage.production"),
    "power outage": ("outage", "lex.outage.power"),
    "power_outage": ("outage", "lex.outage.power"),
    "outage": ("outage", "lex.outage.exact"),
    # Stoppage variants (after CamelCase / underscore key normalization)
    "production stoppage": ("outage", "lex.outage.stoppage"),
}

# Labels that are too generic / ambiguous to force-map
_AMBIGUOUS = {
    "affecting_incident",
    "potential disruption",
    "potential_disruption",
    "confirmed_disruption",
    "operational_disruption",
    "production_disruption",
    "logistics_disruption",
    "logistics bottlenecks",
    "logistics_bottlenecks",
    "port congestion",
    "port_congestion",
    "shipment_suspension",
    "operational_status",
    "operational_recovery",
    "review status",
    "review_status",
    "decommissioning",
    "attribution_verification",
    "force majeure declaration",
    "force_majeure_declaration",
    "disruption",
    "incident",
    "event",
    # Ambiguous between natural_disaster and outage without further context
    "fire",
}


def _normalize_key(value: str) -> str:
    # Split CamelCase / PascalCase before lowercasing (PowerOutage → power outage)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", value.strip())
    text = text.replace("-", " ").replace("_", " ")
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_incident_type(raw: str | None) -> IncidentTypeNormalization:
    """Map an extracted incident type label to an M1 IncidentType when justified."""
    if raw is None or not str(raw).strip():
        return IncidentTypeNormalization(
            original=raw,
            normalized=None,
            status="missing",
            rule_id=None,
            message="no incident type extracted",
        )

    original = str(raw).strip()
    key = _normalize_key(original)
    key_underscore = key.replace(" ", "_")

    if original in _CANONICAL or key in _CANONICAL or key_underscore in _CANONICAL:
        canonical = original if original in _CANONICAL else (
            key if key in _CANONICAL else key_underscore
        )
        return IncidentTypeNormalization(
            original=original,
            normalized=canonical,
            status="canonical",
            rule_id="exact.m1_canonical",
            message="already an M1 IncidentType value",
        )

    if key in _MAPPED:
        mapped, rule = _MAPPED[key]
        return IncidentTypeNormalization(
            original=original,
            normalized=mapped,
            status="mapped",
            rule_id=rule,
            message=f"lexical variant mapped to {mapped}",
        )
    if key_underscore in _MAPPED:
        mapped, rule = _MAPPED[key_underscore]
        return IncidentTypeNormalization(
            original=original,
            normalized=mapped,
            status="mapped",
            rule_id=rule,
            message=f"lexical variant mapped to {mapped}",
        )

    if key in _AMBIGUOUS or key_underscore in _AMBIGUOUS:
        return IncidentTypeNormalization(
            original=original,
            normalized=None,
            status="abstain_ambiguous",
            rule_id="abstain.ambiguous_generic",
            message="label is too generic or ambiguous for forced M1 mapping",
        )

    return IncidentTypeNormalization(
        original=original,
        normalized=None,
        status="abstain_unsupported",
        rule_id="abstain.unsupported",
        message="no justified mapping to M1 IncidentType vocabulary",
    )


def effective_incident_type(raw: str | None) -> str | None:
    """Normalized value when available; otherwise None (do not fall back to raw)."""
    result = normalize_incident_type(raw)
    return result.normalized
