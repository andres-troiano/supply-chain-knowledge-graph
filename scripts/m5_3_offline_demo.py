#!/usr/bin/env python3
"""M5.3a offline demos: controlled vectors + actual Neo4j structural results (no paid calls)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.config import DEFAULT_SEM_ARTIFACTS, ensure_semantic_dirs, load_freeze_identity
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

URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)
OUT = DEFAULT_SEM_ARTIFACTS / "demos_m53a"


def _summarize(result) -> dict:
    p = result.answer.payload
    return {
        "question": result.query.question,
        "operation": p["interpretation"]["structural_operation"],
        "selection_mode": p["selection"]["mode"],
        "selected_unit_ids": p["selection"]["selected_unit_ids"],
        "seeds": p["seeds"],
        "excluded_claims": [
            {"assertion_uid": c["assertion_uid"], "reason": c["reason"], "disposition": c["disposition"]}
            for c in p["excluded_claims"]
        ],
        "matched_assertions": [
            {"assertion_uid": a["assertion_uid"], "disposition": a["disposition"], "fact_id": a.get("fact_id")}
            for a in p["matched_assertions"]
        ],
        "aggregated_answer_keys": sorted((p.get("aggregated_answer") or {}).keys()),
        "aggregated_answer": p.get("aggregated_answer"),
        "coverage": to_jsonable(result.coverage),
        "diagnostics": p.get("diagnostics"),
        "controlled_inputs_note": (
            "Candidate ranking uses controlled/simulated vectors, not real embeddings. "
            "Structural answers and provenance come from actual Neo4j M5.0 execution."
        ),
    }


def main() -> int:
    ensure_semantic_dirs()
    OUT.mkdir(parents=True, exist_ok=True)
    entities, assertions, report = build_index_collections()
    store, _, _ = build_controlled_store(
        entities, assertions, dimensions=64, freeze=report.freeze
    )
    freeze = load_freeze_identity()
    driver = GraphDatabase.driver(URI, auth=AUTH)
    demos = []
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        if facts != 1620:
            raise SystemExit(
                f"Refusing demo: CanonicalFact={facts} (expected 1620). "
                "Rematerialize with: uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize"
            )

        cases = [
            (
                "D1_incident_discovery",
                SemanticRetrievalRequest(
                    question="Storm-related production disruptions",
                    interpretation=interpret_explicit(
                        "Storm-related production disruptions",
                        semantic_subquery="storm disrupted production",
                        structural_operation=StructuralOperation.SEMANTIC_ENTITY_DISCOVERY,
                        requested_seed_type=SeedType.INCIDENT,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, entity_unit_ids=["entity:Incident:DOCINC-GDOC013-EV1"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["entity:Incident:DOCINC-GDOC013-EV1"],
                    },
                    include_paths=False,
                    include_provenance=False,
                ),
            ),
            (
                "D2_multi_incident_orders",
                SemanticRetrievalRequest(
                    question="Pending orders exposed by storm and Helix interruption",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.EXPOSED_ORDERS,
                        requested_seed_type=SeedType.INCIDENT,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store,
                        entity_unit_ids=[
                            "entity:Incident:DOCINC-GDOC013-EV1",
                            "entity:Incident:DOCINC-GDOC007-EV1",
                        ],
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": [
                            "entity:Incident:DOCINC-GDOC013-EV1",
                            "entity:Incident:DOCINC-GDOC007-EV1",
                        ],
                    },
                    include_paths=True,
                    include_provenance=True,
                    max_explained_entities=2,
                ),
            ),
            (
                "D3_deep_dependencies",
                SemanticRetrievalRequest(
                    question="Downstream dependencies of stainless aluminium billet",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.TRANSITIVE_DEPENDENCIES,
                        requested_seed_type=SeedType.ITEM,
                        max_bom_depth=10,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, entity_unit_ids=["entity:Item:GITM-0001"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["entity:Item:GITM-0001"],
                    },
                    include_paths=True,
                    include_provenance=False,
                    max_explained_entities=5,
                ),
            ),
            (
                "D4_alternative_sources",
                SemanticRetrievalRequest(
                    question="Known alternative sources for Ember Malmo storm-affected items",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.ALTERNATIVE_SOURCES,
                        requested_seed_type=SeedType.INCIDENT,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, entity_unit_ids=["entity:Incident:DOCINC-GDOC013-EV1"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["entity:Incident:DOCINC-GDOC013-EV1"],
                    },
                    include_paths=False,
                    include_provenance=True,
                ),
            ),
            (
                "D5_non_accepted_flood_claim",
                SemanticRetrievalRequest(
                    question="Flood affecting Solace Dresden Campus",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.EXPOSED_ORDERS,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, assertion_unit_ids=["assertion:GDOC071:A1"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["assertion:GDOC071:A1"],
                    },
                ),
            ),
            (
                "D6_unresolved_facility",
                SemanticRetrievalRequest(
                    question="Heavy-duty power inverter at Halbrook Eskerfield Foundry",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.CLAIM_RETRIEVAL,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, assertion_unit_ids=["assertion:GDOC003:A1"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["assertion:GDOC003:A1"],
                    },
                ),
            ),
            (
                "D7_item_catalog_match",
                SemanticRetrievalRequest(
                    question="Where is stainless aluminium billet produced?",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.SEMANTIC_ENTITY_DISCOVERY,
                        requested_seed_type=SeedType.ITEM,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, entity_unit_ids=["entity:Item:GITM-0001"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["entity:Item:GITM-0001"],
                    },
                    include_paths=False,
                    include_provenance=False,
                ),
            ),
            (
                "D8_produces_scope_preservation",
                SemanticRetrievalRequest(
                    question="Kinetic Wroclaw stainless motor controller production",
                    interpretation=interpret_explicit(
                        "q",
                        structural_operation=StructuralOperation.FACILITY_PRODUCTION,
                        requested_seed_type=SeedType.FACILITY,
                    ),
                    selection_mode=SelectionMode.LLM_RELEVANCE,
                    controlled_query_vectors=make_controlled_queries_for_unit_ids(
                        store, assertion_unit_ids=["assertion:GDOC010:A1"]
                    ),
                    simulated_relevance={
                        "status": "selected",
                        "relevant_unit_ids": ["assertion:GDOC010:A1"],
                    },
                    include_paths=False,
                    include_provenance=True,
                ),
            ),
        ]

        for name, req in cases:
            result = retrieve_semantic(session, req, store=store)
            summary = _summarize(result)
            summary["demo_id"] = name
            demos.append(summary)
            (OUT / f"{name}.json").write_text(
                json.dumps(to_jsonable(result.to_dict()), indent=2) + "\n",
                encoding="utf-8",
            )

    summary_path = OUT / "demo_summary.json"
    summary_path.write_text(
        json.dumps(
            to_jsonable(
                {
                    "freeze": {
                        "world_version": freeze.get("world_version"),
                        "aggregate_sha256": freeze.get("aggregate_sha256"),
                    },
                    "index": report.entity_counts
                    | {"assertions": report.assertion_count, "total": report.total_units},
                    "demos": demos,
                }
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"wrote": str(OUT), "n_demos": len(demos)}, indent=2))
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
