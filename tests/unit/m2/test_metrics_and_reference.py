"""Metric calculations and independent reference-graph checks."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    ResolutionBundle,
    ResolutionDecision,
    SourceSystem,
)
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth, IdentityMapping
from supply_chain_kg.evaluation.m1_fixture import build_m1_ground_truth
from supply_chain_kg.evaluation.metrics import (
    evaluate_downstream,
    evaluate_entity_resolution,
    evaluate_graph_reconstruction,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.evaluation.reference_graph import (
    alternative_sources,
    customer_exposure,
    pending_order_exposure,
    single_source_items,
)
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.evaluation.m1_fixture import build_m1_heterogeneous_sources
from tests.fixtures import ground_truth as gt_m1


def test_reference_q4_matches_m1_ground_truth(dataset) -> None:
    orders = pending_order_exposure(dataset, "INC-001")
    assert orders == gt_m1.INC_001_EXPOSED_PENDING_ORDERS


def test_reference_q5_customers(dataset) -> None:
    customers, paths = customer_exposure(dataset, "INC-001")
    assert customers == gt_m1.INC_001_EXPOSED_CUSTOMERS
    assert any(
        p.order_id == "ORD-001" and p.customer_id == "CUS-001" for p in paths
    )


def test_reference_q6_q7(dataset) -> None:
    alts = alternative_sources(dataset, "INC-001")
    assert alts["ITM-002"] == ["FAC-002"]
    assert alts["ITM-001"] == []
    assert set(single_source_items(dataset)) == set(gt_m1.SINGLE_SOURCE_ITEM_IDS)


def test_incorrect_accepted_link_counts_fp_and_fn() -> None:
    gt = EvaluationGroundTruth(
        partition="toy",
        identity_mappings=[
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id="A",
                entity_type=EntityType.SUPPLIER,
                canonical_id="SUP-1",
            )
        ],
        reference_dataset=build_m1_ground_truth().reference_dataset,
        in_scope_relationships=[],
    )
    bundle = ResolutionBundle(
        method=MatchingMethod.EXACT,
        configuration=MatchingConfiguration(
            configuration_id="t", method=MatchingMethod.EXACT
        ),
        decisions=[
            ResolutionDecision(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id="A",
                entity_type=EntityType.SUPPLIER,
                matching_method=MatchingMethod.EXACT,
                decision_status=DecisionStatus.ACCEPTED,
                accepted_canonical_id="SUP-WRONG",
                top_candidate_id="SUP-WRONG",
                top_candidate_score=1.0,
                decision_reason="forced",
                matching_configuration_id="t",
            )
        ],
    )
    metrics = evaluate_entity_resolution(bundle, gt)[0]
    assert metrics.tp == 0
    assert metrics.fp == 1
    assert metrics.fn == 1


def test_no_match_false_acceptance() -> None:
    gt = EvaluationGroundTruth(
        partition="toy",
        identity_mappings=[
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id="X",
                entity_type=EntityType.SUPPLIER,
                canonical_id=None,
                difficulty_labels=["no_match"],
            )
        ],
        reference_dataset=build_m1_ground_truth().reference_dataset,
        in_scope_relationships=[],
    )
    bundle = ResolutionBundle(
        method=MatchingMethod.FUZZY,
        configuration=MatchingConfiguration(
            configuration_id="t", method=MatchingMethod.FUZZY
        ),
        decisions=[
            ResolutionDecision(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id="X",
                entity_type=EntityType.SUPPLIER,
                matching_method=MatchingMethod.FUZZY,
                decision_status=DecisionStatus.ACCEPTED,
                accepted_canonical_id="SUP-1",
                decision_reason="forced",
                matching_configuration_id="t",
            )
        ],
    )
    metrics = evaluate_entity_resolution(bundle, gt)[0]
    assert metrics.no_match_false_accept_rate == 1.0
    assert metrics.fp == 1


def test_oracle_graph_and_downstream_perfect_on_m1_fixture() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    graph = evaluate_graph_reconstruction(reconstructed, gt)
    overall = next(m for m in graph if m.scope == "overall")
    assert overall.precision == 1.0
    assert overall.recall == 1.0
    downstream = evaluate_downstream(reconstructed, gt)
    assert downstream.micro_order_f1 == 1.0
    assert downstream.micro_customer_f1 == 1.0
    assert downstream.incident_availability == 1.0


def test_missing_incident_counts_as_misses() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    bundle = resolve_with_oracle(extract_matching_records(sources), gt)
    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    # Drop all incidents from reconstructed dataset artificially
    reconstructed.dataset.incidents = []
    reconstructed.dataset.incident_facilities = []
    reconstructed.incomplete_incidents = [i.id for i in gt.reference_dataset.incidents]
    downstream = evaluate_downstream(reconstructed, gt)
    assert downstream.incident_availability == 0.0
    assert downstream.micro_order_f1 == 0.0
