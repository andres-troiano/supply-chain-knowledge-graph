#!/usr/bin/env python3
"""M6.3 controlled graph-expansion experiment.

Stages: preflight | generate | evaluate | all
Reuses captured C3 interpretation and seeds. Does not regenerate primary C3 answers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.m6_primary_score import load_identity_index, score_delivered_answer
from supply_chain_kg.evaluation.m6_seed_local import (
    assemble_seed_local_result,
    assembled_seed_local,
    full_condition_knowledge,
    knowledge_delta,
    leakage_report,
    parity_check,
    to_jsonable_result,
    upstream_state,
)
from supply_chain_kg.knowledge_extraction.budget import (
    BudgetLimits,
    UsageLedger,
    estimate_request_cost,
    estimate_tokens_from_text,
)
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT, PRICING_VERSION
from supply_chain_kg.qa.config import ANSWER_GENERATION_PROMPT_VERSION, ContextConfig
from supply_chain_kg.qa.llm_ops import ANSWER_SYSTEM, QALLMOps
from supply_chain_kg.qa.models import QAStrategy
from supply_chain_kg.qa.pipeline import answer_question
from supply_chain_kg.qa.prompts import answer_generation_prompt_bundle
from supply_chain_kg.text_to_cypher.models import ExecutionLimits

load_dotenv(REPO_ROOT / ".env")

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
RUN = REPO_ROOT / "artifacts" / "m6_2_run"
EVAL_FINAL = REPO_ROOT / "artifacts" / "m6_3_evaluation" / "final"
OUT = REPO_ROOT / "artifacts" / "m6_3_expansion"
WORLD_HASH = "6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2"
M5_HASH = "fbbdbf11cfa80c15d96abb109c61d91623182b794bbb0facbc5a1811c0acecc5"
BENCH_HASH = "ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe"
C_HASH = "112614ddedc27c3680b8667f5d9d5bf151511f19450bd44d6f9e703a25c698a0"
BUDGET_USD = 1.00
GEN_MAX_OUTPUT = 2048
APPROVED_SUBSET = [
    "M6Q-M01",
    "M6Q-M02",
    "M6Q-M07",
    "M6Q-S01",
    "M6Q-S02",
    "M6Q-S06",
    "M6Q-S12",
    "M6Q-E05",
    "M6Q-L06",
    "M6Q-M08",
]
NEO4J_URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
NEO4J_USER = os.environ.get("NEO4J_TEST_USER", "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")
NEO4J_DB = os.environ.get("NEO4J_TEST_DATABASE", "neo4j")
CONTEXT_CFG = ContextConfig(max_context_tokens=3500, token_estimator="chars_div_4")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_obj(obj: Any) -> str:
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def verify_world(world: Path, expected: str) -> dict[str, Any]:
    manifest = load_json(world / "integrity_manifest.json")
    freeze = load_json(world / "FREEZE.json")
    mismatches = []
    missing = []
    for rel, expected_hash in (manifest.get("files") or {}).items():
        path = world / rel
        if not path.is_file():
            missing.append(rel)
            continue
        if sha256_file(path) != expected_hash:
            mismatches.append(rel)
    return {
        "freeze_aggregate": freeze.get("aggregate_sha256"),
        "ok": freeze.get("aggregate_sha256") == expected
        and manifest.get("aggregate_sha256") == expected
        and not mismatches
        and not missing,
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
    }


def verify_benchmark() -> dict[str, Any]:
    freeze = load_json(BENCH / "BENCHMARK_FREEZE.json")
    files = freeze.get("files") or {}
    mismatches = [rel for rel, expected in files.items() if sha256_file(BENCH / rel) != expected]
    blob = "".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()
    recomputed = hashlib.sha256(blob).hexdigest()
    subset = load_json(BENCH / "expansion_subset.json")
    return {
        "ok": freeze.get("benchmark_aggregate_sha256") == BENCH_HASH
        and recomputed == BENCH_HASH
        and not mismatches
        and subset.get("question_ids") == APPROVED_SUBSET,
        "subset_ids": subset.get("question_ids"),
        "subset_matches_approved": subset.get("question_ids") == APPROVED_SUBSET,
        "n_mismatches": len(mismatches),
    }


def probe_graph(driver: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "uri": NEO4J_URI,
        "isolated_port": NEO4J_URI.endswith(":7688"),
        "dev_uri_rejected": "7687" not in NEO4J_URI,
        "t2c_live_gate_default": ExecutionLimits().allow_live_generated_execution is False,
    }
    if "7687" in NEO4J_URI or not NEO4J_URI.endswith("7688"):
        report["ok"] = False
        report["error"] = "refusing non-isolated Neo4j target"
        return report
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
            for rec in session.run("MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS c")
        }
        report["label_counts"] = labels
    expected = load_json(RUN / "preflight_report.json")["neo4j"]
    report["matches_m6_2_integrity_record"] = (
        report["live_nodes"] == expected.get("live_nodes")
        and report["live_rels"] == expected.get("live_rels")
        and report["label_counts"] == expected.get("label_counts")
    )
    report["ok"] = (
        report["read_ok"]
        and report["isolated_port"]
        and report["dev_uri_rejected"]
        and report["matches_m6_2_integrity_record"]
        and report["t2c_live_gate_default"]
    )
    return report


def c3_outcome_hashes() -> dict[str, str]:
    return {
        qid: sha256_file(RUN / "outcomes" / "C3" / f"{qid}.json") for qid in APPROVED_SUBSET
    }


def conservative_generation_cost(question: str, assembled, registry) -> dict[str, Any]:
    prompt = answer_generation_prompt_bundle(question, assembled, registry)
    user = json.dumps(prompt, ensure_ascii=False)
    est_in = estimate_tokens_from_text(ANSWER_SYSTEM + "\n" + user)
    est_cost = estimate_request_cost(
        input_tokens=est_in, max_output_tokens=GEN_MAX_OUTPUT, model=DEFAULT_MODEL_SNAPSHOT
    )
    return {
        "estimated_input_tokens": est_in,
        "max_output_tokens": GEN_MAX_OUTPUT,
        "conservative_estimated_cost_usd": est_cost,
        "prompt_chars": len(user),
    }


def applicability(outcome: dict[str, Any], parity: dict[str, Any], leak: dict[str, Any]) -> dict[str, Any]:
    interpretation = (upstream_state(outcome).get("interpretation") or {})
    reasons = []
    applicable = True
    if interpretation.get("unsupported"):
        applicable = False
        reasons.append("frozen_interpretation_unsupported")
    if not parity.get("upstream_match"):
        applicable = False
        reasons.append("upstream_parity_mismatch")
    if not leak.get("ok"):
        applicable = False
        reasons.append("seed_local_leakage_or_boundary_defect")
    if not outcome.get("final_answer_text"):
        applicable = False
        reasons.append("missing_captured_full_answer")
    limitations = []
    op = interpretation.get("structural_operation")
    if op == "claim_retrieval":
        limitations.append(
            "Captured full C3 used claim_retrieval and did not execute typed graph expansion. "
            "The captured full answer is reused without rerun."
        )
    if op == "fact_evidence" and not (upstream_state(outcome).get("seeds") or []):
        limitations.append(
            "Captured full C3 had no positive canonical seeds after epistemic filtering. "
            "The empty-seed outcome is retained as an applicable poor/empty result, not dropped."
        )
    if op in {"facility_production", "semantic_entity_discovery"}:
        limitations.append(
            "Captured full C3 expansion for this question is already local or 1-hop. "
            "The pair remains applicable; incremental expansion contribution may be small."
        )
    return {
        "applicable": applicable,
        "non_applicability_reasons": reasons,
        "limitations": limitations,
        "poor_or_empty_full_result": outcome.get("final_status") in {"empty_result", "generation_invalid"},
    }


def run_preflight(driver: Any) -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    questions = {q["question_id"]: q for q in load_json(BENCH / "proposed_questions.json")["questions"]}
    subset = load_json(BENCH / "expansion_subset.json")
    ccfg = load_json(RUN / "config" / "c_systems_config.json")
    integrity = {
        "m6_world": verify_world(M6, WORLD_HASH),
        "m5_world": verify_world(M5, M5_HASH),
        "benchmark": verify_benchmark(),
        "c_configuration_ok": ccfg.get("configuration_sha256") == C_HASH
        and sha256_obj({k: v for k, v in ccfg.items() if k != "configuration_sha256"}) == C_HASH,
        "primary_c3_hashes": c3_outcome_hashes(),
        "graph": probe_graph(driver),
        "openai_api_key_present": bool(os.environ.get("OPENAI_API_KEY")),
    }
    integrity["ok"] = (
        integrity["m6_world"]["ok"]
        and integrity["m5_world"]["ok"]
        and integrity["benchmark"]["ok"]
        and integrity["c_configuration_ok"]
        and integrity["graph"]["ok"]
    )
    pairs = []
    conservative_total = 0.0
    with driver.session(database=NEO4J_DB, default_access_mode=READ_ACCESS) as session:
        for qid in APPROVED_SUBSET:
            outcome = load_json(RUN / "outcomes" / "C3" / f"{qid}.json")
            result, knowledge = assemble_seed_local_result(session, outcome)
            assembled, registry = assembled_seed_local(
                result, question=outcome["question_text"], context_config=CONTEXT_CFG
            )
            assembled_dict = assembled.to_dict()
            retrieval_dict = to_jsonable_result(result)
            leak = leakage_report(assembled_dict, retrieval_dict)
            parity = parity_check(outcome, result)
            appl = applicability(outcome, parity, leak)
            full = full_condition_knowledge(outcome)
            cost = conservative_generation_cost(outcome["question_text"], assembled, registry)
            if appl["applicable"]:
                conservative_total += cost["conservative_estimated_cost_usd"]
            pair = {
                "question_id": qid,
                "question_text": outcome["question_text"],
                "applicability": appl,
                "parity": parity,
                "leakage": leak,
                "upstream": {
                    "interpretation": upstream_state(outcome)["interpretation"],
                    "selection": upstream_state(outcome)["selection"],
                    "seeds": upstream_state(outcome)["seeds"],
                    "n_matched_assertions": len(upstream_state(outcome)["matched_assertions"]),
                    "n_excluded_claims": len(upstream_state(outcome)["excluded_claims"]),
                },
                "seed_local_knowledge": knowledge,
                "full_knowledge": {
                    k: full[k]
                    for k in (
                        "fact_ids",
                        "n_facts",
                        "n_paths",
                        "n_evidence",
                        "computed_ids",
                        "aggregated_keys",
                        "assembled_bytes",
                        "assembled_tokens_estimate",
                        "final_status",
                    )
                },
                "knowledge_delta": knowledge_delta(full, knowledge),
                "seed_local_context": {
                    "assembled_bytes": (assembled_dict.get("diagnostics") or {}).get("assembled_context_bytes"),
                    "diagnostics": assembled_dict.get("diagnostics"),
                    "truncation": assembled_dict.get("truncation"),
                    "n_supporting_facts": len(assembled_dict.get("supporting_facts") or []),
                    "n_supporting_paths": len(assembled_dict.get("supporting_paths") or []),
                    "n_supporting_evidence": len(assembled_dict.get("supporting_evidence") or []),
                },
                "full_context": {
                    "assembled_bytes": full.get("assembled_bytes"),
                    "assembled_tokens_estimate": full.get("assembled_tokens_estimate"),
                    "truncation": full.get("truncation"),
                },
                "conservative_generation_cost": cost,
                "family": questions[qid]["family"],
            }
            pairs.append(pair)
            dump_json(OUT / "seed_local_contexts" / f"{qid}.json", {
                "question_id": qid,
                "retrieval_result": retrieval_dict,
                "assembled_generation_context": assembled_dict,
                "knowledge": knowledge,
                "leakage": leak,
            })
            dump_json(OUT / "full_condition_references" / f"{qid}.json", {
                "question_id": qid,
                "source_outcome": f"artifacts/m6_2_run/outcomes/C3/{qid}.json",
                "configuration_sha256": outcome.get("configuration_sha256"),
                "upstream": pair["upstream"],
                "full_knowledge": full,
                "final_answer_text": outcome.get("final_answer_text"),
                "final_status": outcome.get("final_status"),
                "note": "Captured primary C3 outcome reused as the full expansion condition. Not regenerated.",
            })
    report = {
        "built_at": utcnow(),
        "approved_subset": APPROVED_SUBSET,
        "frozen_subset": subset,
        "integrity": integrity,
        "n_subset": len(APPROVED_SUBSET),
        "n_applicable": sum(1 for p in pairs if p["applicability"]["applicable"]),
        "n_non_applicable": sum(1 for p in pairs if not p["applicability"]["applicable"]),
        "conservative_estimated_generation_cost_usd": round(conservative_total, 6),
        "budget_usd": BUDGET_USD,
        "budget_ok": conservative_total <= BUDGET_USD,
        "pairs": pairs,
        "stop_before_paid": (not integrity["ok"]) or conservative_total > BUDGET_USD or any(
            (not p["applicability"]["applicable"]) and p["applicability"]["non_applicability_reasons"]
            and "seed_local_leakage_or_boundary_defect" in p["applicability"]["non_applicability_reasons"]
            for p in pairs
        ),
    }
    dump_json(OUT / "experiment_config.json", {
        "schema": "m6.3-expansion-1.0.0",
        "generation_model": DEFAULT_MODEL_SNAPSHOT,
        "generation_prompt": ANSWER_GENERATION_PROMPT_VERSION,
        "generation_max_output_tokens": GEN_MAX_OUTPUT,
        "context_budget_tokens": 3500,
        "token_estimator": "chars_div_4",
        "pricing_version": PRICING_VERSION,
        "budget_usd": BUDGET_USD,
        "approved_subset": APPROVED_SUBSET,
        "full_condition": "captured_primary_c3",
        "seed_local_condition": "same_seeds_local_facts_no_multihop",
        "t2c_live_generated_execution": False,
        "no_new_embedding_or_interpretation_calls": True,
    })
    dump_json(OUT / "eligibility_parity_report.json", report)
    dump_json(OUT / "integrity_verification.json", integrity)
    return report


def run_generate(driver: Any, preflight: dict[str, Any]) -> dict[str, Any]:
    if preflight.get("stop_before_paid"):
        raise RuntimeError("preflight blocked paid execution")
    if not preflight.get("budget_ok"):
        raise RuntimeError("conservative budget exceeds USD 1.00")
    ledger = UsageLedger.load(OUT / "usage_ledger.json")
    limits = BudgetLimits(max_cumulative_usd=BUDGET_USD, max_paid_requests=20, max_output_tokens=GEN_MAX_OUTPUT)
    qa_ops = QALLMOps(
        inference=LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=GEN_MAX_OUTPUT,
        ),
        cache=ExtractionCache(root=OUT / "cache" / "seed_local_qa"),
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
    )
    generated = []
    with driver.session(database=NEO4J_DB, default_access_mode=READ_ACCESS) as session:
        for pair in preflight["pairs"]:
            qid = pair["question_id"]
            out_path = OUT / "seed_local_outcomes" / f"{qid}.json"
            if out_path.exists():
                generated.append(load_json(out_path))
                continue
            if not pair["applicability"]["applicable"]:
                payload = {
                    "question_id": qid,
                    "applicable": False,
                    "non_applicability_reasons": pair["applicability"]["non_applicability_reasons"],
                    "paid_calls": 0,
                }
                dump_json(out_path, payload)
                generated.append(payload)
                continue
            remaining = limits.max_cumulative_usd - ledger.estimated_spend_usd
            conservative = pair["conservative_generation_cost"]["conservative_estimated_cost_usd"]
            if conservative > remaining + 1e-12:
                raise RuntimeError(f"budget would be exceeded before {qid}")
            outcome = load_json(RUN / "outcomes" / "C3" / f"{qid}.json")
            result, knowledge = assemble_seed_local_result(session, outcome)
            t0 = time.perf_counter()
            qa = answer_question(
                outcome["question_text"],
                QAStrategy.SEMANTIC_GRAPHRAG,
                retrieval_result=result,
                context_config=CONTEXT_CFG,
                qa_llm_ops=qa_ops,
            )
            latency_ms = (time.perf_counter() - t0) * 1000
            rendered = qa.rendered.to_dict() if qa.rendered is not None else None
            generation = qa.generation.to_dict() if qa.generation is not None else None
            assembled = qa.assembled_context.to_dict() if qa.assembled_context is not None else None
            payload = {
                "schema_version": "m6.3-expansion-seed-local-1.0.0",
                "question_id": qid,
                "condition": "seed_local",
                "question_text": outcome["question_text"],
                "upstream": pair["upstream"],
                "knowledge": knowledge,
                "assembled_generation_context": assembled,
                "raw_generation": generation,
                "validation": qa.validation.to_dict() if qa.validation else None,
                "final_answer_text": None if rendered is None else rendered.get("text") or rendered.get("answer"),
                "final_status": None if rendered is None else rendered.get("status"),
                "rendered": rendered,
                "diagnostics": qa.diagnostics,
                "latency_ms": round(latency_ms, 3),
                "generation_diag": (qa.diagnostics or {}).get("generation"),
                "ledger_spend_usd_after": ledger.estimated_spend_usd,
            }
            dump_json(out_path, payload)
            generated.append(payload)
            ledger.save()
    summary = {
        "generated_at": utcnow(),
        "n_outcomes": len(generated),
        "paid_requests": ledger.paid_requests,
        "estimated_spend_usd": ledger.estimated_spend_usd,
        "uncertain_spend_events": ledger.uncertain_spend_events,
        "budget_usd": BUDGET_USD,
    }
    dump_json(OUT / "generation_summary.json", summary)
    ledger.save()
    return summary


def apply_s09_if_needed(question: dict[str, Any]) -> dict[str, Any]:
    if question["question_id"] != "M6Q-S09":
        return question
    overlay = load_json(
        REPO_ROOT / "artifacts" / "m6_3_evaluation" / "reference_overlays" / "M6Q-S09-R-source-erratum-v1.json"
    )
    updated = dict(question)
    updated["scoring"] = {
        "type": "pair_of_sets",
        "produced": list(overlay["scoring_overlay"]["produced"]),
        "intersection_pending": list(overlay["scoring_overlay"]["intersection_pending"]),
    }
    return updated


def mechanism_notes(qid: str, full_score: dict[str, Any], local_score: dict[str, Any], pair: dict[str, Any]) -> str:
    delta = pair.get("knowledge_delta") or {}
    extra = delta.get("facts_only_in_full") or []
    op = ((pair.get("upstream") or {}).get("interpretation") or {}).get("structural_operation")
    if not pair["applicability"]["applicable"]:
        return "Non-applicable pair."
    if full_score.get("strict_success") and not local_score.get("strict_success"):
        if extra or (pair.get("full_knowledge") or {}).get("n_paths"):
            return "Full condition succeeded where seed-local failed; expanded facts or paths were available only in the full condition."
        return "Full condition succeeded where seed-local failed; inspect generation despite overlapping local knowledge."
    if local_score.get("strict_success") and not full_score.get("strict_success"):
        return "Seed-local succeeded where full failed; extra expansion context may have distracted generation or the full answer omitted required content."
    if full_score.get("strict_success") and local_score.get("strict_success"):
        return "Both conditions succeeded; local knowledge was sufficient for this delivered answer."
    if extra:
        return "Both failed; expansion added facts that did not produce a successful delivered answer, or generation failed despite retrieved knowledge."
    if op == "claim_retrieval":
        return "Both failed or remained limited; captured full condition did not perform typed expansion."
    seeds = ((pair.get("upstream") or {}).get("seeds") or [])
    if not seeds:
        return "Both conditions inherited empty or filtered seeds; expansion could not add seed-conditioned structure."
    return "Both failed; local knowledge and expansion did not yield a strict success."


def run_evaluate(preflight: dict[str, Any]) -> dict[str, Any]:
    questions = {q["question_id"]: q for q in load_json(BENCH / "proposed_questions.json")["questions"]}
    final_scores = {
        (row["question_id"], row["system_id"]): row
        for row in load_json(EVAL_FINAL / "deterministic_scores.json")["scores"]
    }
    index = load_identity_index()
    rows = []
    pending = []
    for pair in preflight["pairs"]:
        qid = pair["question_id"]
        question = apply_s09_if_needed(questions[qid])
        full_outcome = load_json(RUN / "outcomes" / "C3" / f"{qid}.json")
        local_outcome = load_json(OUT / "seed_local_outcomes" / f"{qid}.json")
        full_primary = final_scores[(qid, "C3")]
        local_score = None
        if local_outcome.get("applicable") is False:
            pair_class = "non_applicable"
        else:
            local_score = score_delivered_answer(
                question=question,
                outcome={
                    "system_id": "C3_seed_local",
                    "final_answer_text": local_outcome.get("final_answer_text") or "",
                    "final_status": local_outcome.get("final_status"),
                },
                index=index,
                response_id=f"{qid}::C3_seed_local",
            ).to_dict()
            if local_score.get("needs_human_review"):
                pending.append(
                    {
                        "question_id": qid,
                        "condition": "seed_local",
                        "reason": local_score.get("review_reason"),
                        "delivered_text": local_outcome.get("final_answer_text"),
                    }
                )
            if full_primary.get("strict_success") and local_score.get("strict_success"):
                pair_class = "both_succeed"
            elif full_primary.get("strict_success") and not local_score.get("strict_success"):
                pair_class = "full_succeeds_seed_local_fails"
            elif local_score.get("strict_success") and not full_primary.get("strict_success"):
                pair_class = "seed_local_succeeds_full_fails"
            elif local_score.get("needs_human_review"):
                pair_class = "pending_judgment"
            else:
                pair_class = "both_fail"
        rows.append(
            {
                "question_id": qid,
                "applicable": pair["applicability"]["applicable"],
                "pair_class": pair_class,
                "full_primary_score": {
                    "strict_success": full_primary.get("strict_success"),
                    "rubric_score": full_primary.get("rubric_score"),
                    "diagnostic_class": full_primary.get("diagnostic_class"),
                    "set_metrics": full_primary.get("set_metrics"),
                    "preserved_from": "artifacts/m6_3_evaluation/final/deterministic_scores.json",
                },
                "seed_local_score": local_score,
                "full_answer": full_outcome.get("final_answer_text"),
                "seed_local_answer": local_outcome.get("final_answer_text"),
                "seed_local_status": local_outcome.get("final_status"),
                "cost": (local_outcome.get("generation_diag") or {}),
                "latency_ms": local_outcome.get("latency_ms"),
                "context": {
                    "seed_local": pair.get("seed_local_context"),
                    "full": pair.get("full_context"),
                },
                "knowledge_delta": pair.get("knowledge_delta"),
                "mechanism": mechanism_notes(qid, full_primary, local_score or {}, pair),
                "limitations": pair["applicability"].get("limitations"),
            }
        )
    counts = {
        "full_succeeds_seed_local_fails": 0,
        "seed_local_succeeds_full_fails": 0,
        "both_succeed": 0,
        "both_fail": 0,
        "pending_judgment": 0,
        "non_applicable": 0,
    }
    for row in rows:
        counts[row["pair_class"]] += 1
    comparable = [row for row in rows if row["pair_class"] != "non_applicable"]
    evaluation = {
        "evaluated_at": utcnow(),
        "denominator_subset": 10,
        "n_comparable_pairs": len(comparable),
        "pair_counts": counts,
        "pending_judgments": pending,
        "status": "preliminary_pending_owner_review" if pending else "complete_no_pending_semantic_judgments",
        "rows": rows,
        "no_significance_testing": True,
        "no_population_inference": True,
    }
    dump_json(OUT / "evaluation_results.json", evaluation)
    dump_json(
        OUT / "paired_comparison.json",
        {
            "denominator_policy": "Original ten-question subset is the accounting denominator.",
            "n_subset": 10,
            "n_comparable_pairs": len(comparable),
            "counts": counts,
            "pairs": [
                {
                    "question_id": row["question_id"],
                    "pair_class": row["pair_class"],
                    "full_strict_success": row["full_primary_score"]["strict_success"],
                    "seed_local_strict_success": None
                    if row["seed_local_score"] is None
                    else row["seed_local_score"].get("strict_success"),
                    "mechanism": row["mechanism"],
                }
                for row in rows
            ],
        },
    )
    dump_json(OUT / "pending_human_judgments.json", {"n": len(pending), "items": pending})
    return evaluation


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["preflight", "generate", "evaluate", "all"], default="all")
    args = parser.parse_args()
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        preflight = None
        if args.stage in {"preflight", "all"}:
            preflight = run_preflight(driver)
            print(json.dumps({
                "preflight_ok": preflight["integrity"]["ok"],
                "n_applicable": preflight["n_applicable"],
                "budget_ok": preflight["budget_ok"],
                "conservative_cost": preflight["conservative_estimated_generation_cost_usd"],
                "stop_before_paid": preflight["stop_before_paid"],
            }, indent=2))
            if args.stage == "preflight":
                return
        if preflight is None:
            preflight = load_json(OUT / "eligibility_parity_report.json")
        if args.stage in {"generate", "all"}:
            summary = run_generate(driver, preflight)
            print(json.dumps(summary, indent=2))
            if args.stage == "generate":
                return
        if args.stage in {"evaluate", "all"}:
            evaluation = run_evaluate(preflight)
            print(json.dumps({
                "status": evaluation["status"],
                "pair_counts": evaluation["pair_counts"],
                "n_pending": len(evaluation["pending_judgments"]),
            }, indent=2))
    finally:
        driver.close()


if __name__ == "__main__":
    main()
