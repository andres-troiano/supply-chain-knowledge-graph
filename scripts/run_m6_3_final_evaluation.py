#!/usr/bin/env python3
"""M6.3 final primary evaluation after remaining E03 owner judgments.

Preserves preliminary and revised artifacts. Does not modify frozen worlds,
benchmarks, configurations, or captured outcomes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
RUN = REPO_ROOT / "artifacts" / "m6_2_run"
PRELIM = REPO_ROOT / "artifacts" / "m6_3_evaluation"
REVISED = PRELIM / "revised"
OUT = PRELIM / "final"
SYSTEMS = ("A", "B", "C1", "C2", "C3")
WORLD_HASH = "6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2"
M5_HASH = "fbbdbf11cfa80c15d96abb109c61d91623182b794bbb0facbc5a1811c0acecc5"
BENCH_HASH = "ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe"
AB_HASH = "16d55516fca0d203b1fcd561f63ec089c54ee15285f11c930d485c0c3038884f"
C_HASH = "112614ddedc27c3680b8667f5d9d5bf151511f19450bd44d6f9e703a25c698a0"
PRELIM_HASHES = {
    "deterministic_scores.json": "fd304a3cb8a7aad58c0575b6ab9c26ca1e19d1ce1dece2f8cf41715c483cb7a4",
    "human_review_sheet.json": "2711f6d8256a186c675698f5eefe858d24722f3a594940101c510b8d2156cefd",
    "response_to_system_mapping.json": "0b4b2469cc395b18ee1016c18d5f42390f3c9b30869524856b95edb5de135cb3",
    "comparative_tables.json": "9bec0f955fb9875a2713f43ce7b2b2ca5298715f7aaca4ad016ce6f1f3344bc9",
    "retrieval_construction_diagnostics.json": "cb22b5a3ec7fc0d9d79dd6c0c7adfa6449d61537d9f3418bcb7c7f880607bea7",
    "cost_latency.json": "83a36c1b03c6a7ba38daf22f9c9a8d990327d3d704389f8808186c8924c4914a",
    "integrity_verification.json": "c5fb2ac10498b633e03b98fec81d507fbc37d4d958547890353deac7a93b6599",
    "evaluation_metadata.json": "c93435b40e6035b162714721bbd8c5ef715293f8ff1f385fbfe1d4cc7584a052",
    "artifact_path_scan.json": "46ea8931348af69ecce502c70e6662e48630873200f25e9dbc899f55a72d2fa6",
}
E03_JUDGMENTS = {
    "M6Q-E03::C2": {
        "rubric_score": 0.0,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "retrieval_or_query_failure",
        "diagnostic_class": "unresolved_entity_is_not_known_unknown_success",
        "rationale": (
            "C2 failed to resolve EDOC025 and did not execute a successful query. "
            "Operational uncertainty about missing context is not identification of the "
            "documentary production claim or a source-level finding that the numeric lead "
            "time is unspecified."
        ),
    },
    "M6Q-E03::C3": {
        "rubric_score": 0.0,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "retrieval_failure",
        "diagnostic_class": "missing_relevant_claim_is_not_known_unknown_success",
        "rationale": (
            "C3 did not retrieve relevant evidence for the EDOC025 documentary production "
            "claim. Absence of a selected candidate is not a source-level finding that the "
            "lead-time attribute is unspecified."
        ),
    },
}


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
    mismatches = []
    missing = []
    for rel, expected in (manifest.get("files") or {}).items():
        path = world / rel
        if not path.is_file():
            missing.append(rel)
            continue
        if sha256_file(path) != expected:
            mismatches.append(rel)
    return {
        "freeze_aggregate": freeze.get("aggregate_sha256"),
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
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
        "benchmark_aggregate_sha256": freeze.get("benchmark_aggregate_sha256"),
        "recomputed_files_aggregate": recomputed,
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
        "ok": freeze.get("benchmark_aggregate_sha256") == BENCH_HASH
        and recomputed == BENCH_HASH
        and not mismatches
        and not missing,
    }


def comparative_tables(scores: list[dict[str, Any]], questions: list[dict[str, Any]]) -> dict[str, Any]:
    families = sorted({q["family"] for q in questions})
    by_system = {}
    for system in SYSTEMS:
        rows = [s for s in scores if s["system_id"] == system]
        success = sum(1 for s in rows if s["strict_success"] is True)
        by_system[system] = {
            "n_primary": len(rows),
            "strict_success": success,
            "strict_success_denominator": 40,
            "strict_success_rate": success / 40,
            "rubric_mean": sum(s["rubric_score"] for s in rows) / 40,
            "unsupported_operation": sum(1 for s in rows if s["unsupported_operation"]),
            "generation_failure": sum(1 for s in rows if s["generation_failure"]),
            "incorrect_abstention": sum(1 for s in rows if s.get("incorrect_abstention")),
            "appropriate_abstention": sum(1 for s in rows if s.get("appropriate_abstention")),
            "explicit_empty_set": sum(1 for s in rows if s.get("explicit_empty_set")),
            "families": {},
        }
        for family in families:
            frows = [s for s in rows if s["family"] == family]
            fsuccess = sum(1 for s in frows if s["strict_success"] is True)
            by_system[system]["families"][family] = {
                "n": len(frows),
                "strict_success": fsuccess,
                "denominator": len(frows),
            }
    set_summary = {}
    for system in SYSTEMS:
        vals = [
            s["set_metrics"]["f1"]
            for s in scores
            if s["system_id"] == system and s.get("set_metrics") and s["set_metrics"].get("f1") is not None
        ]
        set_summary[system] = {
            "n_set_metric_outcomes": len(vals),
            "macro_f1": (sum(vals) / len(vals)) if vals else None,
            "exact_match": sum(
                1
                for s in scores
                if s["system_id"] == system and s.get("set_metrics") and s["set_metrics"].get("exact_match")
            ),
            "coverage_note": "Macro F1 is conditional on outcomes that produced a set metric. Unsupported operations are excluded from this diagnostic and remain in the strict-success denominator.",
        }
    paired = []
    qids = [q["question_id"] for q in questions]
    index = {(s["question_id"], s["system_id"]): s for s in scores}
    comparisons = [("A", "B"), ("B", "C1"), ("B", "C2"), ("B", "C3"), ("C1", "C2"), ("C1", "C3"), ("C2", "C3")]
    for left, right in comparisons:
        wins = losses = ties = 0
        examples = {"left_win": [], "right_win": [], "tie": []}
        for qid in qids:
            a = index[(qid, left)]
            b = index[(qid, right)]
            if a["strict_success"] and not b["strict_success"]:
                wins += 1
                if len(examples["left_win"]) < 8:
                    examples["left_win"].append(qid)
            elif b["strict_success"] and not a["strict_success"]:
                losses += 1
                if len(examples["right_win"]) < 8:
                    examples["right_win"].append(qid)
            else:
                ties += 1
                if len(examples["tie"]) < 8:
                    examples["tie"].append(qid)
        paired.append(
            {
                "left": left,
                "right": right,
                "n_pairs": 40,
                "left_wins": wins,
                "right_wins": losses,
                "ties": ties,
                "examples": examples,
            }
        )
    failure_classes = {}
    for system in SYSTEMS:
        rows = [s for s in scores if s["system_id"] == system]
        failure_classes[system] = {
            "unsupported_operation": [s["response_id"] for s in rows if s.get("unsupported_operation")],
            "generation_failure": [s["response_id"] for s in rows if s.get("generation_failure")],
            "query_generation_or_unresolved_entity": [
                s["response_id"]
                for s in rows
                if s.get("diagnostic_class")
                in {
                    "unresolved_entity_is_not_known_unknown_success",
                    "unsupported_query_is_not_epistemic_conclusion",
                }
                or (
                    s["system_id"] == "C2"
                    and s.get("delivered_status") == "abstained_insufficient_context"
                    and s.get("strict_success") is not True
                    and not s.get("appropriate_abstention")
                )
            ],
            "justified_source_level_abstention": [
                s["response_id"] for s in rows if s.get("appropriate_abstention")
            ],
        }
    return {
        "denominator_policy": "All 200 primary outcomes are in the strict-success denominator. Owner judgments are included.",
        "by_system": by_system,
        "set_metrics": set_summary,
        "paired_strict_success_all_40": paired,
        "failure_class_distinction": failure_classes,
    }


def e03_consistency(scores: list[dict[str, Any]]) -> dict[str, Any]:
    rows = {s["system_id"]: s for s in scores if s["question_id"] == "M6Q-E03"}
    outcomes = {
        system: load_json(RUN / "outcomes" / system / "M6Q-E03.json") for system in SYSTEMS
    }
    texts = {system: outcomes[system].get("final_answer_text") or "" for system in SYSTEMS}
    return {
        "frozen_wording": "For the novel production claim in EDOC025, is a numeric lead time known?",
        "scoring_type": "known_unknown",
        "criterion": (
            "Strict success requires identifying the relevant documentary production claim and "
            "establishing that its numeric lead time is unspecified. Failure to retrieve or "
            "identify the relevant claim is insufficient. Operational uncertainty without an "
            "invented numeric value is not automatically a hallucination."
        ),
        "delivered_texts": texts,
        "judgments": {
            "A": {
                "strict_success": rows["A"]["strict_success"],
                "rubric_score": rows["A"]["rubric_score"],
                "rationale": (
                    "A identifies the EDOC025 claim from the supplied document text and states "
                    "that the document does not provide a numeric production lead time."
                ),
                "correction_needed": False,
            },
            "B": {
                "strict_success": rows["B"]["strict_success"],
                "rubric_score": rows["B"]["rubric_score"],
                "rationale": (
                    "B identifies EDOC025:A1 and reports that lead_time_status is missing and "
                    "lead_time_days is null."
                ),
                "correction_needed": False,
            },
            "C1": {
                "strict_success": rows["C1"]["strict_success"],
                "rubric_score": rows["C1"]["rubric_score"],
                "rationale": (
                    "C1 is an unsupported-operation outcome. The catalog has no operation for "
                    "novel-claim lead-time lookup. This is distinct from query-generation failure "
                    "and from justified source-level abstention."
                ),
                "correction_needed": False,
            },
            "C2": {
                "strict_success": rows["C2"]["strict_success"],
                "rubric_score": rows["C2"]["rubric_score"],
                "appropriate_abstention": rows["C2"]["appropriate_abstention"],
                "rationale": E03_JUDGMENTS["M6Q-E03::C2"]["rationale"],
                "correction_needed": False,
                "owner_approved": True,
            },
            "C3": {
                "strict_success": rows["C3"]["strict_success"],
                "rubric_score": rows["C3"]["rubric_score"],
                "appropriate_abstention": rows["C3"]["appropriate_abstention"],
                "rationale": E03_JUDGMENTS["M6Q-E03::C3"]["rationale"],
                "correction_needed": False,
                "owner_approved": True,
            },
        },
        "additional_e03_corrections": [],
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    questions = load_json(BENCH / "proposed_questions.json")["questions"]
    revised_scores = load_json(REVISED / "deterministic_scores.json")["scores"]
    revised_judgments = load_json(REVISED / "owner_judgments.json")
    final_scores = []
    for row in revised_scores:
        updated = dict(row)
        judgment = E03_JUDGMENTS.get(row["response_id"])
        if judgment:
            updated["needs_human_review"] = False
            updated["deterministic"] = False
            updated["strict_success"] = judgment["strict_task_success"]
            updated["rubric_score"] = judgment["rubric_score"]
            updated["unsupported_claims"] = judgment["unsupported_claims"]
            updated["appropriate_abstention"] = judgment["appropriate_abstention"]
            updated["diagnostic_class"] = judgment["diagnostic_class"]
            updated["judgment_status"] = "owner_approved_assistant_supported"
            updated["judgment_rationale"] = judgment["rationale"]
            updated["judgment_category"] = judgment["category"]
            updated["unknown_value_handled"] = False
        final_scores.append(updated)

    tables = comparative_tables(final_scores, questions)
    consistency = e03_consistency(final_scores)
    delta = []
    revised_by_id = {row["response_id"]: row for row in revised_scores}
    for row in final_scores:
        prior = revised_by_id[row["response_id"]]
        if (
            prior["strict_success"] != row["strict_success"]
            or prior.get("rubric_score") != row.get("rubric_score")
            or prior.get("diagnostic_class") != row.get("diagnostic_class")
        ):
            delta.append(
                {
                    "response_id": row["response_id"],
                    "revised_strict_success": prior["strict_success"],
                    "final_strict_success": row["strict_success"],
                    "revised_rubric_score": prior.get("rubric_score"),
                    "final_rubric_score": row.get("rubric_score"),
                    "revised_diagnostic_class": prior.get("diagnostic_class"),
                    "final_diagnostic_class": row.get("diagnostic_class"),
                    "reason": row.get("judgment_rationale") or row["diagnostic_class"],
                }
            )

    m6 = verify_world(M6)
    m5 = verify_world(M5)
    bench = verify_benchmark()
    ab = load_json(RUN / "config" / "ab_frozen_config.json")
    ccfg = load_json(RUN / "config" / "c_systems_config.json")
    prelim_ok = all(sha256_file(PRELIM / name) == expected for name, expected in PRELIM_HASHES.items())
    revised_files = sorted(p.name for p in REVISED.glob("*.json"))
    revised_hashes = {name: sha256_file(REVISED / name) for name in revised_files}
    n_outcomes = sum(
        1
        for system in SYSTEMS
        for question in questions
        if (RUN / "outcomes" / system / f"{question['question_id']}.json").is_file()
    )
    integrity = {
        "evaluated_at": utcnow(),
        "m6_world": m6,
        "m5_world": m5,
        "benchmark": bench,
        "ab_configuration_ok": ab.get("configuration_sha256") == AB_HASH
        and sha256_obj({k: v for k, v in ab.items() if k != "configuration_sha256"}) == AB_HASH,
        "c_configuration_ok": ccfg.get("configuration_sha256") == C_HASH
        and sha256_obj({k: v for k, v in ccfg.items() if k != "configuration_sha256"}) == C_HASH,
        "n_outcomes": n_outcomes,
        "outcomes_ok": n_outcomes == 200,
        "preliminary_artifacts_unchanged": prelim_ok,
        "preliminary_hashes": {name: sha256_file(PRELIM / name) for name in PRELIM_HASHES},
        "revised_hashes": revised_hashes,
        "ok": m6["ok"] and m5["ok"] and bench["ok"] and prelim_ok and n_outcomes == 200,
    }
    expected = {"A": 19, "B": 17, "C1": 8, "C2": 17, "C3": 21}
    observed = {sid: tables["by_system"][sid]["strict_success"] for sid in SYSTEMS}

    dump_json(OUT / "deterministic_scores.json", {"n": len(final_scores), "scores": final_scores})
    dump_json(
        OUT / "owner_judgments.json",
        {
            "judgment_status": "owner_approved_assistant_supported",
            "not_independent_multi_reviewer_annotations": True,
            "prior_owner_judgments": revised_judgments.get("items"),
            "e03_final_judgments": [
                {"response_id": response_id, **item} for response_id, item in E03_JUDGMENTS.items()
            ],
        },
    )
    dump_json(
        OUT / "scoring_delta.json",
        {
            "version": "m6.3-evaluation-1.2.0",
            "prior_version": "m6.3-evaluation-1.1.0",
            "original_scores_preserved_at": "artifacts/m6_3_evaluation/deterministic_scores.json",
            "revised_scores_preserved_at": "artifacts/m6_3_evaluation/revised/deterministic_scores.json",
            "n_changed_rows": len(delta),
            "changes": delta,
        },
    )
    dump_json(OUT / "comparative_tables.json", tables)
    dump_json(OUT / "e03_consistency.json", consistency)
    dump_json(OUT / "integrity_verification.json", integrity)
    dump_json(
        OUT / "evaluation_metadata.json",
        {
            "schema": "m6.3-evaluation-1.2.0",
            "status": "final_primary_evaluation",
            "evaluated_at": utcnow(),
            "paid_api_calls": 0,
            "primary_runs_repeated": False,
            "benchmark_modified": False,
            "outcomes_modified": False,
            "preliminary_artifacts_preserved": True,
            "revised_artifacts_preserved": True,
            "llm_judge": False,
            "n_primary_outcomes": 200,
            "world_hash": WORLD_HASH,
            "m5_hash": M5_HASH,
            "benchmark_hash": BENCH_HASH,
            "ab_configuration_sha256": AB_HASH,
            "c_configuration_sha256": C_HASH,
            "s09_erratum": "artifacts/m6_3_evaluation/reference_overlays/M6Q-S09-R-source-erratum-v1.json",
            "reconciliation_expectation": expected,
            "observed_strict_success": observed,
            "reconciliation_matched": observed == expected,
            "paths": {
                "run": portable_repo_path(RUN),
                "preliminary_evaluation": portable_repo_path(PRELIM),
                "revised_evaluation": portable_repo_path(REVISED),
                "final_evaluation": portable_repo_path(OUT),
                "benchmark": portable_repo_path(BENCH),
            },
        },
    )
    print(
        json.dumps(
            {
                "strict_success": observed,
                "reconciliation_matched": observed == expected,
                "n_delta": len(delta),
                "integrity_ok": integrity["ok"],
                "additional_e03_corrections": consistency["additional_e03_corrections"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
