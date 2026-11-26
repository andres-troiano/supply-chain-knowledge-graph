#!/usr/bin/env python3
"""M5.4a offline demos: structured / T2C / semantic QA with simulated generation."""

from __future__ import annotations

import json
import os
from pathlib import Path

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.qa import QAStrategy, answer_question
from supply_chain_kg.qa.config import ContextConfig, ensure_qa_dirs
from supply_chain_kg.qa.deserialize import retrieval_result_from_dict
from supply_chain_kg.qa.structured import ProviderOperationSelection, ProviderParam
from supply_chain_kg.retrieval.operations import retrieve_exposed_orders
from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.retrieval.serialize import to_jsonable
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

URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)


def _write(out: Path, name: str, payload: object) -> None:
    path = out / name
    path.write_text(json.dumps(to_jsonable(payload), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}")


def main() -> int:
    cfg = ensure_qa_dirs()
    out = cfg.demos_dir
    out.mkdir(parents=True, exist_ok=True)

    # --- Generation-only from frozen M5.2 artifact ---
    p01 = json.loads((REPO_ROOT / "artifacts" / "m5_2_pilot" / "P01.json").read_text())
    rr = retrieval_result_from_dict(p01["result"])
    qa_gen = answer_question(
        p01["text"],
        QAStrategy.TEXT_TO_CYPHER,
        retrieval_result=rr,
        context_config=ContextConfig(max_result_ids_in_context=20),
    )
    _write(out, "demo_generation_only_p01.json", qa_gen.to_dict())

    # --- Large exposure assembly diagnostics (live graph) ---
    driver = GraphDatabase.driver(URI, auth=AUTH)
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        incident_id = "DOCINC-GDOC013-EV1"
        exposure = retrieve_exposed_orders(
            session,
            incident_id,
            context_limits=ContextLimits(include_paths=True, include_provenance=True),
        )
        qa_struct = answer_question(
            "How many pending orders are structurally exposed by DOCINC-GDOC013-EV1?",
            QAStrategy.STRUCTURED,
            session=session,
            simulated_selection=ProviderOperationSelection(
                status="operation_selected",
                operation="exposed_pending_orders",
                parameters=[
                    ProviderParam(key="incident_id", value=incident_id),
                    ProviderParam(key="max_bom_depth", value="10"),
                ],
                selected_entity_ids=[incident_id],
                notes=["offline_demo_simulated_selection"],
            ),
            context_config=ContextConfig(max_result_ids_in_context=20),
        )
        _write(out, "demo_structured_exposure.json", qa_struct.to_dict())
        _write(
            out,
            "demo_structured_diagnostics.json",
            {
                "baseline_distinct_order_count": exposure.answer.payload.get(
                    "distinct_order_count"
                ),
                "assembled_diagnostics": qa_struct.assembled_context.diagnostics
                if qa_struct.assembled_context
                else None,
                "budget": qa_struct.assembled_context.budget
                if qa_struct.assembled_context
                else None,
                "truncation": qa_struct.assembled_context.truncation
                if qa_struct.assembled_context
                else None,
                "note": "Simulated generation; counts from actual graph retrieval.",
            },
        )

        # Text-to-Cypher offline
        fixed = {
            "status": "query_generated",
            "cypher": (
                "MATCH (f:Facility {id: $facility_id})-[p:PRODUCES]->(i:Item) "
                "RETURN DISTINCT i.id AS item_id ORDER BY item_id"
            ),
            "parameters": {"facility_id": "GFAC-000201"},
            "expected_result_type": "records",
            "selected_entity_ids": ["GFAC-000201"],
            "assumptions": [],
            "unresolved_mentions": [],
            "notes": ["offline_demo"],
        }
        qa_t2c = answer_question(
            "Which items does facility GFAC-000201 produce?",
            QAStrategy.TEXT_TO_CYPHER,
            session=session,
            fixed_generation=fixed,
            source_is_model_generated=False,
            known_entities=[KnownEntity(entity_type="Facility", entity_id="GFAC-000201")],
        )
        _write(out, "demo_text_to_cypher.json", qa_t2c.to_dict())

        # Semantic controlled
        entities, assertions, report = build_index_collections()
        store, _, _ = build_controlled_store(
            entities, assertions, dimensions=64, freeze=report.freeze
        )
        facility_id = "GFAC-000201"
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
                store, entity_unit_ids=[f"entity:Facility:{facility_id}"]
            ),
            include_paths=False,
            include_provenance=False,
        )
        qa_sem = answer_question(
            req.question,
            QAStrategy.SEMANTIC_GRAPHRAG,
            session=session,
            semantic_request=req,
            vector_store=store,
        )
        _write(out, "demo_semantic_graphrag.json", qa_sem.to_dict())

    driver.close()
    print(f"demos complete under {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
