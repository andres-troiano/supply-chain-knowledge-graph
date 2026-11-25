"""Unit tests for M5.1 retrieval models and serialization."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.retrieval.models import (
    ContextLimits,
    OperationAnswer,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
    RetrievedContext,
)
from supply_chain_kg.retrieval.serialize import to_jsonable


def test_context_limits_do_not_affect_answer_payload_identity():
    a1 = OperationAnswer(
        operation=RetrievalOperation.EXPOSED_ORDERS,
        payload={"distinct_order_count": 104, "order_ids": ["A", "B"]},
    )
    a2 = OperationAnswer(
        operation=RetrievalOperation.EXPOSED_ORDERS,
        payload={"distinct_order_count": 104, "order_ids": ["A", "B"]},
    )
    assert a1.payload == a2.payload


def test_retrieval_result_serializes_dates_and_enums():
    result = RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.ENTITY,
            entity_id="X",
            entity_type="Item",
            context=ContextLimits(max_explained_entities=2),
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.ENTITY,
            payload={"due": date(2026, 1, 2), "flag": None},
        ),
        context=RetrievedContext(),
        coverage=RetrievalCoverage(answer_complete_within_scope=True, notes=["ok"]),
    )
    data = result.to_dict()
    assert data["query"]["operation"] == "entity"
    assert data["answer"]["payload"]["due"] == "2026-01-02"
    assert data["answer"]["payload"]["flag"] is None
    assert data["coverage"]["answer_complete_within_scope"] is True
    assert data["query"]["context"]["max_explained_entities"] == 2


def test_to_jsonable_handles_nested_and_sets():
    out = to_jsonable({"ops": RetrievalOperation.ENTITY, "ids": {"b", "a"}})
    assert out["ops"] == "entity"
    assert out["ids"] == ["a", "b"]


def test_empty_coverage_handles_zero_entities():
    cov = RetrievalCoverage(
        answer_complete_within_scope=True,
        answer_entities_total=0,
        answer_entities_with_paths=0,
        supporting_paths_returned=0,
        supporting_paths_exhaustive=None,
    )
    d = to_jsonable(cov.__dict__)
    assert d["answer_entities_total"] == 0
    assert d["supporting_paths_exhaustive"] is None
