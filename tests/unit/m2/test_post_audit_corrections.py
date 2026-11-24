"""Regression tests for post-audit M2 corrections."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supply_chain_kg.cli import build_parser, main
from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    MasterCandidate,
    SourceSystem,
)
from supply_chain_kg.entity_resolution.resolver import MultiAttributeMatcher, resolve_entities
from supply_chain_kg.entity_resolution.scoring import weighted_score
from supply_chain_kg.evaluation.error_attribution import attribute_facility_delta
from supply_chain_kg.evaluation.fingerprint import (
    _node_record,
    _rel_record,
    fingerprint_session,
)
from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.integration.adapters import (
    build_master_catalog,
    extract_matching_records,
)
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset


def test_single_feature_can_reach_frozen_threshold() -> None:
    score, available, evidence = weighted_score(
        {"name": 1.0, "country": None, "city": None},
        {"name": 0.7, "country": 0.3, "city": 0.2},
    )
    assert evidence == 1
    assert abs(score - 0.70) < 1e-9
    matcher = MultiAttributeMatcher(
        MatchingConfiguration(
            configuration_id="t",
            method=MatchingMethod.MULTI_ATTRIBUTE,
            min_score=0.70,
            min_margin=0.0,
            min_evidence_features=1,
            weights={"name": 1.0},
        )
    )
    record = MatchingRecord(
        source_system=SourceSystem.PROCUREMENT,
        source_record_id="PV-1",
        entity_type=EntityType.SUPPLIER,
        name="Unique Completely Distinct Legal Name XYZ",
    )
    candidates = [
        MasterCandidate(
            canonical_id="SUP-1",
            entity_type=EntityType.SUPPLIER,
            name="Unique Completely Distinct Legal Name XYZ",
        )
    ]
    decision = matcher.resolve_record(record, candidates)
    assert decision.decision_status.value == "accepted"


def test_policy_only_attribution_for_identical_scores() -> None:
    e3 = {
        "source_system": "procurement",
        "entity_type": "facility",
        "source_record_id": "PS-493566",
        "decision_status": "accepted",
        "accepted_canonical_id": "TFAC-002701",
        "top_candidate_id": "TFAC-002701",
        "top_candidate_score": 0.8978328173374613,
        "score_margin": 0.07701871657754,
    }
    e4 = dict(e3)
    e4["decision_status"] = "ambiguous"
    e4["accepted_canonical_id"] = None
    attributed = attribute_facility_delta(
        e3, e4, true_id="TFAC-002701", e3_min_margin=0.05, e4_min_margin=0.08
    )
    assert attributed["attribution"] == "acceptance_policy"
    assert attributed["outcome"] == "policy_only_lost_correct_accept"


def test_context_score_change_attribution() -> None:
    e3 = {
        "source_system": "procurement",
        "entity_type": "facility",
        "source_record_id": "PS-773265",
        "decision_status": "ambiguous",
        "accepted_canonical_id": None,
        "top_candidate_id": "TFAC-000701",
        "top_candidate_score": 0.81,
        "score_margin": 0.03,
    }
    e4 = {
        **e3,
        "decision_status": "accepted",
        "accepted_canonical_id": "TFAC-000701",
        "top_candidate_score": 0.857,
        "score_margin": 0.27,
    }
    attributed = attribute_facility_delta(
        e3, e4, true_id="TFAC-000701", e3_min_margin=0.05, e4_min_margin=0.08
    )
    assert attributed["attribution"] == "supplier_context_score_change"
    assert attributed["outcome"] == "context_improved_correct_accept"


def test_integrate_fixture_rejects_oracle(capsys) -> None:
    code = main(["integrate-fixture", "--method", "E0"])
    assert code == 1
    err = capsys.readouterr().err
    assert "evaluation-only" in err.lower() or "E0" in err


def test_integrate_fixture_parser_default_not_oracle() -> None:
    parser = build_parser()
    args = parser.parse_args(["integrate-fixture"])
    assert args.method.upper() != "E0"
    assert args.method.upper() == "E1"


def test_ordinary_resolve_entities_cannot_use_oracle_mappings_silently() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    catalog = build_master_catalog(sources.erp)
    records = extract_matching_records(sources)
    cfg = MatchingConfiguration(
        configuration_id="t",
        method=MatchingMethod.EXACT,
    )
    # Passing oracle supplier map must not change ExactMatcher outcomes
    oracle_map = gt.oracle_supplier_predictions()
    without = resolve_entities(records, catalog, cfg)
    with_oracle = resolve_entities(
        records, catalog, cfg, supplier_predictions=oracle_map
    )
    assert [d.model_dump() for d in without.decisions] == [
        d.model_dump() for d in with_oracle.decisions
    ]
    # Normal integration path does not load ground-truth mappings
    assert "evaluation.ground_truth" not in Path(
        __import__("supply_chain_kg.entity_resolution.resolver", fromlist=["x"]).__file__
    ).read_text(encoding="utf-8")


def test_lineage_persisted_in_reconstruction() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    result = reconstruct_canonical_dataset(sources, bundle)
    assert result.lineage
    assert any(e.relationship_type == "PRODUCES" for e in result.lineage)
    assert any(e.relationship_type == "AFFECTS" for e in result.lineage)


def test_fingerprint_helpers_are_order_insensitive_and_property_sensitive() -> None:
    a = _node_record(["Facility"], {"id": "FAC-1", "name": "A", "city": "X"})
    b = _node_record(["Facility"], {"city": "X", "name": "A", "id": "FAC-1"})
    assert a == b
    c = _node_record(["Facility"], {"id": "FAC-1", "name": "A", "city": "Y"})
    assert a != c
    r1 = _rel_record("PRODUCES", ["Facility"], "FAC-1", ["Item"], "ITM-1", {"lead_time_days": 10})
    r2 = _rel_record("PRODUCES", ["Facility"], "FAC-1", ["Item"], "ITM-1", {"lead_time_days": 11})
    assert r1 != r2


def test_candidate_recall_field_documents_exhaustive_ranking() -> None:
    from supply_chain_kg.evaluation import metrics as metrics_mod

    src = Path(metrics_mod.__file__).read_text(encoding="utf-8")
    # Field remains; semantics clarified in docs. Ensure metric module still exposes it.
    assert "candidate_recall_at_1" in src
