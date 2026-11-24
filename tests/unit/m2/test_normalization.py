"""Unit tests for name normalization and exact/fuzzy matching basics."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    MasterCandidate,
    SourceSystem,
)
from supply_chain_kg.entity_resolution.normalization import normalize_name, strip_accents
from supply_chain_kg.entity_resolution.resolver import ExactMatcher, FuzzyMatcher


def test_case_and_punctuation_normalization() -> None:
    assert normalize_name("Meridian Components GmbH") == normalize_name(
        "meridian components gmbh"
    )
    assert normalize_name("Pacific Precision Parts Inc.") == normalize_name(
        "Pacific Precision Parts Inc"
    )


def test_accents() -> None:
    assert strip_accents("Göteborg") == "Goteborg"
    assert normalize_name("Göteborg Foundry") == normalize_name("Goteborg Foundry")


def test_abbreviations_optional() -> None:
    with_expand = normalize_name("Atlas Elec Works", expand_abbreviations=True)
    assert "electronics" in with_expand or "elec" not in with_expand


def test_exact_match_unique() -> None:
    matcher = ExactMatcher(
        MatchingConfiguration(configuration_id="t", method=MatchingMethod.EXACT)
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PV-1",
        entity_type=EntityType.SUPPLIER,
        name="Meridian Components GmbH",
    )
    candidates = [
        MasterCandidate(
            canonical_id="SUP-001",
            entity_type=EntityType.SUPPLIER,
            name="Meridian Components GmbH",
        ),
        MasterCandidate(
            canonical_id="SUP-002",
            entity_type=EntityType.SUPPLIER,
            name="Pacific Precision Parts Inc.",
        ),
    ]
    decision = matcher.resolve_record(record, candidates)
    assert decision.decision_status.value == "accepted"
    assert decision.accepted_canonical_id == "SUP-001"


def test_exact_ambiguous_multiple() -> None:
    matcher = ExactMatcher(
        MatchingConfiguration(configuration_id="t", method=MatchingMethod.EXACT)
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PV-1",
        entity_type=EntityType.SUPPLIER,
        name="Acme Parts",
    )
    candidates = [
        MasterCandidate(
            canonical_id="SUP-001",
            entity_type=EntityType.SUPPLIER,
            name="Acme Parts GmbH",
        ),
        MasterCandidate(
            canonical_id="SUP-002",
            entity_type=EntityType.SUPPLIER,
            name="Acme Parts Ltd",
        ),
    ]
    decision = matcher.resolve_record(record, candidates)
    assert decision.decision_status.value == "ambiguous"


def test_fuzzy_name_only_ignores_city() -> None:
    matcher = FuzzyMatcher(
        MatchingConfiguration(
            configuration_id="t",
            method=MatchingMethod.FUZZY,
            similarity_function="token_sort_ratio",
            min_score=0.5,
            min_margin=0.0,
        )
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PS-1",
        entity_type=EntityType.FACILITY,
        name="Meridian Stuttgart Plant",
        city="WrongCity",
        country="WrongCountry",
    )
    candidates = [
        MasterCandidate(
            canonical_id="FAC-001",
            entity_type=EntityType.FACILITY,
            name="Meridian Stuttgart Plant",
            city="Stuttgart",
            country="Germany",
        )
    ]
    scores = matcher.score_candidates(record, candidates)
    assert "name" in scores[0].features
    assert "city" not in scores[0].features
