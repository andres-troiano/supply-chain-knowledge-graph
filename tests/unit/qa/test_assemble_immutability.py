"""Regression: context assembly must not mutate RetrievalResult inputs."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.qa.assemble import assemble_context
from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.qa.deserialize import (
    retrieval_payload_has_truncated_ids,
    retrieval_result_from_dict,
)
from supply_chain_kg.qa.generate import coerce_provider_answer
from supply_chain_kg.qa.llm_ops import _generated_from_provider
from supply_chain_kg.qa.pipeline import validate_and_render
from supply_chain_kg.qa.replay import replay_case
from supply_chain_kg.retrieval.models import (
    ContextLimits,
    OperationAnswer,
    RetrievedContext,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)
from supply_chain_kg.retrieval.serialize import to_jsonable

_PILOT = REPO_ROOT / "artifacts" / "m5_4_pilot" / "pilot_run" / "pilot_results.json"


def _semantic_agg_result(n_orders: int = 46, *, strategy: str = "semantic_graphrag") -> RetrievalResult:
    order_ids = [f"GORD-{i:04d}" for i in range(1, n_orders + 1)]
    return RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            strategy=strategy,
            question="Which pending orders are exposed to the storm?",
            context=ContextLimits(),
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            found=True,
            payload={
                "strategy": strategy,
                "seeds": [{"entity_id": "DOCINC-A"}, {"entity_id": "DOCINC-B"}],
                "per_seed_results": [{"seed": "DOCINC-A"}, {"seed": "DOCINC-B"}],
                "aggregated_answer": {
                    "operation": "exposed_pending_orders",
                    "distinct_order_count": n_orders,
                    "distinct_order_ids": list(order_ids),
                },
                "candidates": [{"id": "x"}],
                "diagnostics": {"n": 1},
            },
            qualifications=[
                "Exact vector search ≠ exhaustive semantic discovery.",
                "Similarity scores are not calibrated probabilities.",
            ],
        ),
        context=RetrievedContext(),
        coverage=RetrievalCoverage(
            answer_complete_within_scope=True,
            global_semantic_completeness="not_established",
            semantic_seed_recall="unknown",
            supporting_paths_exhaustive=False,
            structural_exposure_only=True,
        ),
    )


def test_assembly_does_not_mutate_nested_aggregated_answer():
    result = _semantic_agg_result(46)
    before = copy.deepcopy(result.to_dict())
    assemble_context(result, config=ContextConfig(max_result_ids_in_context=25))
    after = result.to_dict()
    assert after == before
    agg = result.answer.payload["aggregated_answer"]
    assert len(agg["distinct_order_ids"]) == 46
    assert "distinct_order_ids_truncated" not in agg


def test_semantic_budget_counts_total_included_omitted():
    result = _semantic_agg_result(46)
    ctx, _ = assemble_context(result, config=ContextConfig(max_result_ids_in_context=40))
    counts = ctx.computed_results["counts"]
    assert counts["distinct_order_count"] == 46
    assert counts["result_id_total"] == 46
    assert counts["result_id_in_context"] == 40
    assert counts["result_id_omitted"] == 6
    assert len(ctx.included_result_ids) == 40
    assert len(ctx.omitted_result_ids) == 6
    # Projection payload is bounded; input is not.
    proj = ctx.computed_results["payload"]["aggregated_answer"]
    assert len(proj["distinct_order_ids"]) == 40
    assert proj["distinct_order_ids_truncated"] is True
    assert proj["distinct_order_ids_total"] == 46
    assert len(result.answer.payload["aggregated_answer"]["distinct_order_ids"]) == 46


def test_repeated_assembly_equivalent_and_budgets_independent():
    result = _semantic_agg_result(31)
    cfg_a = ContextConfig(max_result_ids_in_context=25)
    cfg_b = ContextConfig(max_result_ids_in_context=10)
    ctx1, _ = assemble_context(result, config=cfg_a)
    ctx2, _ = assemble_context(result, config=cfg_a)
    assert ctx1.computed_results["counts"] == ctx2.computed_results["counts"]
    assert ctx1.included_result_ids == ctx2.included_result_ids
    ctx3, _ = assemble_context(result, config=cfg_b)
    assert ctx3.computed_results["counts"]["result_id_total"] == 31
    assert ctx3.computed_results["counts"]["result_id_in_context"] == 10
    assert len(result.answer.payload["aggregated_answer"]["distinct_order_ids"]) == 31


def test_serialize_deserialize_preserves_complete_retrieval_result():
    result = _semantic_agg_result(46)
    assemble_context(result, config=ContextConfig(max_result_ids_in_context=20))
    blob = json.loads(json.dumps(to_jsonable(result.to_dict())))
    restored = retrieval_result_from_dict(blob)
    assert len(restored.answer.payload["aggregated_answer"]["distinct_order_ids"]) == 46
    assert not retrieval_payload_has_truncated_ids(restored.answer.payload)
    ctx, _ = assemble_context(restored, config=ContextConfig(max_result_ids_in_context=20))
    assert ctx.computed_results["counts"]["result_id_total"] == 46
    assert ctx.computed_results["counts"]["result_id_omitted"] == 26


def test_structured_order_ids_unchanged_by_assembly():
    order_ids = [f"GORD-{i:04d}" for i in range(1, 51)]
    result = RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.EXPOSED_ORDERS,
            strategy="structured",
            context=ContextLimits(),
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.EXPOSED_ORDERS,
            found=True,
            payload={"distinct_order_count": 50, "order_ids": list(order_ids)},
            qualifications=["Structural exposure only."],
        ),
        context=RetrievedContext(),
        coverage=RetrievalCoverage(structural_exposure_only=True),
    )
    before = copy.deepcopy(result.answer.payload)
    ctx, _ = assemble_context(result, config=ContextConfig(max_result_ids_in_context=15))
    assert result.answer.payload == before
    assert ctx.computed_results["counts"]["result_id_total"] == 50
    assert len(ctx.included_result_ids) == 15


@pytest.mark.parametrize("case_id", ["G05", "M1", "M2"])
def test_historical_pilot_cases_have_truncated_retrieval_payloads(case_id: str):
    if not _PILOT.exists():
        pytest.skip("frozen M5.4 pilot artifacts not present")
    entry = next(e for e in json.loads(_PILOT.read_text()) if e["case_id"] == case_id)
    payload = (entry["qa"]["retrieval_result"]["answer"] or {}).get("payload")
    assert retrieval_payload_has_truncated_ids(payload) is True


@pytest.mark.parametrize("case_id", ["G05", "M1", "M2"])
def test_historical_replay_matches_frozen_validation(case_id: str):
    if not _PILOT.exists():
        pytest.skip("frozen M5.4 pilot artifacts not present")
    entry = next(e for e in json.loads(_PILOT.read_text()) if e["case_id"] == case_id)
    out = replay_case(entry, mode="historical")
    assert out["replayed"] is True
    assert out["generation_replayed"] is True
    assert out["validation_issues_match"] is True
    assert out["fallback_match"] is True
    assert out["rendered_presentation_match"] is True
    assert out["retrieval_payload_truncated"] is True


@pytest.mark.parametrize("case_id", ["G05", "M1", "M2"])
def test_full_pipeline_from_truncated_historical_payload_is_limited(case_id: str):
    if not _PILOT.exists():
        pytest.skip("frozen M5.4 pilot artifacts not present")
    entry = next(e for e in json.loads(_PILOT.read_text()) if e["case_id"] == case_id)
    out = replay_case(entry, mode="full_pipeline")
    assert out["retrieval_payload_truncated"] is True
    assert out["full_pipeline_complete"] is False
    assert out.get("limitation")


def test_corrected_pipeline_replay_stable_on_complete_semantic_fixture():
    """Complete (non-truncated) semantic result → assemble → save → reload → validate."""
    result = _semantic_agg_result(46)
    cfg = ContextConfig(max_result_ids_in_context=40)
    assembled, registry = assemble_context(result, config=cfg)
    assert assembled.computed_results["counts"]["result_id_total"] == 46
    assert assembled.computed_results["counts"]["result_id_omitted"] == 6

    saved = json.loads(json.dumps(to_jsonable(result.to_dict())))
    restored = retrieval_result_from_dict(saved)
    assert len(restored.answer.payload["aggregated_answer"]["distinct_order_ids"]) == 46

    assembled2, registry2 = assemble_context(restored, config=cfg)
    assert assembled2.computed_results["counts"] == assembled.computed_results["counts"]

    # Echo authoritative counts (as a faithful generation would).
    gen = _generated_from_provider(
        coerce_provider_answer(
            {
                "status": "answered_with_qualifications",
                "answer": "There are 46 exposed pending orders.",
                "references": ["R1"],
                "explanation": "Computed from selected seeds.",
                "explanation_references": ["R1"],
                "limitations": list(assembled.mandatory_qualifications),
                "computed_field_echo": [
                    {"key": k, "value": str(v)}
                    for k, v in assembled.computed_results["counts"].items()
                ],
            }
        ),
        source="simulated",
    )
    v1, r1 = validate_and_render(gen, assembled, registry)
    v2, r2 = validate_and_render(gen, assembled2, registry2)
    assert sorted(v1.issues) == sorted(v2.issues)
    assert v1.used_deterministic_fallback == v2.used_deterministic_fallback
    assert r1.presentation == r2.presentation
    assert v1.used_deterministic_fallback is False
