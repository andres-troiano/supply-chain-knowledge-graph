"""Focused tests for M6.3 seed-local assembly helpers."""

from __future__ import annotations

from supply_chain_kg.evaluation.m6_seed_local import (
    leakage_report,
    upstream_state,
)
from supply_chain_kg.retrieval.models import (
    OperationAnswer,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
    RetrievedContext,
)
from supply_chain_kg.evaluation.m6_seed_local import assembled_seed_local


def test_upstream_state_copies_captured_c3_fields():
    outcome = {
        "complete_retrieval_result": {
            "answer": {
                "payload": {
                    "interpretation": {"structural_operation": "transitive_dependencies"},
                    "selection": {"status": "selected", "selected_unit_ids": ["entity:Item:EITM-0001"]},
                    "seeds": [{"entity_type": "Item", "entity_id": "EITM-0001"}],
                    "matched_assertions": [],
                    "excluded_claims": [{"assertion_uid": "EDOC078:A1"}],
                }
            }
        }
    }
    state = upstream_state(outcome)
    assert state["seeds"][0]["entity_id"] == "EITM-0001"
    assert state["excluded_claims"][0]["assertion_uid"] == "EDOC078:A1"
    state["seeds"][0]["entity_id"] = "mutated"
    assert outcome["complete_retrieval_result"]["answer"]["payload"]["seeds"][0]["entity_id"] == "EITM-0001"


def test_seed_local_assembly_omits_expansion_aggregates():
    result = RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            strategy="semantic_graphrag",
            question="What are all transitive BOM parents of stainless aluminium billet (EITM-0001) within the full BOM depth?",
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            found=True,
            payload={
                "strategy": "semantic_graphrag",
                "interpretation": {"structural_operation": "transitive_dependencies"},
                "selection": {"status": "selected"},
                "seeds": [{"entity_type": "Item", "entity_id": "EITM-0001"}],
                "matched_assertions": [],
                "excluded_claims": [],
                "aggregated_answer": {
                    "operation": "transitive_dependencies",
                    "seed_local": True,
                    "extended_expansion": False,
                    "local_fact_ids": ["FACT-EITM-0001-EITM-0003-USED_IN"],
                    "note": "Seed-local condition",
                },
            },
        ),
        context=RetrievedContext(),
        coverage=RetrievalCoverage(notes=["seed_local_condition"]),
    )
    assembled, _registry = assembled_seed_local(
        result,
        question=result.query.question or "",
    )
    report = leakage_report(assembled.to_dict(), result.to_dict())
    assert report["ok"] is True
    blob = str(assembled.to_dict())
    assert "distinct_dependent_ids" not in blob
    assert "EITM-0010" not in blob


def test_leakage_report_rejects_full_expansion_payload():
    assembled = {
        "computed_results": {
            "payload": {
                "aggregated_answer": {
                    "seed_local": False,
                    "extended_expansion": True,
                    "distinct_dependent_ids": ["EITM-0010"],
                }
            }
        },
        "supporting_paths": [{"path_length": 3}],
    }
    report = leakage_report(assembled, {"answer": {"payload": assembled["computed_results"]["payload"]}})
    assert report["ok"] is False
    assert "distinct_dependent_ids" in report["forbidden_computed_keys_present"]
    assert report["n_paths_longer_than_one_hop"] == 1
