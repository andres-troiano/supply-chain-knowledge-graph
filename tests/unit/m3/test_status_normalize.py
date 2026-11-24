"""Incident status normalization regression tests."""

from __future__ import annotations

from supply_chain_kg.knowledge_construction.status_normalize import (
    normalize_incident_status,
)
from supply_chain_kg.models import IncidentStatus


def test_canonical_status_values() -> None:
    for s in IncidentStatus:
        r = normalize_incident_status(s.value)
        assert r.status == "canonical"
        assert r.normalized == s.value
        assert r.original == s.value


def test_justified_lexical_equivalents() -> None:
    assert normalize_incident_status("ongoing").normalized == "open"
    assert normalize_incident_status("incident has been resolved").normalized == "resolved"
    assert normalize_incident_status("fully remediated").normalized == "resolved"
    assert normalize_incident_status("mitigated").normalized == "mitigated"


def test_reporting_verbs_abstain() -> None:
    for raw in ("reported", "occurred", "struck", "recorded", "asserted"):
        r = normalize_incident_status(raw)
        assert r.normalized is None
        assert r.status == "abstain_ambiguous"
        assert r.original == raw


def test_facility_state_not_incident_status() -> None:
    for raw in ("suspended", "offline", "partially operational", "expected to resume"):
        r = normalize_incident_status(raw)
        assert r.normalized is None


def test_under_review_abstains() -> None:
    r = normalize_incident_status("under review")
    assert r.normalized is None


def test_missing_and_unsupported() -> None:
    assert normalize_incident_status(None).status == "missing"
    assert normalize_incident_status("mysterious").status == "abstain_unsupported"
