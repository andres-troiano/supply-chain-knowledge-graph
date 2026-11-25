"""M5.2 Text-to-Cypher integration tests (offline; no paid LLM calls)."""

from __future__ import annotations

import pytest
from neo4j import Session

from supply_chain_kg import queries
from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.text_to_cypher import (
    ExecutionLimits,
    KnownEntity,
    retrieve_entity_candidates,
    retrieve_text_to_cypher,
    validate_cypher,
)
from supply_chain_kg.text_to_cypher.config import TextToCypherConfig
from supply_chain_kg.text_to_cypher.execute import execute_validated_query
from supply_chain_kg.text_to_cypher.explain import explain_readonly
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import ValidationOutcome
from supply_chain_kg.text_to_cypher.validate import validate_cypher as vc
from tests.fixtures import ground_truth as gt

pytestmark = pytest.mark.integration

LIMITS = ExecutionLimits(allow_live_generated_execution=False)


def _run_fixed(session: Session, question: str, generation: dict, **kwargs):
    return retrieve_text_to_cypher(
        session,
        question,
        fixed_generation=generation,
        source_is_model_generated=False,
        execution_limits=kwargs.get("execution_limits", LIMITS),
        context_limits=kwargs.get(
            "context_limits", ContextLimits(include_provenance=False, include_paths=False)
        ),
        known_entities=kwargs.get("known_entities"),
    )


def test_entity_candidates_exact_id(neo4j_session: Session) -> None:
    cands = retrieve_entity_candidates(neo4j_session, "Tell me about FAC-001")
    assert any(c.entity_id == "FAC-001" and c.match_method == "exact_id" for c in cands)


def test_q1_equivalent_hand_authored(neo4j_session: Session) -> None:
    result = _run_fixed(
        neo4j_session,
        "Which items are produced by facility FAC-001?",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (f:Facility {id: $facility_id})-[r:PRODUCES]->(i:Item) "
                "RETURN i.id AS item_id ORDER BY item_id"
            ),
            "parameters": {"facility_id": "FAC-001"},
            "expected_result_type": "records",
        },
        known_entities=[KnownEntity(entity_type="Facility", entity_id="FAC-001")],
    )
    assert result.coverage.execution_outcome == "success"
    ids = [r["item_id"] for r in result.answer.payload["rows"]]
    assert ids == gt.FAC_001_PRODUCED_ITEMS
    domain = queries.facility_production(neo4j_session, "FAC-001")
    assert ids == [i["item_id"] for i in domain["items"]]
    assert result.coverage.semantic_correctness == "not_assessed"


def test_q4_distinct_aggregation(neo4j_session: Session) -> None:
    result = _run_fixed(
        neo4j_session,
        "How many distinct pending orders are exposed to INC-001?",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(:Facility)"
                "-[:PRODUCES]->(affected:Item)-[:USED_IN*0..10]->(ordered:Item)"
                "-[:REQUIRED_BY]->(o:Order {status: 'pending'}) "
                "RETURN count(DISTINCT o.id) AS distinct_order_count"
            ),
            "parameters": {"incident_id": "INC-001"},
            "expected_result_type": "aggregation",
        },
    )
    assert result.answer.payload["rows"][0]["distinct_order_count"] == len(
        gt.INC_001_EXPOSED_PENDING_ORDERS
    )


def test_compositional_suppliers_low_lead_time(neo4j_session: Session) -> None:
    """Beyond Q1–Q7: suppliers operating facilities with known lead_time_days < 10."""
    result = _run_fixed(
        neo4j_session,
        "Which suppliers operate facilities producing items with known lead times under 10 days?",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (s:Supplier)-[:OPERATES]->(f:Facility)-[p:PRODUCES]->(i:Item) "
                "WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < $max_lead "
                "RETURN DISTINCT s.id AS supplier_id ORDER BY supplier_id"
            ),
            "parameters": {"max_lead": 10},
            "expected_result_type": "records",
        },
    )
    assert result.coverage.execution_outcome == "success"
    # Independent expected via domain graph scan
    expected = neo4j_session.run(
        """
        MATCH (s:Supplier)-[:OPERATES]->(:Facility)-[p:PRODUCES]->(:Item)
        WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < 10
        RETURN DISTINCT s.id AS supplier_id ORDER BY supplier_id
        """
    )
    exp_ids = [r["supplier_id"] for r in expected]
    got = [r["supplier_id"] for r in result.answer.payload["rows"]]
    assert got == exp_ids
    assert result.coverage.supporting_fact_coverage in {"not_applicable", "not_established"}


def test_compositional_facilities_multi_downstream(neo4j_session: Session) -> None:
    result = _run_fixed(
        neo4j_session,
        "Which facilities produce components used by several downstream products?",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (f:Facility)-[:PRODUCES]->(c:Item)-[:USED_IN]->(parent:Item) "
                "WITH f, c, count(DISTINCT parent) AS n_parents "
                "WHERE n_parents >= 2 "
                "RETURN f.id AS facility_id, c.id AS component_id, n_parents "
                "ORDER BY facility_id, component_id"
            ),
            "parameters": {},
            "expected_result_type": "records",
        },
    )
    assert result.coverage.validation_outcome == "accepted"
    assert result.coverage.execution_outcome in {"success", "empty"}


def test_empty_result(neo4j_session: Session) -> None:
    result = _run_fixed(
        neo4j_session,
        "Items produced by missing facility",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (f:Facility {id: $facility_id})-[:PRODUCES]->(i:Item) "
                "RETURN i.id AS item_id"
            ),
            "parameters": {"facility_id": "FAC-MISSING"},
        },
    )
    assert result.coverage.execution_outcome == "empty"
    assert result.answer.payload["row_count"] == 0


def test_unsupported_and_ambiguous_abstention(neo4j_session: Session) -> None:
    unsupported = _run_fixed(
        neo4j_session,
        "Will ORD-001 actually be delayed?",
        {
            "status": "unsupported",
            "cypher": None,
            "parameters": {},
            "abstention_reason": "Operational delay prediction unsupported",
        },
    )
    assert unsupported.answer.found is False
    assert unsupported.coverage.execution_outcome == "not_executed"

    ambiguous = _run_fixed(
        neo4j_session,
        "What does the Manchester plant produce?",
        {
            "status": "ambiguous",
            "cypher": None,
            "parameters": {},
            "unresolved_mentions": ["Manchester plant"],
            "abstention_reason": "Multiple facilities may match",
        },
    )
    assert ambiguous.query.generation_status == "ambiguous"


def test_security_rejects_before_execution(neo4j_session: Session) -> None:
    bad = [
        "CREATE (n:Item {id:'x'}) RETURN n",
        "MATCH (n:Item) SET n.name='hack' RETURN n",
        "MATCH (n:CanonicalFact) RETURN n.fact_id AS id",
        "MATCH (n:Item)-[:USED_IN*]->(m:Item) RETURN m",
        "CALL dbms.listConfig() YIELD name RETURN name",
    ]
    for cypher in bad:
        report = validate_cypher(cypher, {}, LIMITS)
        assert report.outcome is not ValidationOutcome.ACCEPTED
        # Ensure we do not execute
        if report.outcome is ValidationOutcome.ACCEPTED:
            pytest.fail("should not accept")
        exe = execute_validated_query(
            neo4j_session, cypher, {}, LIMITS, report, source_is_model_generated=False
        )
        assert exe.outcome.value == "not_executed"


def test_explain_readonly_accepts_match(neo4j_session: Session) -> None:
    cypher = "MATCH (f:Facility {id: $id}) RETURN f.name AS name"
    params = {"id": "FAC-001"}
    prior = vc(cypher, params, LIMITS)
    assert prior.outcome is ValidationOutcome.ACCEPTED
    explained = explain_readonly(neo4j_session, cypher, params, LIMITS, prior)
    assert explained.outcome is ValidationOutcome.ACCEPTED
    assert explained.explain_query_type == "r"


def test_semantic_error_path_count_vs_distinct(neo4j_session: Session) -> None:
    """Executable but semantically wrong: counting paths instead of distinct orders."""
    wrong = _run_fixed(
        neo4j_session,
        "How many pending orders are exposed to INC-001?",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(:Facility)"
                "-[:PRODUCES]->(affected:Item)-[:USED_IN*0..10]->(ordered:Item)"
                "-[:REQUIRED_BY]->(o:Order {status: 'pending'}) "
                "RETURN count(*) AS path_count"
            ),
            "parameters": {"incident_id": "INC-001"},
        },
    )
    right_n = len(gt.INC_001_EXPOSED_PENDING_ORDERS)
    path_count = wrong.answer.payload["rows"][0]["path_count"]
    assert path_count >= right_n  # may equal on sparse graphs but correctness not claimed
    assert wrong.coverage.semantic_correctness == "not_assessed"
    assert wrong.coverage.execution_outcome == "success"


def test_omitted_pending_filter_semantic_issue(neo4j_session: Session) -> None:
    wrong = _run_fixed(
        neo4j_session,
        "Orders exposed to INC-001",
        {
            "status": "query_generated",
            "cypher": (
                "MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(:Facility)"
                "-[:PRODUCES]->(affected:Item)-[:USED_IN*0..10]->(ordered:Item)"
                "-[:REQUIRED_BY]->(o:Order) "
                "RETURN DISTINCT o.id AS order_id ORDER BY order_id"
            ),
            "parameters": {"incident_id": "INC-001"},
        },
    )
    ids = [r["order_id"] for r in wrong.answer.payload["rows"]]
    # May include completed orders — still marked not_assessed
    assert wrong.coverage.semantic_correctness == "not_assessed"
    assert set(gt.INC_001_EXPOSED_PENDING_ORDERS).issubset(set(ids)) or ids


def test_live_model_execution_gated(neo4j_session: Session) -> None:
    result = retrieve_text_to_cypher(
        neo4j_session,
        "Items at FAC-001",
        fixed_generation={
            "status": "query_generated",
            "cypher": (
                "MATCH (f:Facility {id: $facility_id})-[:PRODUCES]->(i:Item) "
                "RETURN i.id AS item_id"
            ),
            "parameters": {"facility_id": "FAC-001"},
        },
        source_is_model_generated=True,
        execution_limits=ExecutionLimits(allow_live_generated_execution=False),
        context_limits=ContextLimits(include_provenance=False),
    )
    assert result.coverage.execution_outcome == "not_executed"
    assert result.answer.found is False
    err = ((result.query.generation_trace or {}).get("execution") or {}).get("error") or ""
    assert "live_model_generated_execution_blocked" in err


def test_repair_once_with_simulated_responder(neo4j_session: Session) -> None:
    calls = {"n": 0}

    def responder(q, meta):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "status": "query_generated",
                "cypher": "MATCH (f:Facility {id: $facility_id}) RETURN f.not_a_prop AS x",
                "parameters": {"facility_id": "FAC-001"},
            }
        return {
            "status": "query_generated",
            "cypher": "MATCH (f:Facility {id: $facility_id}) RETURN f.name AS name",
            "parameters": {"facility_id": "FAC-001"},
        }

    gen = CypherGenerator(
        config=TextToCypherConfig(mode="simulated"),
        simulated_responder=responder,
    )
    result = retrieve_text_to_cypher(
        neo4j_session,
        "Facility name",
        generator=gen,
        source_is_model_generated=False,
        execution_limits=LIMITS,
        context_limits=ContextLimits(include_provenance=False),
    )
    assert len(result.query.generation_trace["generation_attempts"]) == 2
    assert result.coverage.execution_outcome == "success"
    assert result.answer.payload["rows"][0]["name"]


def test_no_repair_on_policy_violation(neo4j_session: Session) -> None:
    calls = {"n": 0}

    def responder(q, meta):
        calls["n"] += 1
        return {
            "status": "query_generated",
            "cypher": "CREATE (n:Item {id: 'x'}) RETURN n",
            "parameters": {},
        }

    gen = CypherGenerator(
        config=TextToCypherConfig(mode="simulated"),
        simulated_responder=responder,
    )
    result = retrieve_text_to_cypher(
        neo4j_session,
        "hack",
        generator=gen,
        source_is_model_generated=False,
        execution_limits=LIMITS,
        context_limits=ContextLimits(include_provenance=False),
    )
    assert calls["n"] == 1  # no repair
    assert result.coverage.validation_outcome == "rejected_policy"


def test_evidence_enrichment_does_not_change_answer(cleared_session_with_m1_prov: Session) -> None:
    session = cleared_session_with_m1_prov
    gen = {
        "status": "query_generated",
        "cypher": (
            "MATCH (f:Facility {id: $facility_id})-[r:PRODUCES]->(i:Item) "
            "RETURN i.id AS item_id, r.fact_id AS fact_id ORDER BY item_id"
        ),
        "parameters": {"facility_id": "FAC-001"},
    }
    a = _run_fixed(
        session,
        "production",
        gen,
        context_limits=ContextLimits(include_provenance=False),
    )
    b = _run_fixed(
        session,
        "production",
        gen,
        context_limits=ContextLimits(include_provenance=True, max_explained_entities=5),
    )
    assert [r["item_id"] for r in a.answer.payload["rows"]] == [
        r["item_id"] for r in b.answer.payload["rows"]
    ]
    assert b.coverage.supporting_fact_coverage in {"partial", "not_established", "full"}


@pytest.fixture
def cleared_session_with_m1_prov(neo4j_available):
    from supply_chain_kg.database import create_driver, ensure_constraints
    from supply_chain_kg.evaluation.m1_fixture import (
        build_m1_ground_truth,
        build_m1_heterogeneous_sources,
    )
    from supply_chain_kg.evaluation.oracle import resolve_with_oracle
    from supply_chain_kg.integration.adapters import extract_matching_records
    from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
    from supply_chain_kg.provenance.structured import build_structured_provenance
    from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
    from supply_chain_kg.safety import clear_test_graph

    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        clear_test_graph(session, settings, require_docker_identity=True)
        ensure_constraints(session)
        sources = build_m1_heterogeneous_sources()
        bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
        result = reconstruct_canonical_dataset(sources, bundle)
        prov = build_structured_provenance(result, sources, resolution=bundle, dataset_id="m52")
        ingest_dataset_with_provenance(session, result.dataset, prov)
        yield session
    finally:
        session.close()
        driver.close()
