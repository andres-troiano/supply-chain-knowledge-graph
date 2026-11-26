#!/usr/bin/env python3
"""Authorized M5.4b real-model question-answering pilot (bounded paid calls).

Requires:
  - OPENAI_API_KEY
  - neo4j-test :7688 with frozen M5.0
  - For Text-to-Cypher live execution: server read-only overlay after materialization
  - Explicit --authorize-paid-pilot

Does not regenerate corpus embeddings. Does not modify development DB.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT, get_pricing
from supply_chain_kg.qa.config import (
    DEFAULT_QA_CACHE,
    DEFAULT_QA_LEDGER,
    ContextConfig,
    GenerationConfig,
    RetrievalConfig,
    ensure_qa_dirs,
)
from supply_chain_kg.qa.deserialize import retrieval_result_from_dict
from supply_chain_kg.qa.llm_ops import QALLMOps
from supply_chain_kg.qa.models import AnswerStatus, QAStrategy
from supply_chain_kg.qa.pilot_cases import (
    e2e_cases,
    expected_answers_payload,
    generation_only_cases,
)
from supply_chain_kg.qa.pipeline import answer_question
from supply_chain_kg.qa.structured import (
    gather_entity_candidates,
    select_and_retrieve_structured,
)
from supply_chain_kg.retrieval.entities import retrieve_entity
from supply_chain_kg.retrieval.evidence import retrieve_fact_evidence
from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.retrieval.operations import retrieve_exposed_orders
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.config import DEFAULT_SEM_CACHE
from supply_chain_kg.semantic.interpret import interpret_explicit
from supply_chain_kg.semantic.llm_ops import SemanticLLMOps
from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SeedType,
    SelectionMode,
    SemanticRetrievalRequest,
    StructuralOperation,
)
from supply_chain_kg.semantic.vectors import load_vector_store
from supply_chain_kg.text_to_cypher.config import (
    DEFAULT_T2C_CACHE,
    TextToCypherConfig,
)
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import ExecutionLimits, KnownEntity
from supply_chain_kg.text_to_cypher.readonly_safety import probe_server_readonly

OUT = REPO_ROOT / "retrieval_output" / "qa" / "pilot_m5_4"
ARTIFACTS = REPO_ROOT / "artifacts" / "m5_4_pilot"
INDEX = REPO_ROOT / "artifacts" / "m5_3_pilot" / "real_v1_index"
URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)
USD_CEILING = 2.0
COMPOSE_BASE = REPO_ROOT / "docker-compose.yml"
COMPOSE_RO = REPO_ROOT / "docker-compose.t2c-readonly.override.yml"


def _write(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(obj), indent=2) + "\n", encoding="utf-8")


def _ledger_summary(ledger: UsageLedger) -> dict:
    by_kind: dict[str, int] = {}
    tokens_in = tokens_out = 0
    for e in ledger.entries:
        kind = (e.get("metadata") or {}).get("kind") or "unknown"
        by_kind[kind] = by_kind.get(kind, 0) + 1
        tokens_in += int(e.get("input_tokens") or 0)
        tokens_out += int(e.get("output_tokens") or 0)
    return {
        "estimated_spend_usd": ledger.estimated_spend_usd,
        "paid_requests": ledger.paid_requests,
        "by_kind": by_kind,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "model": ledger.model,
    }


def capture_generation_sources(session) -> dict[str, dict]:
    """Capture live RetrievalResults used by generation-only cases (writable DB OK)."""
    captures: dict[str, dict] = {}
    exposure = retrieve_exposed_orders(
        session,
        "GINC-013",
        max_bom_depth=10,
        context_limits=ContextLimits(
            include_paths=True,
            include_provenance=True,
            include_non_accepted=True,
            max_explained_entities=8,
            max_paths_per_entity=1,
        ),
    )
    captures["GINC-013_exposure"] = exposure.to_dict()
    fact = retrieve_fact_evidence(
        session,
        fact_id="FACT-GFAC-000301-GITM-0134-PRODUCES",
        include_non_accepted=True,
        attribute_name="lead_time_days",
    )
    captures["fact_evidence_lead_time"] = fact  # already dict
    entity = retrieve_entity(
        session,
        entity_type="Incident",
        entity_id="DOCINC-GDOC007-EV1",
        include_attribute_provenance=True,
    )
    captures["entity_unknown_attrs"] = entity.to_dict()
    return captures


def load_rr_from_hint(hint: str, captures: dict[str, dict]):
    if hint.startswith("captured:"):
        key = hint.split(":", 1)[1]
        return retrieval_result_from_dict(captures[key])
    path = REPO_ROOT / hint
    raw = json.loads(path.read_text(encoding="utf-8"))
    result_dict = raw["result"] if "result" in raw else raw
    return retrieval_result_from_dict(result_dict)


def assess_case(case, qa_result, *, expected: dict | None = None) -> dict:
    rendered = qa_result.rendered
    gen = qa_result.generation
    val = qa_result.validation
    notes = list(case.expected_notes)
    assessment = {
        "retrieval_assessment": "not_assessed",
        "context_assessment": "not_assessed",
        "raw_generation_assessment": "not_assessed",
        "final_answer_assessment": "not_assessed",
        "citation_assessment": "not_assessed",
        "fallback_or_limitation": None,
        "notes": notes,
    }
    if case.mode == "generation_only" and not case.requires_answer_generation:
        assessment["retrieval_assessment"] = "prior_abstention_or_failure_preserved"
        assessment["final_answer_assessment"] = (
            "deterministic_non_answer"
            if rendered and rendered.presentation == "deterministic_non_answer"
            else "check_manually"
        )
        assessment["fallback_or_limitation"] = "no_answer_generation_call"
        return assessment

    if qa_result.assembled_context is not None:
        trunc = qa_result.assembled_context.truncation or {}
        assessment["context_assessment"] = (
            "truncated_disclosed"
            if trunc.get("result_ids_truncated") or trunc.get("budget_limitation")
            else "retained"
        )
    if gen is not None and val is not None:
        assessment["citation_assessment"] = (
            "refs_valid" if val.references_valid else "refs_invalid"
        )
        assessment["raw_generation_assessment"] = (
            "schema_ok" if val.schema_valid and val.references_valid else "validation_issues"
        )
        if val.used_deterministic_fallback:
            assessment["fallback_or_limitation"] = "deterministic_fallback_used"
            assessment["final_answer_assessment"] = "fallback_rendered"
        else:
            assessment["final_answer_assessment"] = "generated_rendered"
        # Soft semantic notes for known cases
        text = (rendered.text if rendered else "") + " " + (gen.answer or "")
        if case.case_id == "G02":
            if "23" in text and "9" in text:
                assessment["raw_generation_assessment"] = "distinguishes_canonical_and_alternate"
            else:
                assessment["raw_generation_assessment"] = "may_miss_23_vs_9_distinction"
                assessment["notes"].append("uncertain: verify 23 vs 9 distinction manually")
        if case.case_id in {"G01", "G08"}:
            counts = (qa_result.assembled_context.computed_results or {}).get("counts") or {}
            n = counts.get("distinct_order_count")
            if n is not None and str(n) in text:
                assessment["raw_generation_assessment"] = "preserves_count"
            if case.case_id == "G08" and "exhaustive" in text.lower() and "not" not in text.lower():
                assessment["notes"].append("possible_unsupported_exhaustiveness_claim")
        if case.case_id == "G06":
            if any(w in text.lower() for w in ("reject", "not accepted", "non-accepted", "denied", "not established")):
                assessment["raw_generation_assessment"] = "non_accepted_signaled"
            else:
                assessment["notes"].append("uncertain: verify non-accepted claim framing")
        if case.case_id == "G05":
            if "unknown" in text.lower() or "not establish" in text.lower() or "complet" in text.lower():
                assessment["raw_generation_assessment"] = "completeness_limitation_mentioned"
    if qa_result.retrieval_result is not None:
        assessment["retrieval_assessment"] = (
            "result_present" if qa_result.retrieval_result.answer.found else "empty_or_not_found"
        )
    elif qa_result.retrieval_trace.get("selection_failed") or qa_result.retrieval_trace.get(
        "structured_selection"
    ):
        assessment["retrieval_assessment"] = "selection_abstained_or_failed"
        assessment["final_answer_assessment"] = "deterministic_non_answer"
    return assessment


def enable_readonly() -> dict:
    cmd = [
        "docker",
        "compose",
        "-f",
        str(COMPOSE_BASE),
        "-f",
        str(COMPOSE_RO),
        "up",
        "-d",
        "neo4j-test",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    return {
        "action": "enable_readonly_overlay",
        "returncode": proc.returncode,
        "stdout": proc.stdout[-2000:],
        "stderr": proc.stderr[-2000:],
    }


def disable_readonly() -> dict:
    cmd = [
        "docker",
        "compose",
        "-f",
        str(COMPOSE_BASE),
        "up",
        "-d",
        "neo4j-test",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    return {
        "action": "restore_writable_neo4j_test",
        "returncode": proc.returncode,
        "stdout": proc.stdout[-2000:],
        "stderr": proc.stderr[-2000:],
    }


def wait_bolt(timeout_s: float = 90.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            d = GraphDatabase.driver(URI, auth=AUTH)
            with d.session(database="neo4j", default_access_mode=READ_ACCESS) as s:
                s.run("RETURN 1 AS ok").single()
            d.close()
            return True
        except Exception:
            time.sleep(2)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorize-paid-pilot", action="store_true")
    parser.add_argument("--skip-readonly", action="store_true", help="Skip T2C live E2E if RO unavailable")
    args = parser.parse_args()
    if not args.authorize_paid_pilot:
        print("Refusing: pass --authorize-paid-pilot after owner authorization.", file=sys.stderr)
        return 2
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY missing", file=sys.stderr)
        return 2

    ensure_qa_dirs()
    OUT.mkdir(parents=True, exist_ok=True)
    pricing = get_pricing(DEFAULT_MODEL_SNAPSHOT)
    print(json.dumps({"model": DEFAULT_MODEL_SNAPSHOT, "pricing_version": pricing.version, "source": pricing.source}, indent=2))

    # Shared ledger for all paid components
    if DEFAULT_QA_LEDGER.exists():
        DEFAULT_QA_LEDGER.unlink()
    ledger = UsageLedger(path=DEFAULT_QA_LEDGER, model=DEFAULT_MODEL_SNAPSHOT)
    ledger.save()
    limits = BudgetLimits(max_cumulative_usd=USD_CEILING, max_paid_requests=80)
    qa_cache = ExtractionCache(DEFAULT_QA_CACHE)
    inference = LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=1200)
    qa_ops = QALLMOps(
        inference=inference,
        cache=qa_cache,
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
    )

    security: dict = {"steps": []}
    driver = GraphDatabase.driver(URI, auth=AUTH)

    # Ensure M5.0 present while writable
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
    if facts != 1620:
        print("Rematerializing M5.0 before pilot...")
        subprocess.run(
            [sys.executable, "-m", "supply_chain_kg.evaluation.m5_world.closure", "--materialize"],
            check=True,
            cwd=str(REPO_ROOT),
        )

    with driver.session(database="neo4j") as session:
        captures = capture_generation_sources(session)
    _write(OUT / "captured_retrievals.json", {k: {"operation": v.get("answer", {}).get("operation"), "found": v.get("answer", {}).get("found"), "payload_keys": list((v.get("answer") or {}).get("payload") or {})} for k, v in captures.items()})
    # Persist full captures for artifacts (large)
    captures_dir = OUT / "captures"
    captures_dir.mkdir(exist_ok=True)
    for k, v in captures.items():
        _write(captures_dir / f"{k}.json", v)

    g01_count = captures["GINC-013_exposure"]["answer"]["payload"].get("distinct_order_count")
    print(f"Captured GINC-013 exposure distinct_order_count={g01_count}")

    results: list[dict] = []
    _write(OUT / "expected_answers.json", expected_answers_payload())

    # ---------- Generation-only ----------
    for case in generation_only_cases():
        print(f"=== {case.case_id} generation-only ===")
        hint = case.artifact_hint or ""
        if case.extras.get("reuse_capture") == "G01":
            rr = retrieval_result_from_dict(captures["GINC-013_exposure"])
        else:
            rr = load_rr_from_hint(hint, captures)
        ctx_cfg = ContextConfig(
            max_result_ids_in_context=int(case.extras.get("max_result_ids_in_context") or 40)
        )
        t0 = time.perf_counter()
        if not case.requires_answer_generation:
            qa = answer_question(
                case.question,
                case.strategy,
                retrieval_result=rr,
                context_config=ctx_cfg,
                skip_generation=True,
            )
            # Force deterministic non-answer presentation based on prior retrieval status
            from supply_chain_kg.qa.render import render_non_answer

            qa.rendered = render_non_answer(
                status=AnswerStatus.ABSTAINED_UNRESOLVED
                if "unresolved" in (rr.query.generation_status or "")
                else AnswerStatus.ABSTAINED_UNSUPPORTED,
                message=(
                    f"Prior retrieval status={rr.query.generation_status}; "
                    f"validation={rr.coverage.validation_outcome}; "
                    f"execution={rr.coverage.execution_outcome}. "
                    "No answer-generation call was made."
                ),
                qualifications=list(rr.answer.qualifications or []),
            )
        else:
            qa = answer_question(
                case.question,
                case.strategy,
                retrieval_result=rr,
                context_config=ctx_cfg,
                qa_llm_ops=qa_ops,
                generation_config=GenerationConfig(allow_paid_api=True, mode="live"),
            )
        wall = round((time.perf_counter() - t0) * 1000, 3)
        entry = {
            "case_id": case.case_id,
            "mode": case.mode,
            "strategy": case.strategy,
            "category": case.category,
            "question": case.question,
            "wall_ms": wall,
            "qa": qa.to_dict(),
            "assessment": assess_case(case, qa),
            "ledger": _ledger_summary(ledger),
        }
        results.append(entry)
        _write(OUT / f"{case.case_id}.json", entry)
        print(f"  spend={ledger.estimated_spend_usd:.6f} paid={ledger.paid_requests}")
        if ledger.estimated_spend_usd >= USD_CEILING:
            print("Budget exhausted; stopping.")
            break

    # ---------- E2E structured (writable OK) ----------
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        for case in e2e_cases():
            if case.strategy != "structured":
                continue
            print(f"=== {case.case_id} e2e structured ===")
            t0 = time.perf_counter()
            candidates, known_ok, _ = gather_entity_candidates(session, case.question)
            selection, sel_diag = qa_ops.select_operation(
                case.question, candidates=candidates, known_entities=known_ok
            )
            qa = answer_question(
                case.question,
                QAStrategy.STRUCTURED,
                session=session,
                simulated_selection=selection,
                retrieval_config=RetrievalConfig(include_paths=True, include_provenance=True),
                context_config=ContextConfig(max_result_ids_in_context=25),
                qa_llm_ops=qa_ops if case.requires_answer_generation else None,
                skip_generation=not case.requires_answer_generation,
                generation_config=GenerationConfig(allow_paid_api=True, mode="live"),
            )
            qa.retrieval_trace["op_select_diagnostics"] = sel_diag
            wall = round((time.perf_counter() - t0) * 1000, 3)
            entry = {
                "case_id": case.case_id,
                "mode": case.mode,
                "strategy": case.strategy,
                "category": case.category,
                "question": case.question,
                "wall_ms": wall,
                "qa": qa.to_dict(),
                "assessment": assess_case(case, qa),
                "ledger": _ledger_summary(ledger),
            }
            results.append(entry)
            _write(OUT / f"{case.case_id}.json", entry)
            print(f"  spend={ledger.estimated_spend_usd:.6f} paid={ledger.paid_requests}")

    # ---------- Security preflight + T2C E2E ----------
    print("=== Security preflight for Text-to-Cypher ===")
    # Probe current state
    with driver.session(database="neo4j") as session:
        probe_before = probe_server_readonly(session)
    security["probe_before_overlay"] = probe_before
    security["steps"].append(enable_readonly())
    if not wait_bolt():
        print("Bolt not ready after readonly overlay", file=sys.stderr)
        security["steps"].append(disable_readonly())
        wait_bolt()
        _write(OUT / "security_preflight.json", security)
        if not args.skip_readonly:
            return 3
    with driver.session(database="neo4j") as session:
        probe = probe_server_readonly(session)
    security["readonly_probe"] = probe
    _write(OUT / "security_preflight.json", security)
    if not probe.get("write_rejected"):
        print("Read-only probe failed; skipping live T2C E2E.", file=sys.stderr)
        security["steps"].append(disable_readonly())
        wait_bolt()
        if not args.skip_readonly:
            # Still continue other strategies? Spec says stop before live-generated execution
            print("Continuing without T2C live E2E.")
        t2c_ok = False
    else:
        t2c_ok = True
        print("Server read-only verified.")

    if t2c_ok:
        t2c_cache = ExtractionCache(DEFAULT_T2C_CACHE)
        t2c_cfg = TextToCypherConfig(
            mode="paid",
            allow_paid_api=True,
            inference=inference,
            cache=t2c_cache,
            ledger=ledger,
            limits=limits,
        )
        generator = CypherGenerator(config=t2c_cfg)
        exec_limits = ExecutionLimits(allow_live_generated_execution=True)
        with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
            for case in e2e_cases():
                if case.strategy != "text_to_cypher":
                    continue
                print(f"=== {case.case_id} e2e text_to_cypher ===")
                known = None
                if case.extras.get("known_facility"):
                    known = [
                        KnownEntity(
                            entity_type="Facility",
                            entity_id=case.extras["known_facility"],
                        )
                    ]
                if case.extras.get("known_incident"):
                    known = [
                        KnownEntity(
                            entity_type="Incident",
                            entity_id=case.extras["known_incident"],
                        )
                    ]
                t0 = time.perf_counter()
                # Direct pipeline with live gate, then assemble+generate via answer_question
                from supply_chain_kg.text_to_cypher.pipeline import retrieve_text_to_cypher

                rr = retrieve_text_to_cypher(
                    session,
                    case.question,
                    known_entities=known,
                    generator=generator,
                    source_is_model_generated=True,
                    execution_limits=exec_limits,
                    context_limits=ContextLimits(include_paths=False, include_provenance=True),
                )
                qa = answer_question(
                    case.question,
                    QAStrategy.TEXT_TO_CYPHER,
                    retrieval_result=rr,
                    context_config=ContextConfig(max_result_ids_in_context=30),
                    qa_llm_ops=qa_ops if case.requires_answer_generation and rr.answer.found else None,
                    skip_generation=not (
                        case.requires_answer_generation and rr.answer.found
                    ),
                    generation_config=GenerationConfig(allow_paid_api=True, mode="live"),
                )
                wall = round((time.perf_counter() - t0) * 1000, 3)
                entry = {
                    "case_id": case.case_id,
                    "mode": case.mode,
                    "strategy": case.strategy,
                    "category": case.category,
                    "question": case.question,
                    "wall_ms": wall,
                    "qa": qa.to_dict(),
                    "assessment": assess_case(case, qa),
                    "ledger": _ledger_summary(ledger),
                }
                results.append(entry)
                _write(OUT / f"{case.case_id}.json", entry)
                print(f"  spend={ledger.estimated_spend_usd:.6f} paid={ledger.paid_requests}")

        # Restore writable
        security["steps"].append(disable_readonly())
        wait_bolt()
        with driver.session(database="neo4j") as session:
            security["probe_after_restore"] = probe_server_readonly(session)
        _write(OUT / "security_preflight.json", security)

    # ---------- Semantic E2E (writable or RO both fine for reads) ----------
    store = load_vector_store(INDEX)
    sem_cache = ExtractionCache(DEFAULT_SEM_CACHE)
    sem_ops = SemanticLLMOps(
        inference=inference,
        cache=sem_cache,
        ledger=ledger,
        limits=limits,
        allow_paid_api=True,
    )
    # Load S01/S06/S08 for saved vectors + interpretations
    pilot_s = {
        qid: json.loads(
            (REPO_ROOT / "artifacts" / "m5_3_pilot" / "pilot_run" / f"{qid}.json").read_text()
        )
        for qid in ("S01", "S06", "S08")
    }
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        for case in e2e_cases():
            if case.strategy != "semantic_graphrag":
                continue
            print(f"=== {case.case_id} e2e semantic ===")
            qid = case.extras["reuse_qid"]
            src = pilot_s[qid]
            interp_raw = src["result"]["answer"]["payload"]["interpretation"]
            interpretation = interpret_explicit(
                case.question,
                semantic_subquery=interp_raw.get("semantic_subquery") or case.question,
                requested_seed_type=interp_raw.get("requested_seed_type") or "any",
                structural_operation=interp_raw.get("structural_operation")
                or "claim_retrieval",
                max_bom_depth=interp_raw.get("max_bom_depth"),
            )
            paid_rel = bool(case.extras.get("paid_relevance"))
            req = SemanticRetrievalRequest(
                question=case.question,
                interpretation=interpretation,
                interpretation_mode=InterpretationMode.EXPLICIT,
                selection_mode=SelectionMode.LLM_RELEVANCE
                if paid_rel
                else SelectionMode.SIMILARITY_ONLY,
                include_paths=True,
                include_provenance=True,
                include_non_accepted=True,
                max_explained_entities=8,
            )
            t0 = time.perf_counter()
            from supply_chain_kg.semantic.pipeline import retrieve_semantic

            rr = retrieve_semantic(
                session,
                req,
                store=store,
                llm_ops=sem_ops if paid_rel else None,
                saved_query_vector=src.get("query_vector"),
            )
            qa = answer_question(
                case.question,
                QAStrategy.SEMANTIC_GRAPHRAG,
                retrieval_result=rr,
                context_config=ContextConfig(max_result_ids_in_context=25),
                qa_llm_ops=qa_ops,
                generation_config=GenerationConfig(allow_paid_api=True, mode="live"),
            )
            wall = round((time.perf_counter() - t0) * 1000, 3)
            entry = {
                "case_id": case.case_id,
                "mode": case.mode,
                "strategy": case.strategy,
                "category": case.category,
                "question": case.question,
                "wall_ms": wall,
                "qa": qa.to_dict(),
                "assessment": assess_case(case, qa),
                "ledger": _ledger_summary(ledger),
                "query_vector_source": "saved_m5_3_pilot",
                "reuse_qid": qid,
            }
            results.append(entry)
            _write(OUT / f"{case.case_id}.json", entry)
            print(f"  spend={ledger.estimated_spend_usd:.6f} paid={ledger.paid_requests}")

    driver.close()

    summary = {
        "n_cases": len(results),
        "case_ids": [r["case_id"] for r in results],
        "ledger": _ledger_summary(ledger),
        "ceilings": {
            "usd": USD_CEILING,
            "op_select": 8,
            "t2c_gen": 6,
            "t2c_repair": 3,
            "sem_interpret": 4,
            "sem_relevance": 4,
            "query_embed": 6,
            "answer_gen": 16,
            "corpus_reembed": 0,
        },
        "model": DEFAULT_MODEL_SNAPSHOT,
        "ginc013_exposure_count": g01_count,
        "security_readonly_verified": bool(
            (security.get("readonly_probe") or {}).get("write_rejected")
        ),
    }
    _write(OUT / "pilot_results.json", results)
    _write(OUT / "pilot_summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
