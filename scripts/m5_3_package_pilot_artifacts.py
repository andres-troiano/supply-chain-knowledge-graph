#!/usr/bin/env python3
"""Package M5.3b pilot artifacts into versionable artifacts/m5_3_pilot/ (no secrets)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT

SRC_INDEX = REPO_ROOT / "retrieval_output" / "semantic" / "indexes" / "real_v1"
SRC_PILOT = REPO_ROOT / "retrieval_output" / "semantic" / "pilot_m5_3"
SRC_LEDGER = REPO_ROOT / "retrieval_output" / "semantic_usage_ledger.json"
OUT = REPO_ROOT / "artifacts" / "m5_3_pilot"


def _sanitize_ledger(raw: dict) -> dict:
    """Drop anything that could look like credentials; keep usage accounting."""
    keep = {
        "entries": [],
        "totals": raw.get("totals"),
        "model_rates": raw.get("model_rates"),
        "notes": [
            "Sanitized usage ledger snapshot for M5.3b pilot.",
            "No API keys or secrets included.",
        ],
    }
    for e in raw.get("entries") or []:
        keep["entries"].append(
            {
                k: e.get(k)
                for k in (
                    "kind",
                    "purpose",
                    "model",
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "cost_usd",
                    "cache_status",
                    "timestamp",
                    "n_texts",
                    "dimensions",
                )
                if k in e or e.get(k) is not None
            }
        )
    return keep


def _analysis(results: list[dict], summary: dict, replay: list[dict] | None) -> dict:
    rows = []
    for e in results:
        p = e["result"]["answer"]["payload"]
        interp = p.get("interpretation") or {}
        sel = p.get("selection") or {}
        seeds = [
            f"{s['entity_type']}:{s['entity_id']}" for s in (p.get("seeds") or [])
        ]
        agg = p.get("aggregated_answer") or {}
        structural = {
            "operation": agg.get("operation") or interp.get("structural_operation"),
            "distinct_order_count": agg.get("distinct_order_count"),
            "n_distinct_order_ids": len(agg.get("distinct_order_ids") or [])
            if isinstance(agg.get("distinct_order_ids"), list)
            else None,
            "n_distinct_item_ids": len(agg.get("distinct_item_ids") or [])
            if isinstance(agg.get("distinct_item_ids"), list)
            else None,
            "n_distinct_dependent_ids": len(agg.get("distinct_dependent_ids") or [])
            if isinstance(agg.get("distinct_dependent_ids"), list)
            else None,
            "empty_seeds": agg.get("empty_seeds"),
            "n_excluded_claims": len(p.get("excluded_claims") or []),
            "n_matched_assertions": len(p.get("matched_assertions") or []),
        }
        assess = e.get("assessment") or {}
        rows.append(
            {
                "question": e["question_id"],
                "category": e.get("category"),
                "text": e.get("text"),
                "interpretation": {
                    "mode": interp.get("source"),
                    "semantic_subquery": interp.get("semantic_subquery"),
                    "requested_seed_type": interp.get("requested_seed_type"),
                    "structural_operation": interp.get("structural_operation"),
                },
                "candidate_retrieval": {
                    "n_entity_candidates": len((p.get("candidates") or {}).get("entities") or []),
                    "n_assertion_candidates": len(
                        (p.get("candidates") or {}).get("assertions") or []
                    ),
                },
                "selected_seeds": seeds,
                "selection": {
                    "mode": sel.get("mode"),
                    "status": sel.get("status"),
                    "n_selected_units": len(sel.get("selected_unit_ids") or []),
                    "n_ambiguous_units": len(sel.get("ambiguous_unit_ids") or []),
                },
                "structural_result": structural,
                "assessment": assess.get("assessment") if isinstance(assess, dict) else assess,
                "main_limitation": None,
                "wall_ms": e.get("wall_ms"),
            }
        )

    # Explicit limitation notes (pilot analysis; not prompt tuning)
    limitations = {
        "S01": "LLM relevance narrowed storm paraphrase set; similarity-only would over-select.",
        "S02": "Interpretation drifted to fact_evidence (not exposure); facility seeds from AFFECTS assertions under that op.",
        "S03": "Structured GINC recovered alongside documentary labor incidents (broad concept match).",
        "S04": "Multi-seed exposure union demonstrated; downstream answer depends on selected incident seeds.",
        "S05": "Catalog alias match succeeded for GITM-0001.",
        "S06": "Named facility lexical-friendly case; vector path also recovered GFAC-000201.",
        "S07": "Negative PRODUCES claim discoverable and epistemically excluded from positive production expansion; claim_retrieval still surfaces entity_hit seeds.",
        "S08": "Rejected flood claim retrieved then excluded; no positive expansion seeds (correct).",
        "S09": "Unresolved facility assertion excluded; item entity_hit under claim_retrieval remains.",
        "S10": "Correct item seed; empty transitive dependents reflect frozen graph BOM (GITM-0001 has no USED_IN edges), not a retrieval miss.",
        "S11": "Expected incident recovered; extra Malmo incident/facility selections broaden alternative-source answer.",
        "S12": "Conflicting lead-time claim retained as non-canonical evidence; no positive seed.",
    }
    for row in rows:
        row["main_limitation"] = limitations.get(row["question"])

    # Comparisons / epistemic / multi-seed summaries from traces
    comparisons = {}
    for e in results:
        if not e.get("comparisons"):
            continue
        qid = e["question_id"]
        p = e["result"]["answer"]["payload"]
        llm_seeds = sorted(
            f"{s['entity_type']}:{s['entity_id']}" for s in (p.get("seeds") or [])
        )
        sim = e["comparisons"].get("similarity_only") or {}
        sim_seeds = sorted(
            f"{s['entity_type']}:{s['entity_id']}" for s in (sim.get("seeds") or [])
        )
        comparisons[qid] = {
            "llm_relevance_seeds": llm_seeds,
            "similarity_only_seeds": sim_seeds,
            "seeds_added_by_similarity_only": sorted(set(sim_seeds) - set(llm_seeds)),
            "seeds_removed_by_llm_selector": sorted(set(sim_seeds) - set(llm_seeds)),
            "seeds_kept_only_under_llm": sorted(set(llm_seeds) - set(sim_seeds)),
        }

    multi_seed = {}
    for e in results:
        p = e["result"]["answer"]["payload"]
        seeds = p.get("seeds") or []
        if len(seeds) < 2:
            continue
        agg = p.get("aggregated_answer") or {}
        per = p.get("per_seed_results") or []
        multi_seed[e["question_id"]] = {
            "n_seeds": len(seeds),
            "seeds": [f"{s['entity_type']}:{s['entity_id']}" for s in seeds],
            "aggregate": {
                k: (len(v) if isinstance(v, list) else v)
                for k, v in agg.items()
                if k
                in {
                    "operation",
                    "distinct_order_count",
                    "distinct_order_ids",
                    "distinct_item_ids",
                    "distinct_dependent_ids",
                    "empty_seeds",
                    "note",
                }
            },
            "n_per_seed_results": len(per),
        }

    epistemic = {}
    for e in results:
        p = e["result"]["answer"]["payload"]
        excl = p.get("excluded_claims") or []
        if not excl and e["question_id"] not in {"S07", "S08", "S09", "S12"}:
            continue
        epistemic[e["question_id"]] = {
            "excluded_claims": [
                {
                    "assertion_uid": c.get("assertion_uid"),
                    "reason": c.get("reason"),
                    "disposition": c.get("disposition"),
                    "support_role": c.get("support_role"),
                    "polarity": (c.get("metadata") or {}).get("predicate")
                    and (c.get("metadata") or {}).get("polarity"),
                    "predicate": (c.get("metadata") or {}).get("predicate"),
                }
                for c in excl
            ],
            "positive_seeds": [
                f"{s['entity_type']}:{s['entity_id']}" for s in (p.get("seeds") or [])
            ],
        }

    cost = {
        "pilot_summary": summary,
        "replay_full_matches": None
        if replay is None
        else sum(
            1
            for r in replay
            if r.get("seeds_match")
            and r.get("selection_match")
            and r.get("aggregate_match")
        ),
        "replay_n": None if replay is None else len(replay),
    }

    return {
        "question_level_table": rows,
        "comparisons_similarity_vs_llm": comparisons,
        "multi_seed_cases": multi_seed,
        "epistemic_cases": epistemic,
        "cost_and_replay": cost,
        "notes": [
            "Development pilot diagnostics; not a formal M6 benchmark.",
            "Do not treat cosine similarity as calibrated relevance probability.",
            "Seed precision/recall do not translate directly into expanded-answer metrics.",
        ],
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    index_dst = OUT / "real_v1_index"
    if index_dst.exists():
        shutil.rmtree(index_dst)
    shutil.copytree(SRC_INDEX, index_dst)

    pilot_dst = OUT / "pilot_run"
    if pilot_dst.exists():
        shutil.rmtree(pilot_dst)
    shutil.copytree(SRC_PILOT, pilot_dst)

    if SRC_LEDGER.exists():
        ledger = json.loads(SRC_LEDGER.read_text(encoding="utf-8"))
        (OUT / "usage_ledger_sanitized.json").write_text(
            json.dumps(_sanitize_ledger(ledger), indent=2) + "\n", encoding="utf-8"
        )

    results = json.loads((SRC_PILOT / "pilot_results.json").read_text(encoding="utf-8"))
    summary = json.loads((SRC_PILOT / "pilot_summary.json").read_text(encoding="utf-8"))
    replay_path = SRC_PILOT / "offline_replay.json"
    replay = (
        json.loads(replay_path.read_text(encoding="utf-8")) if replay_path.exists() else None
    )
    analysis = _analysis(results, summary, replay)
    (OUT / "analysis.json").write_text(
        json.dumps(analysis, indent=2) + "\n", encoding="utf-8"
    )

    # Strip query vectors from a slim results copy for optional review (full vectors remain in pilot_run)
    slim = []
    for e in results:
        slim.append(
            {
                "question_id": e["question_id"],
                "category": e.get("category"),
                "text": e.get("text"),
                "assessment": e.get("assessment"),
                "wall_ms": e.get("wall_ms"),
                "has_query_vector": bool(e.get("query_vector")),
                "query_vector_dims": len(e.get("query_vector") or []),
                "selection": e["result"]["answer"]["payload"].get("selection"),
                "seeds": e["result"]["answer"]["payload"].get("seeds"),
                "excluded_claims": e["result"]["answer"]["payload"].get("excluded_claims"),
                "aggregated_answer_summary": {
                    k: (
                        len(v)
                        if isinstance(v, list)
                        else v
                    )
                    for k, v in (
                        e["result"]["answer"]["payload"].get("aggregated_answer") or {}
                    ).items()
                    if k
                    in {
                        "operation",
                        "distinct_order_count",
                        "distinct_order_ids",
                        "distinct_item_ids",
                        "distinct_dependent_ids",
                        "empty_seeds",
                        "note",
                    }
                },
            }
        )
    (OUT / "pilot_outcomes_slim.json").write_text(
        json.dumps(slim, indent=2) + "\n", encoding="utf-8"
    )

    manifest = {
        "artifact_dir": str(OUT.relative_to(REPO_ROOT)),
        "contents": sorted(p.name for p in OUT.iterdir()),
        "index_bytes": sum(f.stat().st_size for f in index_dst.rglob("*") if f.is_file()),
        "pilot_bytes": sum(f.stat().st_size for f in pilot_dst.rglob("*") if f.is_file()),
        "embedding_model": summary.get("embedding_model"),
        "llm_model": summary.get("llm_model"),
        "spend_usd": summary.get("spend_usd"),
        "paid_requests": summary.get("paid_requests"),
        "offline_replay_present": replay is not None,
        "secrets_excluded": True,
    }
    (OUT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
