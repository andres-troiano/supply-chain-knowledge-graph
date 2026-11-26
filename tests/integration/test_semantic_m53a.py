"""M5.3a Semantic GraphRAG integration tests (controlled vectors; no paid calls)."""

from __future__ import annotations

import pytest
from neo4j import Session

from supply_chain_kg.config import Settings
from supply_chain_kg.database import create_driver
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.m5_world.closure import (
    WORLD_ROOT,
    load_provenance_bundle,
    materialize_combined,
)
from supply_chain_kg.retrieval.operations import retrieve_exposed_orders, retrieve_facility_production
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
from supply_chain_kg.semantic.pipeline import make_controlled_queries_for_unit_ids, retrieve_semantic

pytestmark = pytest.mark.integration

WORLD_COMBINED = REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph"


@pytest.fixture(scope="module")
def m50_graph(neo4j_available: Settings):
    """Rematerialize frozen M5.0 once for this module (destructive to test DB only)."""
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


def test_graph_identity(m50_graph: Session) -> None:
    assert m50_graph.run("MATCH (n:Item) RETURN count(n) AS c").single()["c"] == 200
    assert m50_graph.run("MATCH (n:Incident) RETURN count(n) AS c").single()["c"] == 39
    assert m50_graph.run("MATCH (n:ProvAssertion) RETURN count(n) AS c").single()["c"] == 139


def test_single_seed_parity_facility_production(m50_graph: Session, controlled_store) -> None:
    facility_id = "GFAC-000201"
    baseline = retrieve_facility_production(m50_graph, facility_id)
    unit_id = f"entity:Facility:{facility_id}"
    req = SemanticRetrievalRequest(
        question="What does Umbra Hamilton Foundry produce?",
        interpretation=interpret_explicit(
            "What does Umbra Hamilton Foundry produce?",
            structural_operation=StructuralOperation.FACILITY_PRODUCTION,
            requested_seed_type=SeedType.FACILITY,
        ),
        # Controlled ranking + explicit relevance selection (parity on one seed)
        selection_mode=SelectionMode.LLM_RELEVANCE,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, entity_unit_ids=[unit_id]
        ),
        simulated_relevance={"status": "selected", "relevant_unit_ids": [unit_id]},
        include_paths=False,
        include_provenance=False,
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    seeds = result.answer.payload["seeds"]
    assert any(s["entity_id"] == facility_id for s in seeds)
    agg = result.answer.payload["aggregated_answer"]
    assert set(agg["distinct_item_ids"]) == set(baseline.answer.payload["item_ids"])


def test_multi_incident_exposure_union(m50_graph: Session, controlled_store) -> None:
    # Two accepted DOCINC incidents
    ids = ["DOCINC-GDOC013-EV1", "DOCINC-GDOC007-EV1"]
    unit_ids = [f"entity:Incident:{i}" for i in ids]
    baselines = [retrieve_exposed_orders(m50_graph, i, context_limits=None) for i in ids]
    expected = sorted(
        {
            oid
            for b in baselines
            for oid in (b.answer.payload.get("order_ids") or [])
        }
    )
    req = SemanticRetrievalRequest(
        question="Pending orders exposed by storm and Helix interruption incidents",
        interpretation=interpret_explicit(
            "q",
            structural_operation=StructuralOperation.EXPOSED_ORDERS,
            requested_seed_type=SeedType.INCIDENT,
        ),
        selection_mode=SelectionMode.LLM_RELEVANCE,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, entity_unit_ids=unit_ids
        ),
        simulated_relevance={
            "status": "selected",
            "relevant_unit_ids": unit_ids,
        },
        include_paths=True,
        include_provenance=True,
        max_explained_entities=2,
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    assert len(result.answer.payload["seeds"]) == 2
    assert result.answer.payload["aggregated_answer"]["distinct_order_ids"] == expected
    assert result.answer.payload["aggregated_answer"]["distinct_order_count"] == len(expected)
    assert len(result.answer.payload["per_seed_results"]) == 2


def test_non_accepted_claim_no_positive_seed(m50_graph: Session, controlled_store) -> None:
    uid = "assertion:GDOC071:A1"
    req = SemanticRetrievalRequest(
        question="Flood at Solace Dresden?",
        interpretation=interpret_explicit(
            "q",
            structural_operation=StructuralOperation.EXPOSED_ORDERS,
            requested_seed_type=SeedType.INCIDENT,
        ),
        selection_mode=SelectionMode.LLM_RELEVANCE,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, assertion_unit_ids=[uid]
        ),
        simulated_relevance={"status": "selected", "relevant_unit_ids": [uid]},
        include_paths=False,
        include_provenance=False,
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    assert result.answer.payload["seeds"] == []
    assert any(c["assertion_uid"] == "GDOC071:A1" for c in result.answer.payload["excluded_claims"])


def test_negative_produces_claim_retrieval(m50_graph: Session, controlled_store) -> None:
    uid = "assertion:GDOC016:A1"
    req = SemanticRetrievalRequest(
        question="Where is low-noise control board not produced?",
        interpretation=interpret_explicit(
            "q",
            structural_operation=StructuralOperation.CLAIM_RETRIEVAL,
        ),
        selection_mode=SelectionMode.LLM_RELEVANCE,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, assertion_unit_ids=[uid]
        ),
        simulated_relevance={"status": "selected", "relevant_unit_ids": [uid]},
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    assert result.answer.payload["aggregated_answer"].get("claim_retrieval_only") is True
    assert any(a["assertion_uid"] == "GDOC016:A1" for a in result.answer.payload["matched_assertions"])
    assert result.answer.payload["excluded_claims"]


def test_alternative_sources_incident_seed(m50_graph: Session, controlled_store) -> None:
    incident_id = "DOCINC-GDOC013-EV1"
    unit_id = f"entity:Incident:{incident_id}"
    req = SemanticRetrievalRequest(
        question="Alternative sources for items affected by Ember Malmo storm",
        interpretation=interpret_explicit(
            "q",
            structural_operation=StructuralOperation.ALTERNATIVE_SOURCES,
            requested_seed_type=SeedType.INCIDENT,
        ),
        selection_mode=SelectionMode.LLM_RELEVANCE,
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, entity_unit_ids=[unit_id]
        ),
        simulated_relevance={"status": "selected", "relevant_unit_ids": [unit_id]},
        include_paths=False,
        include_provenance=False,
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    assert result.answer.payload["seeds"][0]["entity_id"] == incident_id
    assert result.answer.payload["aggregated_answer"]["operation"] == "alternative_sources"


def test_produces_scope_preserved_in_mapping(controlled_store) -> None:
    from supply_chain_kg.semantic.seed_mapping import map_candidates_to_seeds
    from supply_chain_kg.semantic.models import ScoredCandidate, IndexCollection

    unit = controlled_store.assertions.units_by_id["assertion:GDOC010:A1"]
    cand = ScoredCandidate(
        unit_id=unit.unit_id,
        collection=IndexCollection.ASSERTIONS,
        score=0.99,
        rank=1,
        embedding_text=unit.embedding_text,
        metadata=dict(unit.metadata),
        selected=True,
    )
    m = map_candidates_to_seeds([cand], operation=StructuralOperation.FACILITY_PRODUCTION)
    assert m.seeds[0].matched_fact_ids
    assert "GITM-0018" in str(m.notes) or any("GITM-0018" in n for n in m.notes)


def test_coverage_flags_unknown_semantic_recall(m50_graph: Session, controlled_store) -> None:
    unit_id = "entity:Facility:GFAC-000201"
    req = SemanticRetrievalRequest(
        question="production",
        interpretation=interpret_explicit(
            "q", structural_operation=StructuralOperation.FACILITY_PRODUCTION
        ),
        controlled_query_vectors=make_controlled_queries_for_unit_ids(
            controlled_store, entity_unit_ids=[unit_id]
        ),
        include_paths=False,
        include_provenance=False,
    )
    result = retrieve_semantic(m50_graph, req, store=controlled_store)
    assert result.coverage.vector_search_mode == "exact_cosine"
    assert result.coverage.semantic_seed_recall == "unknown"
    assert result.coverage.global_semantic_completeness == "not_established"
