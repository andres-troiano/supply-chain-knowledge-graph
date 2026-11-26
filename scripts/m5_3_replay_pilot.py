#!/usr/bin/env python3
"""Offline replay of M5.3b pilot using saved corpus/query vectors and LLM outputs (no paid calls)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.interpret import interpret_explicit
from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SelectionMode,
    SemanticRetrievalRequest,
)
from supply_chain_kg.semantic.pipeline import retrieve_semantic
from supply_chain_kg.semantic.vectors import load_vector_store

PILOT = REPO_ROOT / "retrieval_output" / "semantic" / "pilot_m5_3"
INDEX = REPO_ROOT / "retrieval_output" / "semantic" / "indexes" / "real_v1"
URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)


def _agg_signature(agg: dict) -> dict:
    """Compact structural signature for offline equality checks."""
    if not isinstance(agg, dict):
        return {"type": type(agg).__name__}
    sig: dict = {"operation": agg.get("operation")}
    for key in (
        "distinct_order_count",
        "distinct_order_ids",
        "distinct_dependent_ids",
        "distinct_item_ids",
        "empty_seeds",
        "note",
    ):
        if key not in agg:
            continue
        val = agg[key]
        if isinstance(val, list):
            sig[key] = sorted(val)
            sig[f"n_{key}"] = len(val)
        else:
            sig[key] = val
    return sig


def main() -> int:
    store = load_vector_store(INDEX)
    results = json.loads((PILOT / "pilot_results.json").read_text(encoding="utf-8"))
    driver = GraphDatabase.driver(URI, auth=AUTH)
    replayed = []
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        for entry in results:
            qid = entry["question_id"]
            payload = entry["result"]["answer"]["payload"]
            interp_raw = payload["interpretation"]
            filters = interp_raw.get("filters") or {}
            if isinstance(filters, list):
                filters = {f["key"]: f["value"] for f in filters if isinstance(f, dict)}
            interpretation = interpret_explicit(
                entry["text"],
                semantic_subquery=interp_raw.get("semantic_subquery") or entry["text"],
                requested_seed_type=interp_raw.get("requested_seed_type") or "any",
                structural_operation=interp_raw.get("structural_operation")
                or "claim_retrieval",
                max_bom_depth=interp_raw.get("max_bom_depth"),
                filters=filters,
                constraints=interp_raw.get("constraints") or [],
                unsupported_constraints=interp_raw.get("unsupported_constraints") or [],
                top_k_entities=interp_raw.get("top_k_entities"),
                top_k_assertions=interp_raw.get("top_k_assertions"),
                notes=["offline_replay"],
            )
            sel = payload.get("selection") or {}
            simulated_relevance = None
            mode = SelectionMode(sel.get("mode") or "similarity_only")
            if mode is SelectionMode.LLM_RELEVANCE:
                selected_ids = list(sel.get("selected_unit_ids") or [])
                ambiguous_ids = list(sel.get("ambiguous_unit_ids") or [])
                if selected_ids:
                    status = "selected"
                elif ambiguous_ids:
                    status = "ambiguous"
                else:
                    status = "no_relevant_candidate"
                simulated_relevance = {
                    "status": status,
                    "relevant_unit_ids": selected_ids,
                    "ambiguous_unit_ids": ambiguous_ids,
                    "notes": ["offline_replay_from_saved_selection"],
                }
            req = SemanticRetrievalRequest(
                question=entry["text"],
                interpretation=interpretation,
                interpretation_mode=InterpretationMode.EXPLICIT,
                selection_mode=mode,
                simulated_relevance=simulated_relevance,
                include_paths=False,
                include_provenance=False,
            )
            qvec = entry.get("query_vector")
            result = retrieve_semantic(
                session,
                req,
                store=store,
                saved_query_vector=qvec,
            )
            new_payload = result.answer.payload
            orig_seeds = sorted(
                (s["entity_type"], s["entity_id"]) for s in payload.get("seeds") or []
            )
            new_seeds = sorted(
                (s["entity_type"], s["entity_id"])
                for s in new_payload.get("seeds") or []
            )
            orig_sel = sorted(sel.get("selected_unit_ids") or [])
            new_sel = sorted(
                (new_payload.get("selection") or {}).get("selected_unit_ids") or []
            )
            orig_agg = _agg_signature(payload.get("aggregated_answer") or {})
            new_agg = _agg_signature(new_payload.get("aggregated_answer") or {})
            replayed.append(
                {
                    "question_id": qid,
                    "seeds_match": orig_seeds == new_seeds,
                    "selection_match": orig_sel == new_sel,
                    "aggregate_match": orig_agg == new_agg,
                    "original_seeds": orig_seeds,
                    "replay_seeds": new_seeds,
                    "original_selected_unit_ids": orig_sel,
                    "replay_selected_unit_ids": new_sel,
                    "original_aggregate": orig_agg,
                    "replay_aggregate": new_agg,
                    "selection_mode": mode.value,
                    "query_vector_present": qvec is not None,
                    "query_vector_source": (new_payload.get("diagnostics") or {}).get(
                        "query_vector_source"
                    ),
                }
            )
    out = PILOT / "offline_replay.json"
    out.write_text(json.dumps(to_jsonable(replayed), indent=2) + "\n", encoding="utf-8")
    n_ok = sum(
        1
        for r in replayed
        if r["seeds_match"] and r["selection_match"] and r["aggregate_match"]
    )
    print(json.dumps(replayed, indent=2))
    print(f"Wrote {out}; full_matches={n_ok}/{len(replayed)}")
    driver.close()
    return 0 if n_ok == len(replayed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
