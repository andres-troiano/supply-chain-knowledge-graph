"""Decision policy, multi-attribute, and relationship-aware matching tests."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    MasterCandidate,
    SourceSystem,
)
from supply_chain_kg.entity_resolution.resolver import (
    MultiAttributeMatcher,
    RelationshipAwareMatcher,
    resolve_entities,
)
from supply_chain_kg.entity_resolution.scoring import weighted_score


def test_missing_attributes_not_contradictions() -> None:
    features = {"name": 0.9, "country": None, "city": None}
    score, available, evidence = weighted_score(
        features, {"name": 0.7, "country": 0.3, "city": 0.2}
    )
    assert "name" in available
    assert "country" not in available
    assert evidence == 1
    assert score > 0


def test_contradictory_country_penalizes() -> None:
    features = {"name": 0.95, "country": 0.0}
    score, _, _ = weighted_score(features, {"name": 0.7, "country": 0.3})
    score_ok, _, _ = weighted_score(
        {"name": 0.95, "country": 1.0}, {"name": 0.7, "country": 0.3}
    )
    assert score < score_ok


def test_tied_scores_are_ambiguous() -> None:
    matcher = MultiAttributeMatcher(
        MatchingConfiguration(
            configuration_id="t",
            method=MatchingMethod.MULTI_ATTRIBUTE,
            min_score=0.1,
            min_margin=0.0,
            weights={"name": 1.0},
        )
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PV-1",
        entity_type=EntityType.SUPPLIER,
        name="Twin Corp",
    )
    candidates = [
        MasterCandidate(
            canonical_id="SUP-A", entity_type=EntityType.SUPPLIER, name="Twin Corp"
        ),
        MasterCandidate(
            canonical_id="SUP-B", entity_type=EntityType.SUPPLIER, name="Twin Corp"
        ),
    ]
    decision = matcher.resolve_record(record, candidates)
    assert decision.decision_status.value == "ambiguous"
    assert decision.decision_reason == "tied_top_scores"


def test_no_match_not_forced() -> None:
    matcher = MultiAttributeMatcher(
        MatchingConfiguration(
            configuration_id="t",
            method=MatchingMethod.MULTI_ATTRIBUTE,
            min_score=0.99,
            min_margin=0.05,
            weights={"name": 1.0},
        )
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PV-x",
        entity_type=EntityType.SUPPLIER,
        name="Completely Unrelated Entity ZZ",
    )
    candidates = [
        MasterCandidate(
            canonical_id="SUP-001",
            entity_type=EntityType.SUPPLIER,
            name="Meridian Components GmbH",
        )
    ]
    decision = matcher.resolve_record(record, candidates)
    assert decision.decision_status.value == "unresolved"


def test_relationship_context_soft_not_hard_filter() -> None:
    matcher = RelationshipAwareMatcher(
        MatchingConfiguration(
            configuration_id="t",
            method=MatchingMethod.RELATIONSHIP_AWARE,
            min_score=0.2,
            min_margin=0.0,
            weights={"name": 1.0},
        )
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PS-1",
        entity_type=EntityType.FACILITY,
        name="Meridian Stuttgart Plant",
        associated_supplier_source_id="PV-1",
        associated_supplier_source_system=SourceSystem.PROCUREMENT,
    )
    candidates = [
        MasterCandidate(
            canonical_id="FAC-001",
            entity_type=EntityType.FACILITY,
            name="Meridian Stuttgart Plant",
            operator_supplier_id="SUP-001",
        ),
        MasterCandidate(
            canonical_id="FAC-999",
            entity_type=EntityType.FACILITY,
            name="Other Plant",
            operator_supplier_id="SUP-WRONG",
        ),
    ]
    # Wrong supplier prediction should not make correct facility score zero
    scores = matcher.score_candidates(
        record,
        candidates,
        supplier_predictions={("procurement", "PV-1"): "SUP-WRONG"},
    )
    by_id = {s.canonical_id: s for s in scores}
    assert by_id["FAC-001"].score > 0.5
    assert by_id["FAC-001"].features.get("supplier_context") == 0.0


def test_e4_uses_predicted_supplier_mappings() -> None:
    cfg = MatchingConfiguration(
        configuration_id="t",
        method=MatchingMethod.RELATIONSHIP_AWARE,
        min_score=0.5,
        min_margin=0.01,
        weights={"name": 1.0},
    )
    records = [
        MatchingRecord(
            source_system=SourceSystem.PROCUREMENT,
            source_record_id="PV-1",
            entity_type=EntityType.SUPPLIER,
            name="Meridian Components GmbH",
        ),
        MatchingRecord(
            source_system=SourceSystem.PROCUREMENT,
            source_record_id="PS-1",
            entity_type=EntityType.FACILITY,
            name="Alpha Plant",
            city="Stuttgart",
            associated_supplier_source_id="PV-1",
            associated_supplier_source_system=SourceSystem.PROCUREMENT,
        ),
    ]
    catalog = [
        MasterCandidate(
            canonical_id="SUP-001",
            entity_type=EntityType.SUPPLIER,
            name="Meridian Components GmbH",
        ),
        MasterCandidate(
            canonical_id="FAC-A",
            entity_type=EntityType.FACILITY,
            name="Alpha Plant",
            city="Stuttgart",
            operator_supplier_id="SUP-001",
        ),
        MasterCandidate(
            canonical_id="FAC-B",
            entity_type=EntityType.FACILITY,
            name="Alpha Plant",
            city="Stuttgart",
            operator_supplier_id="SUP-002",
        ),
    ]
    bundle = resolve_entities(records, catalog, cfg)
    fac = next(d for d in bundle.decisions if d.source_record_id == "PS-1")
    assert fac.accepted_canonical_id == "FAC-A"
