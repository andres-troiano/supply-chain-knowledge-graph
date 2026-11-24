"""Independent regression tests for incident-type normalization."""

from __future__ import annotations

from supply_chain_kg.knowledge_extraction.incident_type_normalize import (
    INCIDENT_TYPE_NORMALIZATION_VERSION,
    normalize_incident_type,
)
from supply_chain_kg.models import IncidentType


def test_normalization_version_stable() -> None:
    assert INCIDENT_TYPE_NORMALIZATION_VERSION.startswith("m3.2-incident-type-norm-")


def test_exact_canonical_values() -> None:
    for value in IncidentType:
        result = normalize_incident_type(value.value)
        assert result.status == "canonical"
        assert result.normalized == value.value
        assert result.original == value.value


def test_valid_lexical_mappings() -> None:
    cases = [
        ("earthquake", "natural_disaster"),
        ("Flood", "natural_disaster"),
        ("flooding", "natural_disaster"),
        ("flooding event", "natural_disaster"),
        ("labor stoppage", "labor_strike"),
        ("labor_disruption", "labor_strike"),
        ("LaborDisruption", "labor_strike"),
        ("quality failure", "quality_issue"),
        ("QualityStoppage", "quality_issue"),
        ("production outage", "outage"),
        ("PowerOutage", "outage"),
        ("production stoppage", "outage"),
    ]
    for raw, expected in cases:
        result = normalize_incident_type(raw)
        assert result.normalized == expected, raw
        assert result.status == "mapped"
        assert result.original == raw
        assert result.rule_id is not None


def test_ambiguous_labels_abstain() -> None:
    for raw in (
        "disruption",
        "potential disruption",
        "operational_disruption",
        "port congestion",
        "force majeure declaration",
        "confirmed_disruption",
        "fire",  # outage vs natural_disaster without further context
    ):
        result = normalize_incident_type(raw)
        assert result.normalized is None, raw
        assert result.status == "abstain_ambiguous"
        assert result.original == raw


def test_unsupported_labels_abstain() -> None:
    result = normalize_incident_type("asteroid impact")
    assert result.normalized is None
    assert result.status == "abstain_unsupported"
    assert result.original == "asteroid impact"


def test_missing_values() -> None:
    for raw in (None, "", "   "):
        result = normalize_incident_type(raw)
        assert result.normalized is None
        assert result.status == "missing"


def test_preserves_raw_value_and_records_audit() -> None:
    result = normalize_incident_type("Earthquake")
    assert result.original == "Earthquake"
    assert result.normalized == "natural_disaster"
    payload = result.as_dict()
    assert payload["original"] == "Earthquake"
    assert payload["normalized"] == "natural_disaster"
    assert payload["version"] == INCIDENT_TYPE_NORMALIZATION_VERSION
    assert payload["rule_id"]


def test_does_not_force_generic_to_outage() -> None:
    result = normalize_incident_type("disruption")
    assert result.normalized is None
    assert result.status == "abstain_ambiguous"
