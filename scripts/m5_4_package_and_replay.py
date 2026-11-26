#!/usr/bin/env python3
"""M5.4 offline replay / packaging helpers (no paid calls).

Default: write integrity-remediation replay reports without modifying frozen
``artifacts/m5_4_pilot/`` historical captures.

Use ``--repackage-frozen`` only when intentionally refreshing the packaged
artifact tree (forbidden during integrity remediation verification).
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.qa.replay import replay_case
from supply_chain_kg.retrieval.serialize import to_jsonable

SRC = REPO_ROOT / "retrieval_output" / "qa" / "pilot_m5_4"
LEDGER = REPO_ROOT / "retrieval_output" / "qa_usage_ledger.json"
FROZEN_OUT = REPO_ROOT / "artifacts" / "m5_4_pilot"
REMEDIATION_OUT = REPO_ROOT / "artifacts" / "m5_4_integrity_remediation"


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


def _summarize(replay: list[dict]) -> dict:
    return {
        "n": len(replay),
        "n_with_generation": sum(1 for r in replay if r.get("generation_replayed")),
        "validation_issues_matches": sum(
            1 for r in replay if r.get("validation_issues_match")
        ),
        "fallback_matches": sum(1 for r in replay if r.get("fallback_match")),
        "truncated_retrieval_inputs": sum(
            1 for r in replay if r.get("retrieval_payload_truncated")
        ),
        "mismatched_cases": [
            r["case_id"]
            for r in replay
            if r.get("generation_replayed") and r.get("validation_issues_match") is False
        ],
    }


def run_replay_report(results: list[dict], out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    historical = [replay_case(e, mode="historical") for e in results]
    full_pipeline = [replay_case(e, mode="full_pipeline") for e in results]
    (out_dir / "historical_replay.json").write_text(
        json.dumps(to_jsonable(historical), indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "full_pipeline_replay.json").write_text(
        json.dumps(to_jsonable(full_pipeline), indent=2) + "\n", encoding="utf-8"
    )
    analysis = {
        "question_level_table": question_table(results),
        "historical_replay": _summarize(historical),
        "full_pipeline_replay": _summarize(full_pipeline),
        "notes": [
            "historical_replay uses frozen assembled_context + reference_registry + generation.",
            "full_pipeline_replay reassembles from retrieval_result; truncated historical "
            "semantic payloads (G05/M1/M2) cannot recover omitted IDs.",
            "Frozen artifacts under artifacts/m5_4_pilot/ are not modified by default.",
        ],
    }
    (out_dir / "replay_analysis.json").write_text(
        json.dumps(to_jsonable(analysis), indent=2) + "\n", encoding="utf-8"
    )
    return analysis


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repackage-frozen",
        action="store_true",
        help="Copy pilot_m5_4 into artifacts/m5_4_pilot (destructive to that tree).",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="Pilot results directory (default: retrieval_output/qa/pilot_m5_4 or frozen).",
    )
    args = parser.parse_args()

    source = args.source
    if source is None:
        if (SRC / "pilot_results.json").exists():
            source = SRC
        else:
            source = FROZEN_OUT / "pilot_run"

    results = json.loads((source / "pilot_results.json").read_text(encoding="utf-8"))
    summary_path = source / "pilot_summary.json"
    summary = (
        json.loads(summary_path.read_text(encoding="utf-8"))
        if summary_path.exists()
        else {}
    )

    if args.repackage_frozen:
        if FROZEN_OUT.exists():
            shutil.rmtree(FROZEN_OUT)
        FROZEN_OUT.mkdir(parents=True)
        shutil.copytree(source, FROZEN_OUT / "pilot_run")
        if LEDGER.exists():
            (FROZEN_OUT / "usage_ledger_sanitized.json").write_text(
                json.dumps(sanitize_ledger(json.loads(LEDGER.read_text())), indent=2)
                + "\n",
                encoding="utf-8",
            )
        # Preserve legacy single offline_replay.json as historical-mode summary only.
        hist = [replay_case(e, mode="historical") for e in results]
        (FROZEN_OUT / "offline_replay.json").write_text(
            json.dumps(to_jsonable(hist), indent=2) + "\n", encoding="utf-8"
        )
        analysis = {
            "question_level_table": question_table(results),
            "ledger": summary.get("ledger"),
            "ginc013_exposure_count": summary.get("ginc013_exposure_count"),
            "security_readonly_verified": summary.get("security_readonly_verified"),
            "replay": _summarize(hist),
            "notes": [
                "Repackaged with historical replay mode (frozen assembled contexts).",
                "See artifacts/m5_4_integrity_remediation for dual-mode reports.",
            ],
        }
        (FROZEN_OUT / "analysis.json").write_text(
            json.dumps(to_jsonable(analysis), indent=2) + "\n", encoding="utf-8"
        )
        manifest = {
            "artifact_dir": str(FROZEN_OUT.relative_to(REPO_ROOT)),
            "contents": sorted(p.name for p in FROZEN_OUT.iterdir()),
            "spend_usd": summary.get("ledger", {}).get("estimated_spend_usd"),
            "paid_requests": summary.get("ledger", {}).get("paid_requests"),
            "model": summary.get("model"),
            "secrets_excluded": True,
            "offline_replay": analysis["replay"],
        }
        (FROZEN_OUT / "MANIFEST.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )

    report = run_replay_report(results, REMEDIATION_OUT)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
