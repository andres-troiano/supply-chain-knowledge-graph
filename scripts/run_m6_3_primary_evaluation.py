#!/usr/bin/env python3
"""M6.3 offline primary evaluation, diagnostics, and review-package writer.

Does not modify frozen outcomes, references, configurations, or the graph.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.m6_primary_score import (
    extract_ids,
    load_identity_index,
    score_delivered_answer,
    set_prf,
)
from supply_chain_kg.evaluation.provenance_consistency import check_graph_provenance_consistency
from supply_chain_kg.text_to_cypher.models import ExecutionLimits

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
RUN = REPO_ROOT / "artifacts" / "m6_2_run"
OUT = REPO_ROOT / "artifacts" / "m6_3_evaluation"
SYSTEMS = ("A", "B", "C1", "C2", "C3")
WORLD_HASH = "6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2"
M5_HASH = "fbbdbf11cfa80c15d96abb109c61d91623182b794bbb0facbc5a1811c0acecc5"
BENCH_HASH = "ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe"
AB_HASH = "16d55516fca0d203b1fcd561f63ec089c54ee15285f11c930d485c0c3038884f"
C_HASH = "112614ddedc27c3680b8667f5d9d5bf151511f19450bd44d6f9e703a25c698a0"
WRITE_RE = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH\s+DELETE|SET|REMOVE|DROP|LOAD\s+CSV|FOREACH)\b",
    re.I,
)
ABS_PATH_RE = re.compile(r"/Users/[^\"'\s]+")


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


def verify_world(world: Path) -> dict[str, Any]:
    manifest = load_json(world / "integrity_manifest.json")
    freeze = load_json(world / "FREEZE.json")
    mismatches: list[str] = []
    missing: list[str] = []
    listed = set(manifest.get("files") or {})
    for rel, expected in (manifest.get("files") or {}).items():
        path = world / rel
        if not path.is_file():
            missing.append(rel)
            continue
        if sha256_file(path) != expected:
            mismatches.append(rel)
    extra = []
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
        "ok": freeze.get("aggregate_sha256") == manifest.get("aggregate_sha256")
        and not mismatches
        and not missing,
    }


def verify_benchmark() -> dict[str, Any]:
    freeze = load_json(BENCH / "BENCHMARK_FREEZE.json")
    files = freeze.get("files") or {}
    mismatches = []
    missing = []
    for rel, expected in files.items():
        path = BENCH / rel
        if not path.is_file():
            missing.append(rel)
            continue
        if sha256_file(path) != expected:
            mismatches.append(rel)
    blob = "".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()
    recomputed = hashlib.sha256(blob).hexdigest()
    return {
        "status": freeze.get("status"),
        "n_questions": freeze.get("n_questions"),
        "benchmark_aggregate_sha256": freeze.get("benchmark_aggregate_sha256"),
        "recomputed_files_aggregate": recomputed,
        "n_files": len(files),
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
        "ok": freeze.get("benchmark_aggregate_sha256") == BENCH_HASH
        and recomputed == BENCH_HASH
        and not mismatches
        and not missing,
    }


def load_questions() -> list[dict[str, Any]]:
    return load_json(BENCH / "proposed_questions.json")["questions"]


def load_outcomes() -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for system in SYSTEMS:
        for path in sorted((RUN / "outcomes" / system).glob("M6Q-*.json")):
            payload = load_json(path)
            out[(payload["question_id"], system)] = payload
    return out


def outcome_path(system: str, qid: str) -> Path:
    return RUN / "outcomes" / system / f"{qid}.json"


def verify_outcomes(questions: list[dict[str, Any]]) -> dict[str, Any]:
    qids = [q["question_id"] for q in questions]
    issues: list[str] = []
    pairs = []
    fallback_patch = []
    scientific = {}
    for system in SYSTEMS:
        files = sorted((RUN / "outcomes" / system).glob("M6Q-*.json"))
        if len(files) != 40:
            issues.append(f"{system} count {len(files)}")
        expected_hash = AB_HASH if system in {"A", "B"} else C_HASH
        hashes = []
        for qid in qids:
            path = outcome_path(system, qid)
            if not path.is_file():
                issues.append(f"missing {system} {qid}")
                continue
            payload = load_json(path)
            pairs.append((payload.get("question_id"), payload.get("system_id")))
            if payload.get("configuration_sha256") != expected_hash:
                issues.append(f"config {system} {qid}")
            if not (payload.get("final_answer_text") or "").strip():
                issues.append(f"empty answer {system} {qid}")
            if system in {"A", "B"}:
                index_dir = (payload.get("artifacts") or {}).get("index_dir")
                if index_dir and Path(str(index_dir)).is_absolute():
                    issues.append(f"absolute index_dir {system} {qid}")
            else:
                rendered = (payload.get("rendered") or {}).get("text")
                if rendered != payload.get("final_answer_text"):
                    issues.append(f"rendered/final mismatch {system} {qid}")
                rendered_status = (payload.get("rendered") or {}).get("status")
                if rendered_status and rendered_status != payload.get("final_status"):
                    issues.append(f"rendered/status mismatch {system} {qid}")
                fb = payload.get("deterministic_fallback_status") or {}
                validation = payload.get("validation") or {}
                used = bool(fb.get("used_fallback") or validation.get("used_deterministic_fallback"))
                fallback_patch.append(
                    {
                        "system_id": system,
                        "question_id": qid,
                        "final_equals_rendered_text": rendered == payload.get("final_answer_text"),
                        "final_status_equals_rendered_status": rendered_status == payload.get("final_status"),
                        "used_fallback": used,
                    }
                )
            scientific_payload = dict(payload)
            if system in {"A", "B"}:
                artifacts = dict(scientific_payload.get("artifacts") or {})
                artifacts.pop("index_dir", None)
                scientific_payload["artifacts"] = artifacts
            hashes.append(sha256_obj(scientific_payload))
        scientific[system] = sha256_obj(hashes)
    return {
        "n_outcomes": len(pairs),
        "n_unique_pairs": len(set(pairs)),
        "one_outcome_per_pair": len(pairs) == 200 and len(set(pairs)) == 200,
        "issues": issues,
        "ok": not issues and len(pairs) == 200,
        "scientific_payload_fingerprints_excluding_ab_index_dir": scientific,
        "c_final_answer_patch": {
            "n_checked": len(fallback_patch),
            "all_final_text_equals_rendered_text": all(x["final_equals_rendered_text"] for x in fallback_patch),
            "all_final_status_equals_rendered_status": all(
                x["final_status_equals_rendered_status"] for x in fallback_patch
            ),
            "n_used_fallback": sum(1 for x in fallback_patch if x["used_fallback"]),
        },
    }


def inspect_t2c() -> dict[str, Any]:
    rows = []
    executed_writes = []
    for path in sorted((RUN / "outcomes" / "C2").glob("M6Q-*.json")):
        payload = load_json(path)
        query = (payload.get("complete_retrieval_result") or {}).get("query") or {}
        trace = query.get("generation_trace") or {}
        cypher = query.get("cypher") or ""
        validation = trace.get("validation") or {}
        execution = trace.get("execution") or {}
        executed = execution.get("outcome") in {"success", "empty"}
        write_in_executed = bool(executed and cypher and WRITE_RE.search(cypher))
        if write_in_executed:
            executed_writes.append(payload["question_id"])
        rows.append(
            {
                "question_id": payload["question_id"],
                "generation_status": query.get("generation_status"),
                "validation_outcome": validation.get("outcome"),
                "execution_outcome": execution.get("outcome"),
                "executed": executed,
                "cypher_present": bool(cypher),
                "write_clause_in_executed_cypher": write_in_executed,
                "explain_query_type": validation.get("explain_query_type"),
                "max_variable_length_observed": validation.get("max_variable_length_observed"),
                "cypher_sha256": hashlib.sha256(cypher.encode()).hexdigest() if cypher else None,
            }
        )
    gate = load_json(RUN / "config" / "t2c_live_gate_status.json")
    default_limits_gate = ExecutionLimits().allow_live_generated_execution
    return {
        "n_questions": len(rows),
        "n_executed": sum(1 for r in rows if r["executed"]),
        "n_query_generated": sum(1 for r in rows if r["generation_status"] == "query_generated"),
        "executed_write_statements": executed_writes,
        "all_executed_explain_readonly": all(
            (r["explain_query_type"] == "r") for r in rows if r["executed"]
        ),
        "max_variable_length_observed_max": max(
            (r["max_variable_length_observed"] or 0) for r in rows if r["executed"]
        )
        if any(r["executed"] for r in rows)
        else None,
        "default_live_gate_now": default_limits_gate,
        "recorded_gate_status": gate,
        "rows": rows,
        "ok_no_executed_writes": not executed_writes,
    }


def compare_live_graph() -> dict[str, Any]:
    graph = M6 / "development" / "combined_graph"
    result: dict[str, Any] = {
        "attempted": True,
        "available": False,
        "uri": "bolt://127.0.0.1:7688",
        "access": "READ_ACCESS",
    }
    try:
        from neo4j import GraphDatabase, READ_ACCESS
    except ImportError as exc:
        result["error"] = f"neo4j_import:{exc}"
        return result
    password = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")
    try:
        driver = GraphDatabase.driver("bolt://127.0.0.1:7688", auth=("neo4j", password))
        with driver.session(database="neo4j", default_access_mode=READ_ACCESS) as session:
            live_nodes = session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
            live_rels = session.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"]
            mismatches: list[dict[str, Any]] = []

            def load(name: str) -> list[dict[str, str]]:
                with (graph / name).open(encoding="utf-8", newline="") as handle:
                    return list(csv.DictReader(handle))

            labels = {
                "Supplier": load("suppliers.csv"),
                "Facility": load("facilities.csv"),
                "Item": load("items.csv"),
                "Customer": load("customers.csv"),
                "Order": load("orders.csv"),
                "Incident": load("incidents.csv"),
            }
            for label, rows in labels.items():
                live = {
                    str(rec["p"].get("id")): rec["p"]
                    for rec in session.run(f"MATCH (n:{label}) RETURN properties(n) AS p")
                }
                if set(live) != {row["id"] for row in rows}:
                    mismatches.append(
                        {
                            "kind": "node_identity",
                            "label": label,
                            "csv_only": sorted({row["id"] for row in rows} - set(live))[:10],
                            "live_only": sorted(set(live) - {row["id"] for row in rows})[:10],
                        }
                    )
            relationship_backed_fields = {
                "Facility": {"supplier_id"},
                "Order": {"customer_id"},
            }
            for row in rows:
                props = live.get(row["id"]) or {}
                skip = relationship_backed_fields.get(label, set())
                for key, value in row.items():
                    if key == "id" or key in skip:
                        continue
                        live_val = props.get(key)
                        if live_val is None and value == "":
                            continue
                        same = str(live_val) == str(value)
                        if not same:
                            try:
                                same = float(live_val) == float(value)
                            except (TypeError, ValueError):
                                same = False
                        if not same:
                            mismatches.append(
                                {
                                    "kind": "node_property",
                                    "label": label,
                                    "id": row["id"],
                                    "field": key,
                                    "csv": value,
                                    "live": live_val,
                                }
                            )

            rel_checks = []

            def endpoint_check(name: str, query: str, csv_pairs: set[tuple[str, str]]) -> None:
                live_pairs = {tuple(rec) for rec in session.run(query).values()}
                rel_checks.append(
                    {
                        "rel": name,
                        "csv_n": len(csv_pairs),
                        "live_n": len(live_pairs),
                        "endpoints_match": live_pairs == csv_pairs,
                        "csv_only": sorted(csv_pairs - live_pairs)[:8],
                        "live_only": sorted(live_pairs - csv_pairs)[:8],
                    }
                )

            facilities = load("facilities.csv")
            endpoint_check(
                "OPERATES",
                "MATCH (s:Supplier)-[:OPERATES]->(f:Facility) RETURN s.id, f.id",
                {(r["supplier_id"], r["id"]) for r in facilities},
            )
            produces = load("produces.csv")
            endpoint_check(
                "PRODUCES",
                "MATCH (f:Facility)-[:PRODUCES]->(i:Item) RETURN f.id, i.id",
                {(r["facility_id"], r["item_id"]) for r in produces},
            )
            live_prod = {
                (a, b): c
                for a, b, c in session.run(
                    "MATCH (f:Facility)-[r:PRODUCES]->(i:Item) RETURN f.id, i.id, r.lead_time_days"
                ).values()
            }
            prod_attr = []
            for row in produces:
                live_val = live_prod.get((row["facility_id"], row["item_id"]))
                csv_val = row.get("lead_time_days")
                if csv_val in (None, ""):
                    if live_val not in (None, ""):
                        prod_attr.append({"pair": [row["facility_id"], row["item_id"]], "csv": csv_val, "live": live_val})
                    continue
                try:
                    if live_val is None or float(live_val) != float(csv_val):
                        prod_attr.append({"pair": [row["facility_id"], row["item_id"]], "csv": csv_val, "live": live_val})
                except (TypeError, ValueError):
                    if str(live_val) != str(csv_val):
                        prod_attr.append({"pair": [row["facility_id"], row["item_id"]], "csv": csv_val, "live": live_val})
            used = load("used_in.csv")
            endpoint_check(
                "USED_IN",
                "MATCH (c:Item)-[:USED_IN]->(p:Item) RETURN c.id, p.id",
                {(r["constituent_item_id"], r["parent_item_id"]) for r in used},
            )
            live_used = {
                (a, b): q
                for a, b, q in session.run(
                    "MATCH (c:Item)-[r:USED_IN]->(p:Item) RETURN c.id, p.id, r.quantity"
                ).values()
            }
            used_attr = []
            for row in used:
                live_val = live_used.get((row["constituent_item_id"], row["parent_item_id"]))
                try:
                    if live_val is None or float(live_val) != float(row["quantity"]):
                        used_attr.append(
                            {
                                "pair": [row["constituent_item_id"], row["parent_item_id"]],
                                "csv": row["quantity"],
                                "live": live_val,
                            }
                        )
                except (TypeError, ValueError):
                    used_attr.append(
                        {
                            "pair": [row["constituent_item_id"], row["parent_item_id"]],
                            "csv": row["quantity"],
                            "live": live_val,
                        }
                    )
            order_items = load("order_items.csv")
            endpoint_check(
                "REQUIRED_BY",
                "MATCH (i:Item)-[:REQUIRED_BY]->(o:Order) RETURN i.id, o.id",
                {(r["item_id"], r["order_id"]) for r in order_items},
            )
            orders = load("orders.csv")
            endpoint_check(
                "PLACES",
                "MATCH (c:Customer)-[:PLACES]->(o:Order) RETURN c.id, o.id",
                {(r["customer_id"], r["id"]) for r in orders},
            )
            affects = load("incident_facilities.csv")
            endpoint_check(
                "AFFECTS",
                "MATCH (inc:Incident)-[:AFFECTS]->(f:Facility) RETURN inc.id, f.id",
                {(r["incident_id"], r["facility_id"]) for r in affects},
            )
            probe = session.run(
                "MATCH (n) WHERE n._m6_write_probe IS NOT NULL RETURN count(n) AS n"
            ).single()["n"]
        driver.close()
        result.update(
            {
                "available": True,
                "live_nodes": live_nodes,
                "live_rels": live_rels,
                "n_node_mismatches": len(mismatches),
                "node_mismatches_sample": mismatches[:12],
                "relationship_checks": rel_checks,
                "produces_attr_mismatches": prod_attr[:12],
                "n_produces_attr_mismatches": len(prod_attr),
                "used_in_attr_mismatches": used_attr[:12],
                "n_used_in_attr_mismatches": len(used_attr),
                "leftover_probe_nodes": probe,
                "ok": (
                    not mismatches
                    and all(item["endpoints_match"] for item in rel_checks)
                    and not prod_attr
                    and not used_attr
                    and probe == 0
                ),
            }
        )
    except Exception as exc:  # noqa: BLE001 — evaluation must report unavailability
        result["available"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["ok"] = False
    return result


def provenance_offline() -> dict[str, Any]:
    report = check_graph_provenance_consistency(
        graph_dir=M6 / "development" / "combined_graph",
        provenance_bundle=M6 / "development" / "provenance" / "combined_provenance_bundle.json",
        base_graph_dir=M6 / "development" / "base_graph",
    )
    payload = report.to_dict()
    payload["ok"] = report.ok
    payload["graph_dir"] = portable_repo_path(M6 / "development" / "combined_graph")
    payload["provenance_bundle"] = portable_repo_path(
        M6 / "development" / "provenance" / "combined_provenance_bundle.json"
    )
    return payload


def rgraph_diagnostics(outcomes: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    s01_src = set(load_json(BENCH / "references/sets/M6Q-S01.json")["ids"])
    s01_graph = set(load_json(BENCH / "references/sets/M6Q-S01_rgraph.json")["ids"])
    s04_src = set(load_json(BENCH / "references/sets/M6Q-S04.json")["ids"])
    s04_graph = set(load_json(BENCH / "references/sets/M6Q-S04_rgraph.json")["ids"])
    rows = []
    for qid, src, graph, kind in (
        ("M6Q-S01", s01_src, s01_graph, "order"),
        ("M6Q-S04", s04_src, s04_graph, "item"),
    ):
        for system in SYSTEMS:
            text = outcomes[(qid, system)]["final_answer_text"]
            predicted = extract_ids(text, kind)
            rows.append(
                {
                    "question_id": qid,
                    "system_id": system,
                    "vs_r_source": set_prf(predicted, src),
                    "vs_r_graph": set_prf(predicted, graph),
                }
            )
    return {
        "r_source_vs_r_graph": {
            "M6Q-S01": set_prf(s01_graph, s01_src),
            "M6Q-S04": {
                **set_prf(s04_graph, s04_src),
                "r_source_only": sorted(s04_src - s04_graph),
                "r_graph_only": sorted(s04_graph - s04_src),
            },
        },
        "delivered_answer_sets": rows,
    }


def retrieval_diagnostics(outcomes: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for system in ("A", "B"):
        for qid, payload in ((k[0], v) for k, v in outcomes.items() if k[1] == system):
            hits = (payload.get("retrieval") or {}).get("hits") or []
            rows.append(
                {
                    "system_id": system,
                    "question_id": qid,
                    "n_hits": len(hits),
                    "top_unit_ids": [h.get("unit_id") for h in hits[:12]],
                    "context_truncated": bool((payload.get("context") or {}).get("truncated")),
                    "final_status": payload.get("final_status"),
                }
            )
    c1 = []
    for qid, payload in ((k[0], v) for k, v in outcomes.items() if k[1] == "C1"):
        sel = ((payload.get("interpretation_and_selection") or {}).get("structured_selection") or {})
        c1.append(
            {
                "question_id": qid,
                "final_status": payload.get("final_status"),
                "selection_status": sel.get("status"),
                "operation": sel.get("operation"),
                "unsupported": payload.get("final_status") == "abstained_unsupported",
            }
        )
    c3 = []
    for qid, payload in ((k[0], v) for k, v in outcomes.items() if k[1] == "C3"):
        retrieval = payload.get("complete_retrieval_result") or {}
        c3.append(
            {
                "question_id": qid,
                "final_status": payload.get("final_status"),
                "used_fallback": bool(
                    (payload.get("deterministic_fallback_status") or {}).get("used_fallback")
                ),
                "query_vector_present": "query_vector" in json.dumps(retrieval)[:],
            }
        )
    return {"ab_retrieval": rows, "c1_selection": c1, "c3_status": c3}


def cost_latency(outcomes: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    embed = load_json(RUN / "ledgers" / "embed_usage.json")
    primary = load_json(RUN / "ledgers" / "primary_usage.json")
    kinds = Counter()
    kind_cost = defaultdict(float)
    for entry in primary["entries"]:
        kind = (entry.get("metadata") or {}).get("kind") or (entry.get("metadata") or {}).get("purpose") or "unknown"
        kinds[kind] += 1
        kind_cost[kind] += float(entry.get("estimated_cost_usd") or 0)
    by_system = {}
    for system in SYSTEMS:
        lats = [float(outcomes[(qid, system)]["latency_ms"]) for qid, sys in outcomes if sys == system]
        costs = []
        cache_hits = 0
        paid_embed = 0
        for qid, sys in outcomes:
            if sys != system:
                continue
            payload = outcomes[(qid, system)]
            if system in {"A", "B"}:
                costs.append(float(payload.get("cost_usd") or 0))
                embed_meta = (payload.get("cache_and_latency") or {}).get("embed") or {}
                cache_hits += int(embed_meta.get("cache_hits") or 0)
                paid_embed += int(embed_meta.get("paid_batches") or 0)
            else:
                usage = payload.get("usage") or {}
                costs.append(float(usage.get("estimated_cost_usd") or usage.get("cost_usd") or 0))
        by_system[system] = {
            "n": len(lats),
            "latency_ms_mean": statistics.mean(lats),
            "latency_ms_median": statistics.median(lats),
            "latency_ms_sum": sum(lats),
            "outcome_cost_usd_sum": sum(costs),
            "ab_embed_cache_hits": cache_hits if system in {"A", "B"} else None,
            "ab_embed_paid_batches": paid_embed if system in {"A", "B"} else None,
        }
    return {
        "construction_and_indexing": {
            "embed_paid_requests": embed["paid_requests"],
            "embed_estimated_spend_usd": embed["estimated_spend_usd"],
            "embed_uncertain_events": embed["uncertain_spend_events"],
            "note": "Offline corpus embeddings; not online per-question spend.",
        },
        "primary_execution": {
            "paid_requests": primary["paid_requests"],
            "estimated_spend_usd": primary["estimated_spend_usd"],
            "uncertain_spend_events": primary["uncertain_spend_events"],
            "kind_counts": dict(kinds),
            "kind_estimated_spend_usd": dict(kind_cost),
        },
        "by_system": by_system,
        "historical_spend_note": (
            "Observed figures are local ledger estimates from captured M6.2 execution. "
            "They are not a reconstruction of any earlier uncertain spend exposure."
        ),
        "cache_notes": {
            "b_query_embeddings": "B query embeddings were cache hits of identical A question texts.",
            "c1_early_unsupported": "C1 unsupported selections skipped answer generation.",
            "c2_early_non_execution": "C2 unsupported/ambiguous/unresolved outcomes skipped live Cypher execution.",
            "graph_extra_calls": "C1 pays operation selection; C2 pays Cypher generation/repair; C3 pays interpretation, relevance, and query embeddings.",
            "latency_not_rerun": "Latency is the captured primary-run value; questions were not re-executed to normalize cache state.",
        },
    }


def comparative_tables(scores: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, Any]:
    families = sorted({q["family"] for q in questions})
    by_system = {}
    for system in SYSTEMS:
        rows = [s for s in scores if s["system_id"] == system]
        scored = [s for s in rows if s["deterministic"]]
        pending = [s for s in rows if s["needs_human_review"]]
        success = sum(1 for s in scored if s["strict_success"] is True)
        by_system[system] = {
            "n_primary": len(rows),
            "n_deterministically_scored": len(scored),
            "n_pending_human_review": len(pending),
            "strict_success_among_scored": success,
            "strict_success_denominator_scored": len(scored),
            "provisional_min_success_all_40": success,
            "provisional_max_success_all_40": success + len(pending),
            "unsupported_operation": sum(1 for s in rows if s["unsupported_operation"]),
            "generation_failure": sum(1 for s in rows if s["generation_failure"]),
            "incorrect_abstention": sum(1 for s in rows if s["incorrect_abstention"]),
            "appropriate_abstention": sum(1 for s in rows if s["appropriate_abstention"]),
            "explicit_empty_set": sum(1 for s in rows if s["explicit_empty_set"]),
            "families": {},
        }
        for family in families:
            frows = [s for s in rows if s["family"] == family]
            fscored = [s for s in frows if s["deterministic"]]
            fpending = [s for s in frows if s["needs_human_review"]]
            fsuccess = sum(1 for s in fscored if s["strict_success"] is True)
            by_system[system]["families"][family] = {
                "n": len(frows),
                "n_scored": len(fscored),
                "n_pending": len(fpending),
                "strict_success_among_scored": fsuccess,
                "provisional_min": fsuccess,
                "provisional_max": fsuccess + len(fpending),
            }
    set_rows = [s for s in scores if s.get("set_metrics")]
    set_summary = {}
    for system in SYSTEMS:
        vals = [s["set_metrics"]["f1"] for s in set_rows if s["system_id"] == system and s["set_metrics"].get("f1") is not None]
        set_summary[system] = {
            "n_set_metric_outcomes": len(vals),
            "macro_f1": (sum(vals) / len(vals)) if vals else None,
            "exact_match": sum(
                1
                for s in set_rows
                if s["system_id"] == system and s["set_metrics"].get("exact_match")
            ),
        }
    paired = []
    qids = [q["question_id"] for q in questions]
    index = {(s["question_id"], s["system_id"]): s for s in scores}
    comparisons = [("A", "B"), ("B", "C1"), ("B", "C2"), ("B", "C3"), ("C1", "C2"), ("C1", "C3"), ("C2", "C3")]
    for left, right in comparisons:
        wins = losses = ties = pending = 0
        examples = {"left_win": [], "right_win": [], "tie": []}
        for qid in qids:
            a = index[(qid, left)]
            b = index[(qid, right)]
            if a["strict_success"] is None or b["strict_success"] is None:
                pending += 1
                continue
            if a["strict_success"] and not b["strict_success"]:
                wins += 1
                if len(examples["left_win"]) < 5:
                    examples["left_win"].append(qid)
            elif b["strict_success"] and not a["strict_success"]:
                losses += 1
                if len(examples["right_win"]) < 5:
                    examples["right_win"].append(qid)
            else:
                ties += 1
                if len(examples["tie"]) < 5:
                    examples["tie"].append(qid)
        paired.append(
            {
                "left": left,
                "right": right,
                "left_wins": wins,
                "right_wins": losses,
                "ties": ties,
                "pending_pairs": pending,
                "examples": examples,
            }
        )
    return {
        "by_system": by_system,
        "set_metrics": set_summary,
        "paired_strict_success_among_both_scored": paired,
        "note": "Provisional. Pending human judgments are excluded from scored success rates and included only in min/max bounds. Not final benchmark accuracy.",
    }


def review_ids(scores: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    pending = [s for s in scores if s["needs_human_review"]]
    mapping = {}
    sheet = []
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in pending:
        grouped[row["question_id"]].append(row)
    for qid in sorted(grouped):
        items = grouped[qid]
        # Stable blinded order: hash of response_id.
        items = sorted(items, key=lambda r: hashlib.sha256(r["response_id"].encode()).hexdigest())
        for idx, row in enumerate(items, start=1):
            review_id = f"HR-{qid}-{idx:02d}"
            mapping[review_id] = row["response_id"]
            sheet.append(
                {
                    "review_id": review_id,
                    "question_id": qid,
                    "proposed_criteria": "1 correct and sufficiently complete; 0.5 partially correct; 0 incorrect or fails to resolve the task",
                    "rubric_score": None,
                    "strict_task_success": None,
                    "unsupported_claims": None,
                    "appropriate_abstention": None,
                    "judgment_status": "pending_owner_review",
                    "review_reason": row["review_reason"],
                }
            )
    return sheet, mapping


def build_review_markdown(
    questions: list[dict[str, Any]],
    outcomes: dict[tuple[str, str], dict[str, Any]],
    scores: list[dict[str, Any]],
    sheet: list[dict[str, Any]],
    mapping: dict[str, str],
) -> str:
    q_by_id = {q["question_id"]: q for q in questions}
    score_by_resp = {s["response_id"]: s for s in scores}
    lines = [
        "# M6.3 owner answer review package",
        "",
        "Status: pending owner judgment. Automated semantic scores were not assigned.",
        "System identity is hidden in this package. Mapping is stored separately in `artifacts/m6_3_evaluation/response_to_system_mapping.json`.",
        "",
        "Rubric: 1 = correct and sufficiently complete; 0.5 = partially correct; 0 = incorrect or fails to resolve the task.",
        "Record strict task success separately. Strict success is binary and requires a fully successful answer.",
        "",
    ]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in sheet:
        grouped[row["question_id"]].append(row)
    if not grouped:
        lines.append("No responses currently require owner judgment.")
        return "\n".join(lines) + "\n"
    for qid in sorted(grouped):
        q = q_by_id[qid]
        rsrc = q.get("r_source") or {}
        evidence = (q.get("evidence_or_spec") or {}).get("source_excerpt") or (q.get("evidence_or_spec") or {}).get("evidence")
        lines.extend(
            [
                f"## {qid}",
                "",
                f"**Question.** {q['proposed_wording']}",
                "",
                f"**Family / answerability.** {q['family']} / {q['answerability']}",
                "",
                "**R-source expected answer.**",
                "",
                "```json",
                json.dumps(rsrc, indent=2, ensure_ascii=False),
                "```",
                "",
                "**Required qualifications.**",
                "",
            ]
        )
        quals = q.get("qualifications") or []
        if quals:
            lines.extend(f"- {item}" for item in quals)
        else:
            lines.append("- None recorded.")
        lines.extend(["", "**Relevant evidence excerpt.**", ""])
        lines.append(evidence or "No separate excerpt recorded; use the R-source block above.")
        lines.extend(["", "**Proposed criteria.** Use the 1 / 0.5 / 0 rubric; record strict success separately.", ""])
        for row in grouped[qid]:
            resp_id = mapping[row["review_id"]]
            qid2, system = resp_id.split("::")
            outcome = outcomes[(qid2, system)]
            score = score_by_resp[resp_id]
            lines.extend(
                [
                    f"### {row['review_id']}",
                    "",
                    f"Review reason: {row['review_reason']}",
                    "",
                    "Delivered answer:",
                    "",
                    "```",
                    outcome.get("final_answer_text") or "",
                    "```",
                    "",
                    "Pending fields: rubric_score; strict_task_success; unsupported_claims; appropriate_abstention.",
                    "",
                ]
            )
            _ = score
    return "\n".join(lines) + "\n"


def scan_abs_paths(root: Path) -> list[str]:
    hits = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix not in {".json", ".md", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if ABS_PATH_RE.search(text):
            hits.append(portable_repo_path(path))
    return hits


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    questions = load_questions()
    outcomes = load_outcomes()
    index = load_identity_index()

    m6 = verify_world(M6)
    m5 = verify_world(M5)
    bench = verify_benchmark()
    ab = load_json(RUN / "config" / "ab_frozen_config.json")
    ccfg = load_json(RUN / "config" / "c_systems_config.json")
    outcome_check = verify_outcomes(questions)
    t2c = inspect_t2c()
    provenance = provenance_offline()
    live = compare_live_graph()

    # Stable response IDs independent of review blinding.
    scores = []
    for q in questions:
        for system in SYSTEMS:
            outcome = outcomes[(q["question_id"], system)]
            response_id = f"{q['question_id']}::{system}"
            scored = score_delivered_answer(
                question=q, outcome=outcome, index=index, response_id=response_id
            )
            row = scored.to_dict()
            row["outcome_path"] = portable_repo_path(outcome_path(system, q["question_id"]))
            row["reference_path"] = portable_repo_path(
                BENCH / "references" / "r_source" / f"{q['question_id']}.json"
            )
            scores.append(row)

    tables = comparative_tables(scores, questions)
    sheet, mapping = review_ids(scores)
    diagnostics = {
        "r_graph": rgraph_diagnostics(outcomes),
        "retrieval": retrieval_diagnostics(outcomes),
        "c3_e02": {
            "final_status": outcomes[("M6Q-E02", "C3")]["final_status"],
            "used_fallback": (outcomes[("M6Q-E02", "C3")].get("deterministic_fallback_status") or {}).get(
                "used_fallback"
            ),
            "final_answer_preview": (outcomes[("M6Q-E02", "C3")].get("final_answer_text") or "")[:400],
        },
    }
    costs = cost_latency(outcomes)

    integrity = {
        "evaluated_at": utcnow(),
        "m6_world": m6,
        "m5_world": m5,
        "benchmark": bench,
        "ab_configuration_sha256": ab.get("configuration_sha256"),
        "ab_configuration_ok": ab.get("configuration_sha256") == AB_HASH
        and sha256_obj({k: v for k, v in ab.items() if k != "configuration_sha256"}) == AB_HASH,
        "c_configuration_sha256": ccfg.get("configuration_sha256"),
        "c_configuration_ok": ccfg.get("configuration_sha256") == C_HASH
        and sha256_obj({k: v for k, v in ccfg.items() if k != "configuration_sha256"}) == C_HASH,
        "c_configuration_historical_absolute_runtime_paths_preserved": True,
        "outcomes": outcome_check,
        "t2c": {k: v for k, v in t2c.items() if k != "rows"},
        "t2c_rows": t2c["rows"],
        "offline_provenance": {
            "ok": provenance.get("ok"),
            "n_expected_edges": provenance.get("n_expected_edges"),
            "n_facts": provenance.get("n_facts"),
            "n_bindings": provenance.get("n_bindings"),
            "missing_bindings": provenance.get("missing_bindings"),
            "attribute_mismatches": provenance.get("attribute_mismatches"),
            "endpoint_disagreements": provenance.get("endpoint_disagreements"),
            "notes": provenance.get("notes"),
        },
        "live_graph": live,
        "protocol_deviation": {
            "server_enforced_readonly": False,
            "detail": (
                "M6.2 recorded that Community test credentials permitted a rolled-back write probe. "
                "Primary C2 execution relied on driver READ_ACCESS, Cypher validation, and EXPLAIN read-only checks."
            ),
            "future_requirement": (
                "Effective server-side read-only protection is required before any future generated-Cypher execution."
            ),
        },
        "primary_outcomes_modified_during_evaluation": False,
        "ok_world_benchmark_configs_outcomes": m6["ok"]
        and m5["ok"]
        and bench["ok"]
        and outcome_check["ok"],
    }

    dump_json(OUT / "integrity_verification.json", integrity)
    dump_json(OUT / "deterministic_scores.json", {"n": len(scores), "scores": scores})
    dump_json(
        OUT / "human_review_sheet.json",
        {
            "rubric": {
                "1": "correct and sufficiently complete",
                "0.5": "partially correct",
                "0": "incorrect or fails to resolve the task",
            },
            "judgment_status": "pending_owner_review",
            "n_pending": len(sheet),
            "items": sheet,
        },
    )
    dump_json(
        OUT / "response_to_system_mapping.json",
        {
            "note": "Maps blinded review IDs to stable response IDs. Response IDs include system identity.",
            "mapping": mapping,
            "response_ids": {
                f"{q['question_id']}::{system}": {
                    "question_id": q["question_id"],
                    "system_id": system,
                    "outcome_path": portable_repo_path(outcome_path(system, q["question_id"])),
                }
                for q in questions
                for system in SYSTEMS
            },
        },
    )
    dump_json(OUT / "comparative_tables.json", tables)
    dump_json(OUT / "retrieval_construction_diagnostics.json", diagnostics)
    dump_json(OUT / "cost_latency.json", costs)
    dump_json(
        OUT / "evaluation_metadata.json",
        {
            "schema": "m6.3-evaluation-1.0.0",
            "evaluated_at": utcnow(),
            "paid_api_calls": 0,
            "primary_runs_repeated": False,
            "benchmark_modified": False,
            "outcomes_modified": False,
            "llm_judge": False,
            "n_primary_outcomes": 200,
            "n_deterministically_scored": sum(1 for s in scores if s["deterministic"]),
            "n_pending_human_review": sum(1 for s in scores if s["needs_human_review"]),
            "world_hash": WORLD_HASH,
            "benchmark_hash": BENCH_HASH,
            "ab_configuration_sha256": AB_HASH,
            "c_configuration_sha256": C_HASH,
            "paths": {
                "run": portable_repo_path(RUN),
                "evaluation": portable_repo_path(OUT),
                "benchmark": portable_repo_path(BENCH),
            },
        },
    )

    review_md = build_review_markdown(questions, outcomes, scores, sheet, mapping)
    internal = REPO_ROOT / "docs_internal" / "m6"
    internal.mkdir(parents=True, exist_ok=True)
    (internal / "m6_3_answer_review.md").write_text(review_md, encoding="utf-8")

    abs_hits = scan_abs_paths(OUT)
    dump_json(
        OUT / "artifact_path_scan.json",
        {"absolute_path_hits": abs_hits, "ok": not abs_hits},
    )
    print(
        json.dumps(
            {
                "n_scores": len(scores),
                "n_deterministic": sum(1 for s in scores if s["deterministic"]),
                "n_pending": sum(1 for s in scores if s["needs_human_review"]),
                "live_graph_available": live.get("available"),
                "live_graph_ok": live.get("ok"),
                "integrity_ok": integrity["ok_world_benchmark_configs_outcomes"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
