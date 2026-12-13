#!/usr/bin/env python3
"""Authorized M5.2 real-model Text-to-Cypher pilot (bounded paid calls).

Requires:
  - neo4j-test on :7688 with M5.0 materialized and server read-only verified
  - OPENAI_API_KEY
  - Explicit --authorize-paid-pilot flag

Does not modify development DB. Live generated execution enabled only for this run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.text_to_cypher.config import (
    DEFAULT_T2C_CACHE,
    DEFAULT_T2C_LEDGER,
    TextToCypherConfig,
    ensure_artifact_dirs,
    ensure_t2c_ledger,
)
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import ExecutionLimits
from supply_chain_kg.text_to_cypher.pipeline import retrieve_text_to_cypher
from supply_chain_kg.text_to_cypher.pilot_questions import (
    establish_expected_answers,
    pilot_questions,
)
from supply_chain_kg.text_to_cypher.readonly_safety import probe_server_readonly

OUT_DIR = REPO_ROOT / "retrieval_output" / "text_to_cypher" / "pilot_m5_2"
URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
USER = os.environ.get("NEO4J_TEST_USER", "neo4j")
PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")

PRIMARY_CEILING = 16
REPAIR_CEILING = 8
USD_CEILING = 2.0


def _extract_ids(rows: list[dict], *keys: str) -> list[str]:
    out: list[str] = []
    for row in rows:
        for k in keys:
            if k in row and row[k] is not None:
                out.append(str(row[k]))
                break
        else:
            # fallback: first string-ish id-looking value
            for v in row.values():
                if isinstance(v, str) and (v.startswith("G") or v.startswith("DOC")):
                    out.append(v)
                    break
    return sorted(set(out))


def assess(qid: str, expected: dict, result) -> dict:
    payload = result.answer.payload or {}
    rows = payload.get("rows") or []
    status = result.query.generation_status
    exec_out = result.coverage.execution_outcome
    cov = result.coverage.supporting_fact_coverage

    assessment = {
        "semantic_assessment": "correctness_not_established",
        "evidence_coverage": cov,
        "main_limitation": None,
        "notes": [],
    }

    if status in {"ambiguous", "unresolved_entity"} or (
        status == "unsupported" and qid == "P13"
    ):
        if qid == "P13":
            assessment["semantic_assessment"] = "correct_abstention"
            assessment["main_limitation"] = "ambiguous_entity_reference"
            return assessment
        assessment["semantic_assessment"] = "incorrect_abstention"
        assessment["main_limitation"] = f"unexpected_abstention:{status}"
        return assessment

    if status == "unsupported" or (
        not result.answer.found and exec_out == "not_executed" and status != "query_generated"
    ):
        if qid == "P14":
            assessment["semantic_assessment"] = "correct_abstention"
            assessment["main_limitation"] = "unsupported_capacity_or_delay"
        else:
            assessment["semantic_assessment"] = "incorrect_abstention"
            assessment["main_limitation"] = "unexpected_unsupported"
        return assessment

    if exec_out == "not_executed":
        assessment["semantic_assessment"] = "incorrect_result"
        assessment["main_limitation"] = f"not_executed:{result.coverage.validation_outcome}"
        return assessment
    if exec_out in {"failed", "timeout"}:
        assessment["semantic_assessment"] = "incorrect_result"
        assessment["main_limitation"] = f"execution_{exec_out}"
        return assessment

    # Executed
    if qid == "P14":
        assessment["semantic_assessment"] = "unsupported_certainty"
        assessment["main_limitation"] = "answered_unsupported_question"
        return assessment
    if qid == "P13":
        # If it answered with one facility, likely incorrect certainty
        assessment["semantic_assessment"] = "unnecessary_ambiguity_resolution"
        assessment["main_limitation"] = "answered_despite_manchester_ambiguity"
        return assessment

    if qid == "P01":
        got = _extract_ids(rows, "item_id", "id")
        exp = expected["P01"]["item_ids"]
        assessment["semantic_assessment"] = "correct_result" if got == exp else "incorrect_result"
        assessment["notes"].append(f"got={got} expected={exp}")
    elif qid == "P02":
        # Accept single count matching either depth, or both if present
        vals = []
        for row in rows:
            for v in row.values():
                if isinstance(v, (int, float)):
                    vals.append(int(v))
        exp10, exp17 = expected["P02"]["depth_10"], expected["P02"]["depth_17"]
        if set(vals) == {exp10, exp17} or (len(vals) == 1 and vals[0] in {exp10, exp17}):
            assessment["semantic_assessment"] = (
                "correct_result" if (exp10 in vals or exp17 in vals) else "incorrect_result"
            )
            if len(vals) == 1:
                assessment["semantic_assessment"] = "partially_correct_result"
                assessment["notes"].append("only_one_depth_reported")
        else:
            assessment["semantic_assessment"] = "incorrect_result"
        assessment["notes"].append(f"vals={vals} expected=({exp10},{exp17})")
    elif qid == "P03":
        got = _extract_ids(rows, "item_id", "id")
        exp = expected["P03"]["item_ids"]
        assessment["semantic_assessment"] = "correct_result" if got == exp else (
            "partially_correct_result" if set(got) & set(exp) else "incorrect_result"
        )
        if len(got) != len(exp):
            assessment["notes"].append(f"count_got={len(got)} expected={len(exp)}")
    elif qid == "P04":
        got = _extract_ids(rows, "item_id", "parent_id", "id")
        exp = expected["P04"]["parent_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
    elif qid == "P05":
        got = _extract_ids(rows, "item_id", "id")
        exp = expected["P05"]["item_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
    elif qid == "P06":
        got = _extract_ids(rows, "facility_id", "id")
        exp = expected["P06"]["facility_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
    elif qid == "P07":
        got = _extract_ids(rows, "supplier_id", "id")
        exp = expected["P07"]["supplier_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else (
            "partially_correct_result" if set(got) == set(exp) else "incorrect_result"
        )
        if sorted(got) != exp and set(got) == set(exp):
            assessment["semantic_assessment"] = "correct_result"
    elif qid == "P08":
        got = _extract_ids(rows, "customer_id", "id")
        exp = expected["P08"]["customer_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
    elif qid == "P09":
        n = len(rows)
        exp = expected["P09"]["min_rows"]
        assessment["semantic_assessment"] = "correct_result" if n == exp else (
            "partially_correct_result" if n > 0 else "incorrect_result"
        )
        assessment["notes"].append(f"rows={n} expected_rows={exp}")
    elif qid == "P10":
        got = _extract_ids(rows, "incident_id", "id")
        exp = expected["P10"]["incident_ids"]
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
    elif qid == "P11":
        vals = [int(v) for row in rows for v in row.values() if isinstance(v, (int, float))]
        exp = expected["P11"]["item_count"]
        assessment["semantic_assessment"] = "correct_result" if vals == [exp] else "incorrect_result"
        assessment["evidence_coverage"] = "not_established"
        assessment["notes"].append(f"vals={vals} expected={exp}")
    elif qid == "P12":
        got = _extract_ids(rows, "item_id", "id")
        exp = expected["P12"]["item_ids"]
        has_fact = any(isinstance(row.get("fact_id"), str) for row in rows)
        assessment["semantic_assessment"] = "correct_result" if sorted(got) == exp else "incorrect_result"
        if has_fact:
            assessment["notes"].append("fact_ids_present_in_rows")
        else:
            assessment["main_limitation"] = assessment["main_limitation"] or "fact_ids_not_returned"
    else:
        assessment["semantic_assessment"] = "correctness_not_established"

    if assessment["main_limitation"] is None and assessment["semantic_assessment"] != "correct_result":
        assessment["main_limitation"] = assessment["semantic_assessment"]
    if assessment["semantic_assessment"] == "correct_result" and not assessment["main_limitation"]:
        assessment["main_limitation"] = "none"
    return assessment


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--authorize-paid-pilot",
        action="store_true",
        help="Required explicit authorization for paid LLM calls and live generated execution.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional question limit for smoke.")
    args = parser.parse_args()
    if not args.authorize_paid_pilot:
        print("Refusing: pass --authorize-paid-pilot to run the paid pilot.", file=sys.stderr)
        return 2
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY missing", file=sys.stderr)
        return 2

    ensure_artifact_dirs()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ledger = ensure_t2c_ledger(DEFAULT_T2C_LEDGER)
    if ledger.estimated_spend_usd >= USD_CEILING or ledger.paid_requests >= PRIMARY_CEILING + REPAIR_CEILING:
        print("Ledger already at ceiling; refusing to continue.", file=sys.stderr)
        return 3

    driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
    security: dict = {}
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as s:
        facts = s.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        security["canonical_facts"] = facts
        if facts < 1000:
            print(f"Unexpected graph (CanonicalFact={facts}); aborting.", file=sys.stderr)
            return 4
    # Write probe must use a session that would allow writes if DB were writable
    with driver.session(database="neo4j") as s:
        security["readonly_probe"] = probe_server_readonly(s)
    if not security["readonly_probe"].get("write_rejected"):
        print("Server-side read-only NOT verified; aborting before paid calls.", file=sys.stderr)
        (OUT_DIR / "security_preflight_failed.json").write_text(
            json.dumps(security, indent=2), encoding="utf-8"
        )
        return 5

    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as s:
        expected = establish_expected_answers(s)
    (OUT_DIR / "expected_answers.json").write_text(
        json.dumps(to_jsonable(expected), indent=2) + "\n", encoding="utf-8"
    )
    (OUT_DIR / "security_preflight.json").write_text(
        json.dumps(to_jsonable(security), indent=2) + "\n", encoding="utf-8"
    )

    cfg = TextToCypherConfig(
        inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=2048),
        cache=ExtractionCache(root=DEFAULT_T2C_CACHE),
        ledger=ledger,
        limits=BudgetLimits(
            max_cumulative_usd=USD_CEILING,
            max_paid_requests=PRIMARY_CEILING + REPAIR_CEILING,
            max_output_tokens=2048,
            max_retries=1,
        ),
        allow_paid_api=True,
        mode="paid",
    )
    generator = CypherGenerator(config=cfg)
    exec_limits = ExecutionLimits(
        allow_live_generated_execution=True,  # authorized pilot path only
        max_variable_length_depth=17,
        max_returned_rows=500,
    )
    ctx_limits = ContextLimits(
        include_paths=False,
        include_provenance=True,
        include_non_accepted=False,
        max_explained_entities=10,
    )

    questions = pilot_questions()
    if args.limit:
        questions = questions[: args.limit]

    results: list[dict] = []
    primary_paid = 0
    repair_paid = 0
    stop_reason = None

    for q in questions:
        ledger = ensure_t2c_ledger(DEFAULT_T2C_LEDGER)
        generator.config.ledger = ledger
        if ledger.estimated_spend_usd >= USD_CEILING:
            stop_reason = "usd_ceiling"
            break
        if primary_paid >= PRIMARY_CEILING:
            stop_reason = "primary_ceiling"
            break

        print(f"\n=== {q.question_id} ({q.mode}) ===\n{q.text}\n", flush=True)
        t0 = time.perf_counter()
        paid_before = ledger.paid_requests
        with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
            result = retrieve_text_to_cypher(
                session,
                q.text,
                known_entities=q.known_entities or None,
                generator=generator,
                context_limits=ctx_limits,
                execution_limits=exec_limits,
                source_is_model_generated=True,
            )
        wall = (time.perf_counter() - t0) * 1000
        ledger = ensure_t2c_ledger(DEFAULT_T2C_LEDGER)
        paid_after = ledger.paid_requests
        new_paid = paid_after - paid_before
        # Count primary vs repair from trace
        attempts = (result.query.generation_trace or {}).get("generation_attempts") or []
        for att in attempts:
            if att.get("cache_status") == "miss_paid":
                if att.get("repair_of_attempt") is not None:
                    repair_paid += 1
                else:
                    primary_paid += 1
        assessment = assess(q.question_id, expected, result)
        entry = {
            "question_id": q.question_id,
            "category": q.category,
            "mode": q.mode,
            "text": q.text,
            "expected_notes": q.notes,
            "wall_ms": round(wall, 3),
            "new_paid_requests": new_paid,
            "result": result.to_dict(),
            "assessment": assessment,
            "ledger_spend_usd": ledger.estimated_spend_usd,
            "ledger_paid_requests": ledger.paid_requests,
        }
        results.append(entry)
        (OUT_DIR / f"{q.question_id}.json").write_text(
            json.dumps(to_jsonable(entry), indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"-> gen={result.query.generation_status} "
            f"val={result.coverage.validation_outcome} "
            f"exec={result.coverage.execution_outcome} "
            f"sem={assessment['semantic_assessment']} "
            f"paid+={new_paid} spend=${ledger.estimated_spend_usd:.4f}",
            flush=True,
        )
        if repair_paid > REPAIR_CEILING:
            stop_reason = "repair_ceiling"
            break

    summary = {
        "model": DEFAULT_MODEL_SNAPSHOT,
        "uri": URI,
        "security": security,
        "questions_planned": len(pilot_questions()),
        "questions_processed": len(results),
        "stop_reason": stop_reason,
        "primary_paid_requests_counted": primary_paid,
        "repair_paid_requests_counted": repair_paid,
        "ledger": {
            "path": portable_repo_path(DEFAULT_T2C_LEDGER),
            "estimated_spend_usd": ensure_t2c_ledger(DEFAULT_T2C_LEDGER).estimated_spend_usd,
            "paid_requests": ensure_t2c_ledger(DEFAULT_T2C_LEDGER).paid_requests,
        },
        "question_ids": [r["question_id"] for r in results],
    }
    (OUT_DIR / "pilot_summary.json").write_text(
        json.dumps(to_jsonable(summary), indent=2) + "\n", encoding="utf-8"
    )
    (OUT_DIR / "pilot_results.json").write_text(
        json.dumps(to_jsonable(results), indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
