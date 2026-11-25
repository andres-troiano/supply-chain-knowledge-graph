#!/usr/bin/env python3
"""Offline replay of saved M5.2 pilot Cypher against the frozen graph (no paid calls)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from neo4j import GraphDatabase, READ_ACCESS

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.text_to_cypher.explain import explain_readonly
from supply_chain_kg.text_to_cypher.execute import execute_validated_query
from supply_chain_kg.text_to_cypher.models import ExecutionLimits, ValidationOutcome
from supply_chain_kg.text_to_cypher.validate import validate_cypher

PILOT_DIR = REPO_ROOT / "retrieval_output" / "text_to_cypher" / "pilot_m5_2"
URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
AUTH = (
    os.environ.get("NEO4J_TEST_USER", "neo4j"),
    os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password"),
)


def main() -> int:
    results = json.loads((PILOT_DIR / "pilot_results.json").read_text(encoding="utf-8"))
    limits = ExecutionLimits(allow_live_generated_execution=False)
    driver = GraphDatabase.driver(URI, auth=AUTH)
    replayed = []
    with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
        for entry in results:
            qid = entry["question_id"]
            res = entry["result"]
            cypher = res["query"].get("cypher")
            params = res["query"].get("parameters") or {}
            if not cypher:
                replayed.append(
                    {
                        "question_id": qid,
                        "replay": "skipped_no_cypher",
                        "original_generation_status": res["query"].get("generation_status"),
                    }
                )
                continue
            validation = validate_cypher(cypher, params, limits)
            if validation.outcome is ValidationOutcome.ACCEPTED:
                validation = explain_readonly(session, cypher, params, limits, validation)
            # Hand-authored replay of saved query (not live model generation)
            execution = execute_validated_query(
                session,
                cypher,
                params,
                limits,
                validation,
                source_is_model_generated=False,
            )
            orig_rows = (res["answer"].get("payload") or {}).get("rows")
            replayed.append(
                {
                    "question_id": qid,
                    "validation_outcome": validation.outcome.value,
                    "execution_outcome": execution.outcome.value,
                    "row_count": execution.row_count,
                    "rows_match_original": execution.rows == (orig_rows or [])
                    if execution.outcome.value in {"success", "empty", "truncated"}
                    and orig_rows is not None
                    else None,
                    "original_execution_outcome": res["coverage"].get("execution_outcome"),
                }
            )
    out = PILOT_DIR / "offline_replay.json"
    out.write_text(json.dumps(to_jsonable(replayed), indent=2) + "\n", encoding="utf-8")
    print(json.dumps(replayed, indent=2))
    print(f"Wrote {out}")
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
