#!/usr/bin/env python3
"""Authorized M5.3b real-embedding / LLM semantic GraphRAG pilot."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_EMBEDDING_MODEL, DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.retrieval.operations import (
    retrieve_alternative_sources,
    retrieve_exposed_orders,
    retrieve_facility_production,
    retrieve_transitive_dependencies,
)
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_INDEX_DIR,
    DEFAULT_SEM_CACHE,
    DEFAULT_SEM_LEDGER,
    ensure_semantic_dirs,
)
from supply_chain_kg.semantic.embeddings import EmbeddingClient
from supply_chain_kg.semantic.interpret import interpret_explicit
from supply_chain_kg.semantic.llm_ops import SemanticLLMOps
from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SelectionMode,
    SemanticRetrievalRequest,
    StructuralOperation,
)
from supply_chain_kg.semantic.pilot_questions import expected_answers_payload, pilot_questions
from supply_chain_kg.semantic.pipeline import retrieve_semantic
from supply_chain_kg.semantic.vectors import load_vector_store

URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)
OUT = REPO_ROOT / "retrieval_output" / "semantic" / "pilot_m5_3"
USD_CEILING = 2.0
# query embeds ≤20, interpret ≤16, relevance ≤16, corpus batches already spent
MAX_PAID = 5 + 20 + 16 + 16 + 5  # generous combined request ceiling; ledger also USD-gated


def _assess(q, result, expected_orders=None) -> dict:
    p = result.answer.payload
    seeds = {(s["entity_type"], s["entity_id"]) for s in p.get("seeds") or []}
    exp_seeds = set(q.expected_seed_ids)
    selected_units = set(p.get("selection", {}).get("selected_unit_ids") or [])
    exp_units = set(q.expected_entity_unit_ids) | {f"assertion:{u}" for u in q.expected_assertion_uids}
    # unit recovery among expected (where established)
    unit_hits = sorted(exp_units & selected_units) if exp_units else []
    unit_miss = sorted(exp_units - selected_units) if exp_units else []
    seed_hits = sorted(exp_seeds & seeds) if exp_seeds else []
    seed_miss = sorted(exp_seeds - seeds) if exp_seeds else []
    excluded = p.get("excluded_claims") or []
    assessment = "not_fully_assessable"
    if q.category in {"negative_assertion", "rejected_claim", "unresolved_assertion", "attribute_conflict"}:
        if any(c.get("assertion_uid") in q.expected_assertion_uids for c in excluded) or any(
            a.get("assertion_uid") in q.expected_assertion_uids for a in p.get("matched_assertions") or []
        ):
            if not seeds or q.category != "rejected_claim" and q.expected_behavior.startswith("Negative"):
                assessment = "correct_claim_or_exclusion"
            if q.category == "rejected_claim" and not seeds:
                assessment = "correct_exclusion_no_positive_seed"
            if q.category == "negative_assertion" and not any(
                s[0] == "Facility" for s in seeds
            ):
                assessment = "correct_negative_no_positive_seed"
            if q.category == "unresolved_assertion" and not seeds:
                assessment = "correct_unresolved_claim_only"
            if q.category == "attribute_conflict":
                assessment = "correct_conflict_claim_retained"
    elif exp_seeds:
        if seed_hits and not seed_miss:
            assessment = "seeds_fully_recovered"
        elif seed_hits:
            assessment = "seeds_partially_recovered"
        else:
            assessment = "seeds_missed"
    return {
        "assessment": assessment,
        "expected_units_hit": unit_hits,
        "expected_units_missed": unit_miss,
        "expected_seeds_hit": [{"entity_type": t, "entity_id": i} for t, i in seed_hits],
        "expected_seeds_missed": [{"entity_type": t, "entity_id": i} for t, i in seed_miss],
        "n_selected_seeds": len(seeds),
        "n_excluded_claims": len(excluded),
    }


def _run_known_seed_diagnostic(session, q) -> dict | None:
    if not q.known_seed_diagnostic or not q.expected_seed_ids:
        return None
    op = q.explicit_operation
    out = {"seeds": [], "note": "Independent known-seed structural diagnostic; not fed to models."}
    for et, eid in q.expected_seed_ids:
        if op is StructuralOperation.EXPOSED_ORDERS and et == "Incident":
            r = retrieve_exposed_orders(session, eid)
            out["seeds"].append({"seed": eid, "order_ids": r.answer.payload.get("order_ids")})
        elif op is StructuralOperation.ALTERNATIVE_SOURCES and et == "Incident":
            r = retrieve_alternative_sources(session, eid)
            out["seeds"].append({"seed": eid, "found": r.answer.found, "payload_keys": list(r.answer.payload)})
        elif op is StructuralOperation.TRANSITIVE_DEPENDENCIES and et == "Item":
            r = retrieve_transitive_dependencies(session, eid, max_bom_depth=10)
            out["seeds"].append({"seed": eid, "dependent_ids": r.answer.payload.get("dependent_ids") or r.answer.payload.get("item_ids")})
        elif op is StructuralOperation.FACILITY_PRODUCTION and et == "Facility":
            r = retrieve_facility_production(session, eid)
            out["seeds"].append({"seed": eid, "item_ids": r.answer.payload.get("item_ids")})
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorize-paid-pilot", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    if not args.authorize_paid_pilot:
        print("Refusing: pass --authorize-paid-pilot", file=sys.stderr)
        return 2
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY missing", file=sys.stderr)
        return 2

    ensure_semantic_dirs()
    OUT.mkdir(parents=True, exist_ok=True)
    index_dir = DEFAULT_INDEX_DIR / "real_v1"
    if not (index_dir / "index_manifest.json").exists():
        print(f"Missing real index at {index_dir}; run m5_3_index_real_embeddings.py first", file=sys.stderr)
        return 3

    store = load_vector_store(index_dir)
    if store.entities.dimensions != DEFAULT_EMBEDDING_DIMENSIONS:
        print("Index dimensions mismatch", file=sys.stderr)
        return 4
    if store.entities.embedding_model != DEFAULT_EMBEDDING_MODEL:
        print("Refusing silent model substitution", file=sys.stderr)
        return 5

    ledger = UsageLedger.load(DEFAULT_SEM_LEDGER)
    if ledger.estimated_spend_usd >= USD_CEILING:
        print("Ledger already at USD ceiling", file=sys.stderr)
        return 6

    cache = ExtractionCache(root=DEFAULT_SEM_CACHE)
    limits = BudgetLimits(
        max_cumulative_usd=USD_CEILING,
        max_paid_requests=MAX_PAID,
        max_output_tokens=1024,
        max_retries=1,
    )
    emb = EmbeddingClient(
        model=DEFAULT_EMBEDDING_MODEL,
        dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
        cache=cache,
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
        batch_size=32,
    )
    llm = SemanticLLMOps(
        inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=1024),
        cache=cache,
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
    )

    driver = GraphDatabase.driver(URI, auth=AUTH)
    questions = pilot_questions()
    if args.limit:
        questions = questions[: args.limit]
    (OUT / "expected_answers.json").write_text(
        json.dumps(expected_answers_payload(questions), indent=2) + "\n", encoding="utf-8"
    )

    results = []
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        if facts != 1620:
            print(f"Unexpected graph CanonicalFact={facts}", file=sys.stderr)
            return 7

        for q in questions:
            if ledger.estimated_spend_usd >= USD_CEILING:
                print("Budget exhausted mid-pilot; stopping.", file=sys.stderr)
                break

            explicit = None
            mode = q.interpretation_mode
            if mode is InterpretationMode.EXPLICIT:
                explicit = interpret_explicit(
                    q.text,
                    semantic_subquery=q.explicit_subquery or q.text,
                    requested_seed_type=q.explicit_seed_type or "any",
                    structural_operation=q.explicit_operation or StructuralOperation.CLAIM_RETRIEVAL,
                )

            # Primary run (often LLM relevance)
            req = SemanticRetrievalRequest(
                question=q.text,
                interpretation=explicit,
                interpretation_mode=mode,
                selection_mode=q.selection_mode,
                include_paths=True,
                include_provenance=True,
                include_non_accepted=True,
                max_explained_entities=10,
            )
            t0 = time.perf_counter()
            primary = retrieve_semantic(
                session,
                req,
                store=store,
                embedding_client=emb,
                llm_ops=llm if (mode is InterpretationMode.LLM or q.selection_mode is SelectionMode.LLM_RELEVANCE) else None,
                run_lexical_baseline=q.also_lexical,
            )
            wall = (time.perf_counter() - t0) * 1000
            # Persist query vector for offline replay / similarity-only twin
            qvec = primary.answer.payload.get("diagnostics", {}).get("query_vector")

            comparisons: dict = {}
            if q.also_similarity_only and qvec is not None:
                req2 = SemanticRetrievalRequest(
                    question=q.text,
                    interpretation=explicit or primary.answer.payload["interpretation"],  # type: ignore[arg-type]
                    interpretation_mode=InterpretationMode.EXPLICIT,
                    selection_mode=SelectionMode.SIMILARITY_ONLY,
                    include_paths=False,
                    include_provenance=False,
                )
                # Rebuild explicit from payload if needed
                if explicit is None:
                    ip = primary.answer.payload["interpretation"]
                    req2.interpretation = interpret_explicit(
                        q.text,
                        semantic_subquery=ip["semantic_subquery"],
                        requested_seed_type=ip["requested_seed_type"],
                        structural_operation=ip["structural_operation"],
                        max_bom_depth=ip.get("max_bom_depth"),
                    )
                sim = retrieve_semantic(
                    session,
                    req2,
                    store=store,
                    saved_query_vector=qvec,
                    run_lexical_baseline=False,
                )
                comparisons["similarity_only"] = {
                    "selected_unit_ids": sim.answer.payload["selection"]["selected_unit_ids"],
                    "seeds": sim.answer.payload["seeds"],
                    "excluded_claims": [
                        c["assertion_uid"] for c in sim.answer.payload["excluded_claims"]
                    ],
                }

            known = _run_known_seed_diagnostic(session, q)
            assess = _assess(q, primary)
            entry = {
                "question_id": q.question_id,
                "category": q.category,
                "text": q.text,
                "wall_ms": round(wall, 3),
                "ledger_spend_usd": ledger.estimated_spend_usd,
                "ledger_paid_requests": ledger.paid_requests,
                "result": primary.to_dict(),
                "assessment": assess,
                "comparisons": comparisons,
                "known_seed_diagnostic": known,
                "query_vector": qvec,
            }
            results.append(entry)
            (OUT / f"{q.question_id}.json").write_text(
                json.dumps(to_jsonable(entry), indent=2) + "\n", encoding="utf-8"
            )
            print(
                json.dumps(
                    {
                        "done": q.question_id,
                        "assessment": assess["assessment"],
                        "seeds": assess["n_selected_seeds"],
                        "spend": round(ledger.estimated_spend_usd, 6),
                    }
                )
            )

    summary = {
        "n_questions": len(results),
        "spend_usd": ledger.estimated_spend_usd,
        "paid_requests": ledger.paid_requests,
        "embedding_model": DEFAULT_EMBEDDING_MODEL,
        "llm_model": DEFAULT_MODEL_SNAPSHOT,
        "index": portable_repo_path(index_dir),
        "question_ids": [r["question_id"] for r in results],
    }
    (OUT / "pilot_results.json").write_text(
        json.dumps(to_jsonable(results), indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "pilot_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
