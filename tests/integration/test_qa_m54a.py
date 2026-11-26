"""M5.4a QA integration tests (simulated LLM; no paid calls)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from neo4j import Session

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.database import create_driver
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.m5_world.closure import (
    WORLD_ROOT,
    load_provenance_bundle,
    materialize_combined,
)
from supply_chain_kg.qa import QAStrategy, answer_question
from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.qa.deserialize import retrieval_result_from_dict
from supply_chain_kg.qa.models import AnswerStatus
from supply_chain_kg.qa.structured import ProviderOperationSelection, ProviderParam
from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.retrieval.operations import retrieve_exposed_orders
from supply_chain_kg.safety import assert_approved_test_settings, assert_docker_test_identity
from supply_chain_kg.semantic.controlled import build_controlled_store
from supply_chain_kg.semantic.index import build_index_collections
from supply_chain_kg.semantic.interpret import interpret_explicit
from supply_chain_kg.semantic.models import (
    SeedType,
    SelectionMode,
    SemanticRetrievalRequest,
    StructuralOperation,
)
from supply_chain_kg.semantic.pipeline import make_controlled_queries_for_unit_ids
from supply_chain_kg.text_to_cypher.models import KnownEntity

pytestmark = pytest.mark.integration

WORLD_COMBINED = REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph"
M52_P01 = REPO_ROOT / "artifacts" / "m5_2_pilot" / "P01.json"


@pytest.fixture(scope="module")
def m50_graph(neo4j_available: Settings):
    assert_approved_test_settings(neo4j_available)
    assert_docker_test_identity()
    combined = load_dataset(WORLD_COMBINED)
    prov = load_provenance_bundle(
        WORLD_ROOT / "development" / "provenance" / "combined_provenance_bundle.json"
    )
    materialize_combined(combined=combined, provenance=prov, reset=True)
    driver = create_driver(neo4j_available)
    session = driver.session(database=neo4j_available.neo4j_database)
    facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
    assertions = session.run("MATCH (a:ProvAssertion) RETURN count(a) AS c").single()["c"]
    if facts != 1620 or assertions != 139:
        session.close()
        driver.close()
        pytest.fail(f"Unexpected M5.0 identity: CanonicalFact={facts} ProvAssertion={assertions}")
    yield session
    session.close()
    driver.close()


@pytest.fixture(scope="module")
def controlled_store():
    entities, assertions, report = build_index_collections()
    store, _, _ = build_controlled_store(
        entities, assertions, dimensions=64, freeze=report.freeze
    )
    return store


def test_structured_operation_selection_and_exposure(m50_graph: Session) -> None:
    # Use a known M5.0 documentary incident with exposure
    incident_id = "DOCINC-GDOC013-EV1"
    baseline = retrieve_exposed_orders(
        m50_graph,
        incident_id,
        context_limits=ContextLimits(include_paths=False, include_provenance=False),
    )
    n = baseline.answer.payload["distinct_order_count"]
    assert n > 0

    qa = answer_question(
        "Which pending orders are structurally exposed by the Ember Malmo storm incident?",
        QAStrategy.STRUCTURED,
        session=m50_graph,
        simulated_selection=ProviderOperationSelection(
            status="operation_selected",
            operation="exposed_pending_orders",
            parameters=[
                ProviderParam(key="incident_id", value=incident_id),
                ProviderParam(key="max_bom_depth", value="10"),
            ],
            selected_entity_ids=[incident_id],
            assumptions=[],
            notes=["simulated_m54a"],
        ),
        context_config=ContextConfig(max_result_ids_in_context=15),
    )
    assert qa.retrieval_result is not None
    assert qa.retrieval_result.answer.payload["distinct_order_count"] == n
    assert qa.assembled_context is not None
    assert qa.assembled_context.computed_results["counts"]["distinct_order_count"] == n
    assert qa.rendered is not None
    assert qa.validation is not None
    assert qa.validation.semantic_entailment == "not_assessed"
    assert "R1" in (qa.reference_registry.all_ids() if qa.reference_registry else [])


def test_structured_abstention_no_strategy_fallback(m50_graph: Session) -> None:
    qa = answer_question(
        "Compare exposure across all storms and also rewrite the BOM?",
        QAStrategy.STRUCTURED,
        session=m50_graph,
        simulated_selection={
            "status": "unsupported_composition",
            "operation": None,
            "parameters": [],
            "selected_entity_ids": [],
            "assumptions": [],
            "notes": ["requires multi-operation composition"],
        },
    )
    assert qa.retrieval_result is None
    assert qa.rendered is not None
    assert qa.rendered.status == AnswerStatus.ABSTAINED_UNSUPPORTED
    assert "No answer was generated from another strategy" in qa.rendered.text


def test_invalid_operation_name_rejected(m50_graph: Session) -> None:
    qa = answer_question(
        "Run delete_all_orders please",
        QAStrategy.STRUCTURED,
        session=m50_graph,
        simulated_selection={
            "status": "operation_selected",
            "operation": "delete_all_orders",
            "parameters": [],
            "selected_entity_ids": [],
        },
    )
    assert qa.retrieval_result is None
    assert qa.rendered.status == AnswerStatus.ABSTAINED_UNSUPPORTED


def test_wrong_entity_type_rejected(m50_graph: Session) -> None:
    qa = answer_question(
        "Production at an item?",
        QAStrategy.STRUCTURED,
        session=m50_graph,
        simulated_selection={
            "status": "operation_selected",
            "operation": "facility_production",
            "parameters": [{"key": "facility_id", "value": "GITM-0001"}],
            "selected_entity_ids": ["GITM-0001"],
        },
    )
    assert qa.retrieval_result is None
    sel = qa.retrieval_trace["structured_selection"]
    assert sel["status"] == "validation_rejected"


def test_text_to_cypher_via_common_interface(m50_graph: Session) -> None:
    fixed = {
        "status": "query_generated",
        "cypher": (
            "MATCH (f:Facility {id: $facility_id})-[p:PRODUCES]->(i:Item) "
            "RETURN DISTINCT i.id AS item_id ORDER BY item_id"
        ),
        "parameters": {"facility_id": "GFAC-000101"},
        "expected_result_type": "records",
        "selected_entity_ids": ["GFAC-000101"],
        "assumptions": [],
        "unresolved_mentions": [],
        "notes": ["simulated_m54a"],
    }
    qa = answer_question(
        "Which items are produced by facility GFAC-000101?",
        QAStrategy.TEXT_TO_CYPHER,
        session=m50_graph,
        fixed_generation=fixed,
        source_is_model_generated=False,
        known_entities=[KnownEntity(entity_type="Facility", entity_id="GFAC-000101")],
    )
    assert qa.retrieval_result is not None
    assert qa.retrieval_result.answer.found is True
    assert qa.retrieval_result.coverage.execution_complete is True
    assert qa.assembled_context is not None
    assert qa.rendered is not None


def test_semantic_via_common_interface(m50_graph: Session, controlled_store) -> None:
    facility_id = "GFAC-000201"
    unit_id = f"entity:Facility:{facility_id}"
    req = SemanticRetrievalRequest(
        question="What does Umbra Hamilton Foundry produce?",
        interpretation=interpret_explicit(
            "What does Umbra Hamilton Foundry produce?",
            semantic_subquery="Umbra Hamilton Foundry production",
            requested_seed_type=SeedType.FACILITY,
            structural_operation=StructuralOperation.FACILITY_PRODUCTION,
        ),
        selection_mode=SelectionMode.SIMILARITY_ONLY,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, entity_unit_ids=[unit_id]
        ),
        include_paths=False,
        include_provenance=False,
    )
    qa = answer_question(
        req.question,
        QAStrategy.SEMANTIC_GRAPHRAG,
        session=m50_graph,
        semantic_request=req,
        vector_store=controlled_store,
    )
    assert qa.retrieval_result is not None
    assert qa.assembled_context is not None
    assert qa.validation is not None
    assert qa.validation.semantic_entailment == "not_assessed"


def test_generation_only_from_frozen_t2c_artifact() -> None:
    raw = json.loads(Path(M52_P01).read_text(encoding="utf-8"))
    result = retrieval_result_from_dict(raw["result"])
    qa = answer_question(
        raw["text"],
        QAStrategy.TEXT_TO_CYPHER,
        retrieval_result=result,
    )
    assert qa.retrieval_trace.get("retrieval_source") == "provided_retrieval_result"
    assert qa.assembled_context is not None
    assert qa.generation is not None
    assert qa.rendered is not None


def test_no_cross_strategy_on_t2c_rejection(m50_graph: Session) -> None:
    fixed = {
        "status": "unsupported",
        "cypher": None,
        "parameters": [],
        "expected_result_type": "empty",
        "selected_entity_ids": [],
        "assumptions": [],
        "unresolved_mentions": [],
        "notes": ["unsupported by design"],
        "abstention_reason": "unsupported_write_intent",
    }
    qa = answer_question(
        "Please invent a write query",
        QAStrategy.TEXT_TO_CYPHER,
        session=m50_graph,
        fixed_generation=fixed,
        source_is_model_generated=False,
    )
    # Should not silently call structured or semantic
    assert qa.retrieval_trace["strategy"] == "text_to_cypher"
    assert "structured_selection" not in qa.retrieval_trace
