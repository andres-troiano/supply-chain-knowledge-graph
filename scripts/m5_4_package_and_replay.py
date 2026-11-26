#!/usr/bin/env python3
"""Package M5.4b artifacts and verify offline replay (no paid calls)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.qa.deserialize import retrieval_result_from_dict
from supply_chain_kg.qa.generate import coerce_provider_answer
from supply_chain_kg.qa.llm_ops import _generated_from_provider
from supply_chain_kg.qa.pipeline import assemble_from_retrieval, validate_and_render
from supply_chain_kg.qa.models import QAStrategy
from supply_chain_kg.retrieval.serialize import to_jsonable

SRC = REPO_ROOT / "retrieval_output" / "qa" / "pilot_m5_4"
LEDGER = REPO_ROOT / "retrieval_output" / "qa_usage_ledger.json"
OUT = REPO_ROOT / "artifacts" / "m5_4_pilot"


def sanitize_ledger(raw: dict) -> dict:
    entries = []
    for e in raw.get("entries") or []:
        entries.append(
            {
                k: e.get(k)
                for k in (
                    "timestamp",
                    "document_id",
                    "configuration_id",
                    "input_tokens",
                    "output_tokens",
                    "cached_input_tokens",
                    "estimated_cost_usd",
                    "status",
                    "metadata",
                )
                if k in e
            }
        )
    return {
        "pricing_version": raw.get("pricing_version"),
        "model": raw.get("model"),
        "estimated_spend_usd": raw.get("estimated_spend_usd"),
        "paid_requests": raw.get("paid_requests"),
        "entries": entries,
        "notes": ["Sanitized M5.4b usage ledger; no secrets."],
    }


def replay_case(entry: dict) -> dict:
    qa = entry["qa"]
    rr_raw = qa.get("retrieval_result")
    if rr_raw is None:
        return {
            "case_id": entry["case_id"],
            "replayed": False,
            "reason": "no_retrieval_result",
        }
    rr = retrieval_result_from_dict(rr_raw)
    assembled, registry = assemble_from_retrieval(
        rr,
        question=entry["question"],
        strategy=entry["strategy"],
        context_config=ContextConfig(
            max_result_ids_in_context=int(
                ((qa.get("assembled_context") or {}).get("counts") and 40)
                or ((qa.get("assembled_context") or {}).get("budget") and 40)
                or 40
            )
        ),
    )
    # Prefer original max_result_ids from truncation metadata
    omit = ((qa.get("assembled_context") or {}).get("truncation") or {}).get(
        "omitted_result_id_count"
    )
    included = len((qa.get("assembled_context") or {}).get("included_result_ids") or [])
    if included:
        assembled, registry = assemble_from_retrieval(
            rr,
            question=entry["question"],
            strategy=entry["strategy"],
            context_config=ContextConfig(max_result_ids_in_context=included),
        )

    gen_raw = qa.get("generation")
    if gen_raw is None:
        return {
            "case_id": entry["case_id"],
            "replayed": True,
            "generation_replayed": False,
            "assembled_count_match": (
                (assembled.computed_results or {}).get("counts")
                == ((qa.get("assembled_context") or {}).get("computed_results") or {}).get("counts")
            ),
        }

    provider = coerce_provider_answer(gen_raw.get("raw") or gen_raw)
    generation = _generated_from_provider(provider, source="simulated")
    validation, rendered = validate_and_render(generation, assembled, registry)
    orig_val = qa.get("validation") or {}
    return {
        "case_id": entry["case_id"],
        "replayed": True,
        "generation_replayed": True,
        "validation_issues_match": sorted(validation.issues)
        == sorted(orig_val.get("issues") or []),
        "references_valid_match": validation.references_valid
        == orig_val.get("references_valid"),
        "fallback_match": validation.used_deterministic_fallback
        == orig_val.get("used_deterministic_fallback"),
        "rendered_presentation_match": rendered.presentation
        == (qa.get("rendered") or {}).get("presentation"),
        "assembled_counts": assembled.computed_results.get("counts"),
    }


def question_table(results: list[dict]) -> list[dict]:
    rows = []
    for e in results:
        a = e.get("assessment") or {}
        qa = e["qa"]
        rows.append(
            {
                "Case": e["case_id"],
                "Mode": e["mode"],
                "Strategy": e["strategy"],
                "Retrieval assessment": a.get("retrieval_assessment"),
                "Context assessment": a.get("context_assessment"),
                "Raw generation assessment": a.get("raw_generation_assessment"),
                "Final answer assessment": a.get("final_answer_assessment"),
                "Citation assessment": a.get("citation_assessment"),
                "Fallback / limitation": a.get("fallback_or_limitation")
                or (
                    "deterministic_fallback"
                    if (qa.get("validation") or {}).get("used_deterministic_fallback")
                    else None
                ),
            }
        )
    return rows


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    shutil.copytree(SRC, OUT / "pilot_run")
    if LEDGER.exists():
        (OUT / "usage_ledger_sanitized.json").write_text(
            json.dumps(sanitize_ledger(json.loads(LEDGER.read_text())), indent=2) + "\n",
            encoding="utf-8",
        )

    results = json.loads((SRC / "pilot_results.json").read_text(encoding="utf-8"))
    summary = json.loads((SRC / "pilot_summary.json").read_text(encoding="utf-8"))
    replay = [replay_case(e) for e in results]
    (OUT / "offline_replay.json").write_text(
        json.dumps(to_jsonable(replay), indent=2) + "\n", encoding="utf-8"
    )
    analysis = {
        "question_level_table": question_table(results),
        "ledger": summary.get("ledger"),
        "ginc013_exposure_count": summary.get("ginc013_exposure_count"),
        "security_readonly_verified": summary.get("security_readonly_verified"),
        "replay": {
            "n": len(replay),
            "n_with_generation": sum(1 for r in replay if r.get("generation_replayed")),
            "validation_issues_matches": sum(
                1 for r in replay if r.get("validation_issues_match")
            ),
            "fallback_matches": sum(1 for r in replay if r.get("fallback_match")),
        },
        "notes": [
            "Development pilot; not a formal M6 benchmark.",
            "Relevance cache hits from M5.3 semantic cache reused where applicable.",
            "G02: raw generation distinguished 23 vs 9 but cited N1 → deterministic fallback.",
        ],
    }
    (OUT / "analysis.json").write_text(
        json.dumps(to_jsonable(analysis), indent=2) + "\n", encoding="utf-8"
    )
    manifest = {
        "artifact_dir": str(OUT.relative_to(REPO_ROOT)),
        "contents": sorted(p.name for p in OUT.iterdir()),
        "spend_usd": summary.get("ledger", {}).get("estimated_spend_usd"),
        "paid_requests": summary.get("ledger", {}).get("paid_requests"),
        "model": summary.get("model"),
        "secrets_excluded": True,
        "offline_replay": analysis["replay"],
    }
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
