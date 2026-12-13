#!/usr/bin/env python3
"""M6.2 primary comparative execution runner.

Stages: preflight | indexes | execute | integrity | all
Does not score correctness, inspect reference answers for runtime, or mutate frozen worlds.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from neo4j import GraphDatabase, READ_ACCESS
from neo4j.exceptions import ClientError, Neo4jError, ServiceUnavailable

from supply_chain_kg.baselines.config import (
    DEFAULT_CONTEXT_TOKENS,
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_TOP_K,
    LEXICAL_EXACT_ID_BOOST,
    RAG_PROMPT_VERSION,
    RAG_REPRESENTATION_VERSION,
    BaselineConfig,
)
from supply_chain_kg.baselines.corpus_a import build_raw_source_corpus
from supply_chain_kg.baselines.corpus_b import build_canonical_corpus
from supply_chain_kg.baselines.index import build_collection, save_collection
from supply_chain_kg.baselines.m5_dev import write_corpus
from supply_chain_kg.baselines.pipeline import answer_question as answer_rag
from supply_chain_kg.baselines.units import RagUnit
from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_MODEL_SNAPSHOT,
    EMBEDDING_PRICING_VERSION,
    PRICING_VERSION,
    get_pricing,
)
from supply_chain_kg.qa.config import (
    ANSWER_GENERATION_PROMPT_VERSION,
    CONTEXT_ASSEMBLY_POLICY_VERSION,
    ContextConfig,
    RetrievalConfig,
)
from supply_chain_kg.qa.llm_ops import QALLMOps
from supply_chain_kg.qa.models import QAStrategy
from supply_chain_kg.qa.pipeline import answer_question as answer_graph
from supply_chain_kg.qa.structured import coerce_provider_selection
from supply_chain_kg.semantic.config import (
    INDEX_SCHEMA_VERSION,
    REPRESENTATION_VERSION as C3_REPRESENTATION_VERSION,
    SemanticConfig,
)
from supply_chain_kg.semantic.embeddings import EmbeddingClient, planned_corpus_batch_count
from supply_chain_kg.semantic.index import build_index_collections
from supply_chain_kg.semantic.llm_ops import SemanticLLMOps
from supply_chain_kg.semantic.models import (
    IndexCollection,
    InterpretationMode,
    SelectionMode,
    SemanticRetrievalRequest,
)
from supply_chain_kg.semantic.vectors import VectorStore, build_collection as build_c3_collection
from supply_chain_kg.semantic.vectors import load_vector_store, save_vector_artifacts
from supply_chain_kg.text_to_cypher.config import TextToCypherConfig
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import ExecutionLimits

load_dotenv(REPO_ROOT / ".env")

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
OUT = REPO_ROOT / "artifacts" / "m6_2_run"
DEV_LEDGER = REPO_ROOT / "extraction_output" / "m6_2_baseline_usage_ledger.json"

WORLD_HASH = "6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2"
M5_HASH = "fbbdbf11cfa80c15d96abb109c61d91623182b794bbb0facbc5a1811c0acecc5"
BENCH_HASH = "ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe"
M6_BOM_DEPTH = 10
VALIDATOR_DEPTH_CEILING = 17
GEN_MAX_OUTPUT = 2048
EMBED_LIMIT_USD = 1.00
EXEC_LIMIT_USD = 10.00
SYSTEMS = ("A", "B", "C1", "C2", "C3")
STRATEGY = {
    "C1": QAStrategy.STRUCTURED,
    "C2": QAStrategy.TEXT_TO_CYPHER,
    "C3": QAStrategy.SEMANTIC_GRAPHRAG,
}

M6_PATHS = {
    "observable_sources": M6 / "structured" / "observable_sources",
    "documents": M6 / "development" / "documents",
    "item_catalog": M6 / "development" / "item_catalog.json",
    "combined_graph": M6 / "development" / "combined_graph",
    "provenance": M6 / "development" / "provenance" / "combined_provenance_bundle.json",
    "freeze": M6 / "FREEZE.json",
}

NEO4J_URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
NEO4J_USER = os.environ.get("NEO4J_TEST_USER", "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")
NEO4J_DB = os.environ.get("NEO4J_TEST_DATABASE", "neo4j")

LEXICAL_POLICY = {
    "enabled": True,
    "applies_to": ["A", "B"],
    "extractor_regex": r"\b(?:[A-Z]{1,6}-[A-Z0-9]+|[A-Z]{3,5}\d{3}|[A-Z]{1,4}\d{2,}[A-Z0-9\-:]*)\b",
    "match": (
        "A query ID matches a unit when it is a substring of unit_id, embedding_text, "
        "or metadata source_ids."
    ),
    "merge": (
        "Lexical hits are ranked first with score 1.0, then exact-cosine vector hits, "
        "deduplicated, capped at top_k."
    ),
    "lexical_score": 1.0,
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_obj(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(blob).hexdigest()


def dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_world_integrity(world: Path) -> dict[str, Any]:
    manifest = load_json(world / "integrity_manifest.json")
    freeze = load_json(world / "FREEZE.json")
    mismatches: list[str] = []
    missing: list[str] = []
    for rel, expected in (manifest.get("files") or {}).items():
        path = world / rel
        if not path.is_file():
            missing.append(rel)
            continue
        actual = sha256_file(path)
        if actual != expected:
            mismatches.append(rel)
    extra: list[str] = []
    listed = set(manifest.get("files") or {})
    for path in sorted(world.rglob("*")):
        if not path.is_file() or path.name in {"FREEZE.json", "integrity_manifest.json"}:
            continue
        rel = str(path.relative_to(world))
        if rel not in listed:
            extra.append(rel)
    return {
        "world_root": portable_repo_path(world),
        "freeze_aggregate": freeze.get("aggregate_sha256"),
        "manifest_aggregate": manifest.get("aggregate_sha256"),
        "n_listed": len(listed),
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
        "n_extra_unlisted": len(extra),
        "mismatches": mismatches[:20],
        "missing": missing[:20],
        "ok": (
            freeze.get("aggregate_sha256") == manifest.get("aggregate_sha256")
            and not mismatches
            and not missing
        ),
    }


def verify_benchmark_integrity() -> dict[str, Any]:
    freeze = load_json(BENCH / "BENCHMARK_FREEZE.json")
    mismatches: list[str] = []
    missing: list[str] = []
    files = freeze.get("files") or {}
    for rel, expected in files.items():
        path = BENCH / rel
        if not path.is_file():
            missing.append(rel)
            continue
        if sha256_file(path) != expected:
            mismatches.append(rel)
    blob = "".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()
    recomputed_manifest_style = hashlib.sha256(blob).hexdigest()
    return {
        "status": freeze.get("status"),
        "n_questions": freeze.get("n_questions"),
        "M6_BOM_DEPTH": freeze.get("M6_BOM_DEPTH"),
        "world_freeze_aggregate_sha256": freeze.get("world_freeze_aggregate_sha256"),
        "benchmark_aggregate_sha256": freeze.get("benchmark_aggregate_sha256"),
        "recomputed_files_aggregate": recomputed_manifest_style,
        "n_files": len(files),
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
        "mismatches": mismatches,
        "ok": (
            freeze.get("status") == "frozen"
            and freeze.get("n_questions") == 40
            and freeze.get("M6_BOM_DEPTH") == M6_BOM_DEPTH
            and freeze.get("benchmark_aggregate_sha256") == BENCH_HASH
            and freeze.get("world_freeze_aggregate_sha256") == WORLD_HASH
            and not mismatches
            and not missing
        ),
    }


def extract_runtime_questions() -> list[dict[str, str]]:
    raw = load_json(BENCH / "proposed_questions.json")
    questions = []
    for item in raw.get("questions") or []:
        questions.append(
            {
                "question_id": str(item["question_id"]),
                "question": str(item["proposed_wording"]),
            }
        )
    if len(questions) != 40:
        raise RuntimeError(f"expected 40 runtime questions, got {len(questions)}")
    ids = [q["question_id"] for q in questions]
    if len(set(ids)) != 40:
        raise RuntimeError("duplicate question ids")
    return questions


def frozen_ab_config() -> dict[str, Any]:
    payload = {
        "schema": "m6.2-ab-frozen-config-1.0.0",
        "owner_approved_from": "docs/m6_2_baseline_readiness_report.md",
        "embedding_model": DEFAULT_EMBEDDING_MODEL,
        "embedding_dimensions": DEFAULT_EMBEDDING_DIMENSIONS,
        "similarity": "exact_cosine",
        "top_k": DEFAULT_TOP_K,
        "lexical_exact_id_boost": LEXICAL_EXACT_ID_BOOST,
        "lexical_boost_policy": LEXICAL_POLICY,
        "retrieval_unit": "one_record_card_document_or_catalog_entry",
        "document_units": "whole_document",
        "context_budget_tokens": DEFAULT_CONTEXT_TOKENS,
        "token_estimator": "chars_div_4",
        "generation_model": DEFAULT_MODEL_SNAPSHOT,
        "prompt_version": RAG_PROMPT_VERSION,
        "representation_version": RAG_REPRESENTATION_VERSION,
        "graph_fallback": False,
        "generation_max_output_tokens": GEN_MAX_OUTPUT,
        "generation_max_output_reason": (
            "Raised from the development default of 1200 to 2048 so complete "
            "set-valued answers can be communicated. Retrieval parameters unchanged."
        ),
        "no_further_parameter_search": True,
    }
    payload["configuration_sha256"] = sha256_obj(
        {k: v for k, v in payload.items() if k != "configuration_sha256"}
    )
    return payload


def frozen_c_config() -> dict[str, Any]:
    payload = {
        "schema": "m6.2-c-systems-config-1.0.0",
        "preserved_from": "M5.4 / M5.3 / M5.2 existing configurations",
        "M6_BOM_DEPTH": M6_BOM_DEPTH,
        "C1": {
            "strategy": "structured",
            "operation_selection": "paid_llm_allowlisted",
            "max_bom_depth": M6_BOM_DEPTH,
            "generation_prompt": ANSWER_GENERATION_PROMPT_VERSION,
            "context_assembly_policy": CONTEXT_ASSEMBLY_POLICY_VERSION,
            "context_budget_tokens": 3500,
            "token_estimator": "chars_div_4",
            "generation_model": DEFAULT_MODEL_SNAPSHOT,
            "generation_max_output_tokens": GEN_MAX_OUTPUT,
            "cross_strategy_fallback": False,
        },
        "C2": {
            "strategy": "text_to_cypher",
            "generator_max_variable_length_depth": M6_BOM_DEPTH,
            "validator_max_variable_length_depth": VALIDATOR_DEPTH_CEILING,
            "allow_live_generated_execution_during_benchmark_only": True,
            "default_live_gate_after_run": False,
            "bounded_repair": True,
            "generation_prompt": ANSWER_GENERATION_PROMPT_VERSION,
            "context_budget_tokens": 3500,
            "generation_max_output_tokens": GEN_MAX_OUTPUT,
            "cross_strategy_fallback": False,
        },
        "C3": {
            "strategy": "semantic_graphrag",
            "representation_version": C3_REPRESENTATION_VERSION,
            "index_schema_version": INDEX_SCHEMA_VERSION,
            "interpretation_mode": "llm",
            "selection_mode": "llm_relevance",
            "top_k_entities": 8,
            "top_k_assertions": 8,
            "max_bom_depth_default_when_unspecified": M6_BOM_DEPTH,
            "generation_prompt": ANSWER_GENERATION_PROMPT_VERSION,
            "context_budget_tokens": 3500,
            "generation_max_output_tokens": GEN_MAX_OUTPUT,
            "cross_strategy_fallback": False,
            # Keep historical frozen C-config serialization; changing it would
            # desynchronize configuration_sha256 from the saved freeze file.
            "runtime_paths": {k: str(v) for k, v in M6_PATHS.items()},
        },
    }
    payload["configuration_sha256"] = sha256_obj(
        {k: v for k, v in payload.items() if k != "configuration_sha256"}
    )
    return payload


def verify_runtime_paths() -> dict[str, Any]:
    checks = {}
    for name, path in M6_PATHS.items():
        checks[name] = {
            "path": portable_repo_path(path),
            "exists": path.exists(),
            "under_m6": path.resolve().is_relative_to(M6.resolve()),
            "under_m5": path.resolve().is_relative_to(M5.resolve()),
        }
    m5_defaults_not_used = all(not item["under_m5"] for item in checks.values())
    return {
        "paths": checks,
        "all_exist": all(item["exists"] for item in checks.values()),
        "no_m5_defaults": m5_defaults_not_used,
        "ok": all(item["exists"] and item["under_m6"] for item in checks.values()),
    }


def scan_runtime_question_isolation(questions: list[dict[str, str]]) -> dict[str, Any]:
    forbidden_keys = {
        "r_source",
        "answer_type",
        "scoring",
        "oracle",
        "reference",
        "generator_mapping",
        "information_need",
        "family",
        "answerability",
    }
    bad = []
    for q in questions:
        keys = set(q)
        if keys != {"question_id", "question"}:
            bad.append({"question_id": q.get("question_id"), "keys": sorted(keys)})
        blob = json.dumps(q).lower()
        for token in ("r_source", "answer_type", "scoring_spec"):
            if token in blob:
                bad.append({"question_id": q.get("question_id"), "token": token})
    return {
        "n": len(questions),
        "runtime_keys": ["question_id", "question"],
        "forbidden_evaluation_keys_excluded": sorted(forbidden_keys),
        "violations": bad,
        "ok": not bad and len(questions) == 40,
    }


def probe_neo4j() -> dict[str, Any]:
    report: dict[str, Any] = {
        "uri": NEO4J_URI,
        "user": NEO4J_USER,
        "database": NEO4J_DB,
        "password_source": (
            "NEO4J_TEST_PASSWORD"
            if os.environ.get("NEO4J_TEST_PASSWORD")
            else "compose_default_changeme-test-password"
        ),
        "isolated_port": NEO4J_URI.endswith(":7688"),
        "dev_uri_rejected": "7687" not in NEO4J_URI,
    }
    if "7687" in NEO4J_URI or not NEO4J_URI.endswith("7688"):
        report["ok"] = False
        report["error"] = "refusing non-isolated Neo4j target"
        return report
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        driver.verify_connectivity()
        with driver.session(database=NEO4J_DB, default_access_mode=READ_ACCESS) as session:
            ping = session.run("RETURN 1 AS ok").single()
            report["read_ok"] = bool(ping and ping["ok"] == 1)
            counts = session.run(
                "MATCH (n) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS rels"
            ).single()
            report["live_nodes"] = int(counts["nodes"])
            report["live_rels"] = int(counts["rels"])
            labels = {
                rec["label"]: rec["c"]
                for rec in session.run(
                    "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS c"
                )
            }
            report["label_counts"] = labels
        csv_counts = {}
        for name, label in (
            ("suppliers.csv", "Supplier"),
            ("facilities.csv", "Facility"),
            ("items.csv", "Item"),
            ("customers.csv", "Customer"),
            ("orders.csv", "Order"),
            ("incidents.csv", "Incident"),
        ):
            path = M6_PATHS["combined_graph"] / name
            n = sum(1 for _ in path.open(encoding="utf-8")) - 1
            csv_counts[label] = n
        report["m6_csv_counts"] = csv_counts
        report["csv_vs_live"] = {
            label: {
                "csv": csv_counts[label],
                "live": int(labels.get(label, 0)),
                "match": csv_counts[label] == int(labels.get(label, 0)),
            }
            for label in csv_counts
        }
        report["graph_matches_m6_csv"] = all(
            item["match"] for item in report["csv_vs_live"].values()
        )

        write_probe: dict[str, Any] = {"write_rejected": None}
        with driver.session(database=NEO4J_DB) as session:
            def _write(tx):  # noqa: ANN001
                tx.run(
                    "CREATE ( __t2c_ro_probe:__TextToCypherReadOnlyProbe {id: $id} ) RETURN 1",
                    id="__t2c_probe__",
                ).consume()
                raise RuntimeError("rollback_write_probe")

            try:
                session.execute_write(_write)
                write_probe["write_probe"] = "unexpected_commit"
                write_probe["write_rejected"] = False
            except RuntimeError as exc:
                if str(exc) == "rollback_write_probe":
                    write_probe["write_probe"] = "allowed_then_rolled_back"
                    write_probe["write_rejected"] = False
                else:
                    raise
            except ClientError as exc:
                write_probe["write_probe"] = "rejected"
                write_probe["write_rejected"] = True
                write_probe["error"] = f"{exc.code}:{exc.message}"
            leftover = None
            with driver.session(database=NEO4J_DB, default_access_mode=READ_ACCESS) as ro:
                leftover = ro.run(
                    "MATCH (n:__TextToCypherReadOnlyProbe {id: $id}) RETURN count(n) AS c",
                    id="__t2c_probe__",
                ).single()["c"]
            write_probe["leftover_probe_nodes"] = int(leftover)
        report["write_probe"] = write_probe
        report["application_read_access"] = True
        report["ok"] = bool(
            report.get("read_ok")
            and report.get("graph_matches_m6_csv")
            and write_probe.get("leftover_probe_nodes") == 0
        )
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        report["ok"] = False
        report["error"] = str(exc)[:400]
    finally:
        driver.close()
    return report


def verify_pricing_and_network() -> dict[str, Any]:
    gen = get_pricing(DEFAULT_MODEL_SNAPSHOT)
    emb = get_pricing(DEFAULT_EMBEDDING_MODEL)
    report = {
        "generation_model": DEFAULT_MODEL_SNAPSHOT,
        "generation_pricing_version": PRICING_VERSION,
        "generation_input_usd_per_million": gen.input_usd_per_million,
        "generation_output_usd_per_million": gen.output_usd_per_million,
        "embedding_model": DEFAULT_EMBEDDING_MODEL,
        "embedding_pricing_version": EMBEDDING_PRICING_VERSION,
        "embedding_input_usd_per_million": emb.input_usd_per_million,
        "openai_api_key_present": bool(os.environ.get("OPENAI_API_KEY")),
        "network_ok": False,
        "model_visible": None,
    }
    if not report["openai_api_key_present"]:
        report["ok"] = False
        report["error"] = "OPENAI_API_KEY missing"
        return report
    try:
        from openai import OpenAI

        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        model = client.models.retrieve(DEFAULT_MODEL_SNAPSHOT)
        report["network_ok"] = True
        report["model_visible"] = getattr(model, "id", None) or DEFAULT_MODEL_SNAPSHOT
    except Exception as exc:  # noqa: BLE001
        report["ok"] = False
        report["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        return report
    report["ok"] = (
        gen.input_usd_per_million == 0.75
        and gen.output_usd_per_million == 4.50
        and emb.input_usd_per_million == 0.02
        and report["network_ok"]
    )
    return report


def budget_preflight() -> dict[str, Any]:
    embed_ledger_path = OUT / "ledgers" / "embed_usage.json"
    exec_ledger_path = OUT / "ledgers" / "primary_usage.json"
    embed = UsageLedger.load(embed_ledger_path)
    primary = UsageLedger.load(exec_ledger_path)
    dev = UsageLedger.load(DEV_LEDGER) if DEV_LEDGER.exists() else None
    embed_limits = BudgetLimits(
        max_cumulative_usd=EMBED_LIMIT_USD,
        max_paid_requests=40,
        max_output_tokens=GEN_MAX_OUTPUT,
        max_retries=0,
    )
    exec_limits = BudgetLimits(
        max_cumulative_usd=EXEC_LIMIT_USD,
        max_paid_requests=2500,
        max_output_tokens=GEN_MAX_OUTPUT,
        max_retries=0,
    )
    embed_ok, embed_reason = embed.can_afford(estimated_cost_usd=0.05, limits=embed_limits)
    exec_ok, exec_reason = primary.can_afford(estimated_cost_usd=0.05, limits=exec_limits)
    over_embed = embed.estimated_spend_usd > EMBED_LIMIT_USD + 1e-12
    over_exec = primary.estimated_spend_usd > EXEC_LIMIT_USD + 1e-12
    return {
        "embed_ledger": portable_repo_path(embed_ledger_path),
        "primary_ledger": portable_repo_path(exec_ledger_path),
        "embed_spend_usd": embed.estimated_spend_usd,
        "primary_spend_usd": primary.estimated_spend_usd,
        "embed_uncertain_events": embed.uncertain_spend_events,
        "primary_uncertain_events": primary.uncertain_spend_events,
        "development_ledger_not_available_credit": True,
        "development_spend_usd": None if dev is None else dev.estimated_spend_usd,
        "embed_can_afford_probe": embed_ok,
        "embed_reason": embed_reason,
        "primary_can_afford_probe": exec_ok,
        "primary_reason": exec_reason,
        "separate_hard_limits": True,
        "ok": (not over_embed) and (not over_exec) and embed_ok and exec_ok,
    }


def run_preflight() -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    questions = extract_runtime_questions()
    dump(OUT / "runtime_questions.json", {"n": 40, "questions": questions})
    ab = frozen_ab_config()
    ccfg = frozen_c_config()
    dump(OUT / "config" / "ab_frozen_config.json", ab)
    dump(OUT / "config" / "c_systems_config.json", ccfg)
    m6 = verify_world_integrity(M6)
    m5 = verify_world_integrity(M5)
    bench = verify_benchmark_integrity()
    paths = verify_runtime_paths()
    isolation = scan_runtime_question_isolation(questions)
    neo = probe_neo4j()
    pricing = verify_pricing_and_network()
    budgets = budget_preflight()
    default_gate = ExecutionLimits().allow_live_generated_execution
    report = {
        "built_at": utcnow(),
        "m6_world_integrity": m6,
        "m5_world_integrity": m5,
        "benchmark_integrity": bench,
        "runtime_paths": paths,
        "runtime_question_isolation": isolation,
        "neo4j": neo,
        "pricing_and_network": pricing,
        "budgets": budgets,
        "m6_world_hash_ok": m6.get("freeze_aggregate") == WORLD_HASH,
        "m5_world_hash_ok": m5.get("freeze_aggregate") == M5_HASH,
        "default_t2c_live_gate": default_gate,
        "ab_configuration_sha256": ab["configuration_sha256"],
        "c_configuration_sha256": ccfg["configuration_sha256"],
        "ok": all(
            [
                m6.get("ok"),
                m5.get("ok"),
                m6.get("freeze_aggregate") == WORLD_HASH,
                m5.get("freeze_aggregate") == M5_HASH,
                bench.get("ok"),
                paths.get("ok"),
                isolation.get("ok"),
                neo.get("ok"),
                pricing.get("ok"),
                budgets.get("ok"),
                default_gate is False,
            ]
        ),
    }
    dump(OUT / "preflight_report.json", report)
    if not report["ok"]:
        raise RuntimeError("M6.2 preflight failed; see artifacts/m6_2_run/preflight_report.json")
    return report


def embed_limits() -> BudgetLimits:
    return BudgetLimits(
        max_cumulative_usd=EMBED_LIMIT_USD,
        max_paid_requests=40,
        max_output_tokens=GEN_MAX_OUTPUT,
        max_retries=0,
    )


def exec_limits() -> BudgetLimits:
    return BudgetLimits(
        max_cumulative_usd=EXEC_LIMIT_USD,
        max_paid_requests=2500,
        max_output_tokens=GEN_MAX_OUTPUT,
        max_retries=0,
    )


def embed_ledger() -> UsageLedger:
    return UsageLedger.load(OUT / "ledgers" / "embed_usage.json")


def primary_ledger() -> UsageLedger:
    return UsageLedger.load(OUT / "ledgers" / "primary_usage.json")


def embed_rag_corpus(units: list[RagUnit], index_dir: Path, config: BaselineConfig) -> dict[str, Any]:
    client = EmbeddingClient(
        model=config.embedding_model,
        dimensions=config.embedding_dimensions,
        representation_version=config.representation_version,
        cache=config.cache,
        ledger=config.ledger,
        limits=config.limits,
        allow_paid_api=config.allow_paid_api,
        component_id="M62RAG",
        batch_size=2048,
    )
    planned = planned_corpus_batch_count(len(units), batch_size=2048)
    texts = [u.embedding_text for u in units]
    ids = [u.unit_id for u in units]
    try:
        vectors, diag = client.embed_texts(texts, document_ids=ids, purpose="corpus")
    except Exception as exc:  # noqa: BLE001
        config.ledger.record(
            document_id=f"embed:corpus:{index_dir.name}:failure",
            configuration_id=client.configuration_id,
            input_tokens=None,
            output_tokens=0,
            cached_input_tokens=0,
            estimated_cost_usd=0.0,
            uncertain=True,
            status="error",
            metadata={"error": str(exc)[:400], "note": "connection or provider failure"},
        )
        config.ledger.save()
        raise
    coll = build_collection(
        units,
        vectors,
        model=config.embedding_model,
        dimensions=config.embedding_dimensions,
        representation_version=config.representation_version,
    )
    save_collection(
        coll,
        index_dir,
        extra={
            "n_units": len(units),
            "planned_batches": planned,
            "embed_diagnostics": diag,
            "frozen_at": utcnow(),
        },
    )
    return {"planned": planned, "diagnostics": diag, "n_units": len(units)}


def build_indexes() -> dict[str, Any]:
    preflight = load_json(OUT / "preflight_report.json")
    if not preflight.get("ok"):
        raise RuntimeError("preflight not ok")
    ledger = embed_ledger()
    cache = ExtractionCache(root=OUT / "cache" / "embed")
    cfg = BaselineConfig(
        cache=cache,
        ledger=ledger,
        limits=embed_limits(),
        allow_paid_api=True,
        ledger_path=OUT / "ledgers" / "embed_usage.json",
        cache_root=OUT / "cache" / "embed",
        inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=GEN_MAX_OUTPUT),
    )
    spend_before = ledger.estimated_spend_usd
    a_units = build_raw_source_corpus(
        sources_root=M6_PATHS["observable_sources"],
        documents_dir=M6_PATHS["documents"],
        catalog_path=M6_PATHS["item_catalog"],
        system_id="A",
    )
    b_units = build_canonical_corpus(
        combined_graph_dir=M6_PATHS["combined_graph"],
        provenance_path=M6_PATHS["provenance"],
        catalog_path=M6_PATHS["item_catalog"],
        system_id="B",
    )
    assert not any("KNOWLEDGE_CARD" in u.embedding_text for u in a_units)
    assert not any("ground_truth" in u.embedding_text.lower() for u in a_units + b_units)
    a_man = write_corpus(a_units, OUT / "corpus_a")
    b_man = write_corpus(b_units, OUT / "corpus_b")
    a_index = embed_rag_corpus(a_units, OUT / "indexes" / "A", cfg)
    b_index = embed_rag_corpus(b_units, OUT / "indexes" / "B", cfg)

    entities, assertions, c3_report = build_index_collections(
        graph_dir=M6_PATHS["combined_graph"],
        catalog_path=M6_PATHS["item_catalog"],
        bundle_path=M6_PATHS["provenance"],
        freeze_path=M6_PATHS["freeze"],
    )
    c3_client = EmbeddingClient(
        model=DEFAULT_EMBEDDING_MODEL,
        dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
        representation_version=C3_REPRESENTATION_VERSION,
        cache=cache,
        ledger=ledger,
        limits=embed_limits(),
        allow_paid_api=True,
        component_id="SEM1",
        batch_size=2048,
    )
    try:
        ent_vecs, ent_diag = c3_client.embed_units(entities, purpose="corpus")
        as_vecs, as_diag = c3_client.embed_units(assertions, purpose="corpus")
    except Exception as exc:  # noqa: BLE001
        ledger.record(
            document_id="embed:corpus:C3:failure",
            configuration_id=c3_client.configuration_id,
            input_tokens=None,
            output_tokens=0,
            cached_input_tokens=0,
            estimated_cost_usd=0.0,
            uncertain=True,
            status="error",
            metadata={"error": str(exc)[:400]},
        )
        ledger.save()
        raise
    store = VectorStore(
        entities=build_c3_collection(
            entities,
            ent_vecs,
            name=IndexCollection.ENTITIES,
            dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
            embedding_model=DEFAULT_EMBEDDING_MODEL,
            extra_metadata={"world": "m6", "system": "C3"},
        ),
        assertions=build_c3_collection(
            assertions,
            as_vecs,
            name=IndexCollection.ASSERTIONS,
            dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
            embedding_model=DEFAULT_EMBEDDING_MODEL,
            extra_metadata={"world": "m6", "system": "C3"},
        ),
        freeze={
            "world_version": c3_report.freeze.get("world_version"),
            "aggregate_sha256": c3_report.freeze.get("aggregate_sha256"),
            "stage": c3_report.freeze.get("stage"),
        },
        notes=list(c3_report.notes) + list(c3_report.limitations),
    )
    if store.freeze.get("aggregate_sha256") != WORLD_HASH:
        raise RuntimeError("C3 index freeze identity is not the M6 world")
    save_vector_artifacts(
        store,
        OUT / "indexes" / "C3",
        entity_units=entities,
        assertion_units=assertions,
    )
    dump(OUT / "indexes" / "C3" / "build_report.json", {
        "representation_version": c3_report.representation_version,
        "index_schema_version": c3_report.index_schema_version,
        "freeze": c3_report.freeze,
        "entity_counts": c3_report.entity_counts,
        "assertion_count": c3_report.assertion_count,
        "total_units": c3_report.total_units,
        "span_validation": c3_report.span_validation,
        "runtime_paths": {k: portable_repo_path(v) for k, v in M6_PATHS.items()},
        "entity_embed": ent_diag,
        "assertion_embed": as_diag,
    })
    ledger.save()
    if ledger.estimated_spend_usd > EMBED_LIMIT_USD + 1e-9:
        raise RuntimeError("embedding spend exceeded USD 1.00 hard limit")
    manifest = {
        "built_at": utcnow(),
        "A": {"corpus": a_man, "index": a_index, "index_dir": portable_repo_path(OUT / "indexes" / "A")},
        "B": {"corpus": b_man, "index": b_index, "index_dir": portable_repo_path(OUT / "indexes" / "B")},
        "C3": {
            "entity_units": len(entities),
            "assertion_units": len(assertions),
            "total_units": len(entities) + len(assertions),
            "index_dir": portable_repo_path(OUT / "indexes" / "C3"),
            "freeze": store.freeze,
            "representation_version": C3_REPRESENTATION_VERSION,
        },
        "embedding_spend_usd_before": spend_before,
        "embedding_spend_usd_after": ledger.estimated_spend_usd,
        "embedding_paid_requests": ledger.paid_requests,
        "embedding_uncertain_events": ledger.uncertain_spend_events,
        "ab_configuration_sha256": frozen_ab_config()["configuration_sha256"],
        "runtime_paths": {k: portable_repo_path(v) for k, v in M6_PATHS.items()},
    }
    dump(OUT / "index_manifest.json", manifest)
    return manifest


def is_infra_error(exc: BaseException) -> bool:
    name = type(exc).__name__
    text = str(exc).lower()
    if name in {
        "APIConnectionError",
        "APITimeoutError",
        "ConnectError",
        "ServiceUnavailable",
        "SessionExpired",
    }:
        return True
    needles = (
        "connection error",
        "timed out",
        "timeout",
        "temporarily unavailable",
        "network is unreachable",
        "connection reset",
        "failed to establish",
    )
    return any(n in text for n in needles)


def outcome_path(system: str, question_id: str) -> Path:
    return OUT / "outcomes" / system / f"{question_id}.json"


def rag_config() -> BaselineConfig:
    ledger = primary_ledger()
    return BaselineConfig(
        cache=ExtractionCache(root=OUT / "cache" / "primary_rag"),
        ledger=ledger,
        limits=exec_limits(),
        allow_paid_api=True,
        ledger_path=OUT / "ledgers" / "primary_usage.json",
        cache_root=OUT / "cache" / "primary_rag",
        inference=LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=GEN_MAX_OUTPUT,
        ),
        max_context_tokens=DEFAULT_CONTEXT_TOKENS,
        top_k=DEFAULT_TOP_K,
        lexical_exact_id_boost=True,
    )


def execute_ab(system: str, questions: list[dict[str, str]]) -> dict[str, Any]:
    cfg = rag_config()
    index_dir = OUT / "indexes" / system
    consecutive_infra = 0
    done = 0
    skipped = 0
    failures = 0
    for q in questions:
        path = outcome_path(system, q["question_id"])
        if path.exists():
            skipped += 1
            continue
        t0 = time.perf_counter()
        try:
            outcome = answer_rag(
                question_id=q["question_id"],
                question_text=q["question"],
                system_id=system,
                index_dir=index_dir,
                config=cfg,
            )
            cfg.ledger.save()
            payload = outcome.to_dict()
            payload["configuration_sha256"] = frozen_ab_config()["configuration_sha256"]
            payload["runtime_input"] = {
                "question_id": q["question_id"],
                "question": q["question"],
                "system": system,
            }
            payload["cache_and_latency"] = {
                "embed": (outcome.retrieval or {}).get("embed"),
                "generation": (outcome.artifacts or {}).get("generation")
                or (outcome.raw_generation or {}),
                "end_to_end_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
            payload["executed_at"] = utcnow()
            dump(path, payload)
            consecutive_infra = 0
            done += 1
        except Exception as exc:  # noqa: BLE001
            failures += 1
            infra = is_infra_error(exc)
            dump(
                OUT / "interruptions" / f"{system}_{q['question_id']}.json",
                {
                    "question_id": q["question_id"],
                    "system": system,
                    "infrastructure": infra,
                    "error": str(exc)[:800],
                    "traceback": traceback.format_exc()[-2000:],
                    "at": utcnow(),
                },
            )
            if infra:
                consecutive_infra += 1
                cfg.ledger.record(
                    document_id=f"infra:{system}:{q['question_id']}",
                    configuration_id="m6.2-primary",
                    input_tokens=None,
                    output_tokens=None,
                    cached_input_tokens=0,
                    estimated_cost_usd=0.0,
                    uncertain=True,
                    status="error",
                    metadata={"error": str(exc)[:400], "kind": "infrastructure"},
                )
                cfg.ledger.save()
                if consecutive_infra >= 2:
                    raise RuntimeError(
                        f"systematic infrastructure failure during {system}; "
                        f"stopped before fabricating outcomes"
                    ) from exc
            else:
                consecutive_infra = 0
                raise
    return {"system": system, "written": done, "skipped_existing": skipped, "failures": failures}


def execute_graph(system: str, questions: list[dict[str, str]], driver: Any) -> dict[str, Any]:
    ledger = primary_ledger()
    limits = exec_limits()
    qa_ops = QALLMOps(
        inference=LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=GEN_MAX_OUTPUT,
        ),
        cache=ExtractionCache(root=OUT / "cache" / "primary_qa"),
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
    )
    context_cfg = ContextConfig(max_context_tokens=3500, token_estimator="chars_div_4")
    retrieval_cfg = RetrievalConfig(max_bom_depth=M6_BOM_DEPTH)
    vector_store = None
    sem_ops = None
    embed_client = None
    t2c_gen = None
    t2c_limits = None
    if system == "C3":
        vector_store = load_vector_store(OUT / "indexes" / "C3")
        if vector_store.freeze.get("aggregate_sha256") != WORLD_HASH:
            raise RuntimeError("loaded C3 index is not bound to M6 freeze")
        sem_ops = SemanticLLMOps(
            inference=LLMInferenceConfig(
                model=DEFAULT_MODEL_SNAPSHOT,
                reasoning_effort="none",
                max_output_tokens=1024,
            ),
            cache=ExtractionCache(root=OUT / "cache" / "primary_c3"),
            ledger=ledger,
            limits=limits,
            allow_paid_api=True,
        )
        embed_client = EmbeddingClient(
            model=DEFAULT_EMBEDDING_MODEL,
            dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
            representation_version=C3_REPRESENTATION_VERSION,
            cache=ExtractionCache(root=OUT / "cache" / "primary_c3_embed"),
            ledger=ledger,
            limits=limits,
            allow_paid_api=True,
            component_id="SEM1",
            batch_size=8,
        )
    if system == "C2":
        t2c_gen = CypherGenerator(
            config=TextToCypherConfig(
                cache=ExtractionCache(root=OUT / "cache" / "primary_t2c"),
                ledger=ledger,
                limits=limits,
                allow_paid_api=True,
                mode="paid",
            )
        )
        t2c_limits = ExecutionLimits(
            max_variable_length_depth=VALIDATOR_DEPTH_CEILING,
            allow_live_generated_execution=True,
        )

    def c1_selector(question: str, candidates: list[dict[str, Any]], known: list[dict[str, Any]]):
        parsed, _diag = qa_ops.select_operation(
            question, candidates=candidates, known_entities=known
        )
        return parsed

    consecutive_infra = 0
    done = 0
    skipped = 0
    try:
        for q in questions:
            path = outcome_path(system, q["question_id"])
            if path.exists():
                skipped += 1
                continue
            t0 = time.perf_counter()
            try:
                with driver.session(database=NEO4J_DB, default_access_mode=READ_ACCESS) as session:
                    kwargs: dict[str, Any] = {
                        "session": session,
                        "retrieval_config": retrieval_cfg,
                        "context_config": context_cfg,
                        "qa_llm_ops": qa_ops,
                    }
                    if system == "C1":
                        kwargs["simulated_selector"] = c1_selector
                        kwargs["structured_source"] = "llm"
                    elif system == "C2":
                        kwargs["t2c_generator"] = t2c_gen
                        kwargs["source_is_model_generated"] = True
                        kwargs["execution_limits"] = t2c_limits
                        kwargs["generator_max_variable_length_depth"] = M6_BOM_DEPTH
                    elif system == "C3":
                        kwargs["semantic_request"] = SemanticRetrievalRequest(
                            question=q["question"],
                            interpretation_mode=InterpretationMode.LLM,
                            selection_mode=SelectionMode.LLM_RELEVANCE,
                        )
                        kwargs["vector_store"] = vector_store
                        kwargs["embedding_client"] = embed_client
                        kwargs["llm_ops"] = sem_ops
                        kwargs["semantic_config"] = SemanticConfig(
                            cache=ExtractionCache(root=OUT / "cache" / "primary_c3"),
                            ledger=ledger,
                            limits=limits,
                            allow_paid_api=True,
                            mode="paid",
                        )
                    result = answer_graph(q["question"], STRATEGY[system], **kwargs)
                retrieval_before = (
                    result.retrieval_result.to_dict() if result.retrieval_result is not None else None
                )
                assembled = (
                    result.assembled_context.to_dict() if result.assembled_context is not None else None
                )
                retrieval_after = (
                    result.retrieval_result.to_dict() if result.retrieval_result is not None else None
                )
                mutation = retrieval_before != retrieval_after
                rendered = result.rendered.to_dict() if result.rendered is not None else None
                generation = result.generation.to_dict() if result.generation is not None else None
                payload = {
                    "schema_version": "m6.2-primary-outcome-1.0.0",
                    "question_id": q["question_id"],
                    "system_id": system,
                    "question_text": q["question"],
                    "configuration_sha256": frozen_c_config()["configuration_sha256"],
                    "runtime_input": {
                        "question_id": q["question_id"],
                        "question": q["question"],
                        "strategy": STRATEGY[system].value,
                    },
                    "interpretation_and_selection": result.retrieval_trace,
                    "complete_retrieval_result": retrieval_before,
                    "assembled_generation_context": assembled,
                    "context_size_and_truncation": None
                    if assembled is None
                    else {
                        "diagnostics": assembled.get("diagnostics"),
                        "truncation": assembled.get("truncation"),
                    },
                    "raw_generation": generation,
                    "validation": result.validation.to_dict() if result.validation else None,
                    "deterministic_fallback_status": None
                    if rendered is None
                    else {
                        "used_fallback": bool(
                            rendered.get("used_deterministic_fallback")
                            or (result.validation.used_deterministic_fallback if result.validation else False)
                            or rendered.get("presentation") == "deterministic_fallback"
                        ),
                        "presentation": rendered.get("presentation"),
                        "status": rendered.get("status"),
                    },
                    "final_answer_text": None
                    if rendered is None
                    else (rendered.get("text") or rendered.get("answer_text")),
                    "final_status": None if rendered is None else rendered.get("status"),
                    "rendered": rendered,
                    "qa_result": result.to_dict(),
                    "retrieval_mutated_by_assembly": mutation,
                    "usage": result.usage,
                    "diagnostics": result.diagnostics,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 3),
                    "ledger_spend_usd_after": ledger.estimated_spend_usd,
                    "executed_at": utcnow(),
                    "notes": [
                        "Final delivered answer is rendered.answer_text, not hidden computed results.",
                        "Complete retrieval result is stored before context truncation.",
                    ],
                }
                if mutation:
                    raise RuntimeError("context assembly mutated complete retrieval result")
                dump(path, payload)
                ledger.save()
                consecutive_infra = 0
                done += 1
            except Exception as exc:  # noqa: BLE001
                infra = is_infra_error(exc)
                dump(
                    OUT / "interruptions" / f"{system}_{q['question_id']}.json",
                    {
                        "question_id": q["question_id"],
                        "system": system,
                        "infrastructure": infra,
                        "error": str(exc)[:800],
                        "traceback": traceback.format_exc()[-2500:],
                        "at": utcnow(),
                    },
                )
                if infra:
                    consecutive_infra += 1
                    ledger.record(
                        document_id=f"infra:{system}:{q['question_id']}",
                        configuration_id="m6.2-primary",
                        input_tokens=None,
                        output_tokens=None,
                        cached_input_tokens=0,
                        estimated_cost_usd=0.0,
                        uncertain=True,
                        status="error",
                        metadata={"error": str(exc)[:400], "kind": "infrastructure"},
                    )
                    ledger.save()
                    if consecutive_infra >= 2:
                        raise RuntimeError(
                            f"systematic infrastructure failure during {system}; "
                            "stopped before fabricating outcomes"
                        ) from exc
                    continue
                consecutive_infra = 0
                raise
    finally:
        dump(
            OUT / "config" / "t2c_live_gate_status.json",
            {
                "allow_live_generated_execution_default": ExecutionLimits().allow_live_generated_execution,
                "restored_at": utcnow(),
                "c2_session_gate_was_enabled_only_in_runner": True,
            },
        )
    return {"system": system, "written": done, "skipped_existing": skipped}


def execute_primary() -> dict[str, Any]:
    if not (OUT / "index_manifest.json").exists():
        raise RuntimeError("indexes missing; run indexes stage first")
    questions = load_json(OUT / "runtime_questions.json")["questions"]
    isolation = scan_runtime_question_isolation(questions)
    if not isolation["ok"]:
        raise RuntimeError("runtime questions failed isolation scan")
    reports = []
    reports.append(execute_ab("A", questions))
    reports.append(execute_ab("B", questions))
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        reports.append(execute_graph("C1", questions, driver))
        reports.append(execute_graph("C2", questions, driver))
        reports.append(execute_graph("C3", questions, driver))
    finally:
        driver.close()
        dump(
            OUT / "config" / "t2c_live_gate_status.json",
            {
                "allow_live_generated_execution_default": ExecutionLimits().allow_live_generated_execution,
                "restored_at": utcnow(),
                "note": "Default ExecutionLimits gate remains False after C2 execution.",
            },
        )
    ledger = primary_ledger()
    if ledger.estimated_spend_usd > EXEC_LIMIT_USD + 1e-9:
        raise RuntimeError("primary execution spend exceeded USD 10.00 hard limit")
    summary = {"built_at": utcnow(), "systems": reports, "primary_spend_usd": ledger.estimated_spend_usd}
    dump(OUT / "execution_progress.json", summary)
    return summary


def status_counts() -> dict[str, Any]:
    questions = load_json(OUT / "runtime_questions.json")["questions"]
    qids = [q["question_id"] for q in questions]
    by_system: dict[str, Any] = {}
    missing = []
    extra = []
    mutation = []
    statuses: dict[str, dict[str, int]] = {}
    latencies: dict[str, list[float]] = {}
    for system in SYSTEMS:
        files = sorted((OUT / "outcomes" / system).glob("*.json")) if (OUT / "outcomes" / system).exists() else []
        ids = [p.stem for p in files]
        by_system[system] = {"n": len(ids), "ids": ids}
        for qid in qids:
            if qid not in ids:
                missing.append(f"{system}:{qid}")
        for qid in ids:
            if qid not in qids:
                extra.append(f"{system}:{qid}")
        statuses[system] = {}
        latencies[system] = []
        for path in files:
            data = load_json(path)
            status = str(data.get("final_status") or "missing_status")
            statuses[system][status] = statuses[system].get(status, 0) + 1
            latencies[system].append(float(data.get("latency_ms") or 0.0))
            if data.get("retrieval_mutated_by_assembly"):
                mutation.append(f"{system}:{path.stem}")
            if system in {"A", "B"}:
                ctx = data.get("context") or {}
                assembled = ctx.get("assembled") or {}
                computed = assembled.get("computed_results") or {}
                if computed:
                    mutation.append(f"{system}:{path.stem}:computed_results_nonempty")
    interruptions = []
    if (OUT / "interruptions").exists():
        interruptions = [p.name for p in sorted((OUT / "interruptions").glob("*.json"))]
    total = sum(by_system[s]["n"] for s in SYSTEMS)
    return {
        "n_outcomes": total,
        "expected": 200,
        "by_system": {s: by_system[s]["n"] for s in SYSTEMS},
        "status_counts": statuses,
        "missing": missing,
        "extra": extra,
        "assembly_mutation_flags": mutation,
        "interruptions": interruptions,
        "latency_ms": {
            s: {
                "n": len(latencies[s]),
                "sum": round(sum(latencies[s]), 3),
                "mean": round(sum(latencies[s]) / len(latencies[s]), 3) if latencies[s] else None,
                "max": round(max(latencies[s]), 3) if latencies[s] else None,
            }
            for s in SYSTEMS
        },
        "complete": total == 200 and not missing and not extra and not mutation,
    }


def integrity_after() -> dict[str, Any]:
    completeness = status_counts()
    m6 = verify_world_integrity(M6)
    m5 = verify_world_integrity(M5)
    bench = verify_benchmark_integrity()
    embed = UsageLedger.load(OUT / "ledgers" / "embed_usage.json")
    primary = UsageLedger.load(OUT / "ledgers" / "primary_usage.json")
    gate = ExecutionLimits().allow_live_generated_execution
    leftover_writes = None
    neo = probe_neo4j()
    leftover_writes = (neo.get("write_probe") or {}).get("leftover_probe_nodes")
    report = {
        "built_at": utcnow(),
        "completeness": completeness,
        "m6_world_integrity": m6,
        "m5_world_integrity": m5,
        "benchmark_integrity": bench,
        "m6_hash_unchanged": m6.get("freeze_aggregate") == WORLD_HASH and m6.get("ok"),
        "m5_hash_unchanged": m5.get("freeze_aggregate") == M5_HASH and m5.get("ok"),
        "embed_spend_usd": embed.estimated_spend_usd,
        "embed_paid_requests": embed.paid_requests,
        "embed_uncertain_events": embed.uncertain_spend_events,
        "primary_spend_usd": primary.estimated_spend_usd,
        "primary_paid_requests": primary.paid_requests,
        "primary_uncertain_events": primary.uncertain_spend_events,
        "embed_within_limit": embed.estimated_spend_usd <= EMBED_LIMIT_USD + 1e-9,
        "primary_within_limit": primary.estimated_spend_usd <= EXEC_LIMIT_USD + 1e-9,
        "combined_new_spend_usd": embed.estimated_spend_usd + primary.estimated_spend_usd,
        "combined_within_11": (embed.estimated_spend_usd + primary.estimated_spend_usd) <= 11.0 + 1e-9,
        "t2c_default_live_gate": gate,
        "t2c_gate_restored": gate is False,
        "neo4j": neo,
        "leftover_probe_nodes": leftover_writes,
        "ok": all(
            [
                completeness.get("complete"),
                m6.get("ok"),
                m5.get("ok"),
                bench.get("ok"),
                embed.estimated_spend_usd <= EMBED_LIMIT_USD + 1e-9,
                primary.estimated_spend_usd <= EXEC_LIMIT_USD + 1e-9,
                gate is False,
            ]
        ),
    }
    dump(OUT / "integrity_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage",
        choices=["preflight", "indexes", "execute", "integrity", "all"],
    )
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.stage in {"preflight", "all"}:
        report = run_preflight()
        print(json.dumps({"preflight_ok": report["ok"]}, indent=2))
    if args.stage in {"indexes", "all"}:
        manifest = build_indexes()
        print(json.dumps({"indexes": {
            "A": manifest["A"]["corpus"]["n_units"],
            "B": manifest["B"]["corpus"]["n_units"],
            "C3": manifest["C3"]["total_units"],
            "embed_spend": manifest["embedding_spend_usd_after"],
        }}, indent=2))
    if args.stage in {"execute", "all"}:
        summary = execute_primary()
        print(json.dumps(summary, indent=2, default=str))
    if args.stage in {"integrity", "all"}:
        report = integrity_after()
        print(json.dumps({"integrity_ok": report["ok"], "outcomes": report["completeness"]["n_outcomes"]}, indent=2))
        return 0 if report["ok"] or args.stage != "all" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
