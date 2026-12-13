#!/usr/bin/env python3
"""M6.3 closure evaluation: M07 correction, expansion judgments, finalized artifacts.

Preserves preliminary, revised, and 1.2.0 final primary artifacts. Does not modify
frozen worlds, benchmarks, configurations, or captured outcomes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.m6_primary_score import load_identity_index, score_delivered_answer, set_prf

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
RUN = REPO_ROOT / "artifacts" / "m6_2_run"
PRELIM = REPO_ROOT / "artifacts" / "m6_3_evaluation"
REVISED = PRELIM / "revised"
PRIMARY_120 = PRELIM / "final"
PRIMARY_OUT = PRELIM / "final_1_3_0"
EXP = REPO_ROOT / "artifacts" / "m6_3_expansion"
EXP_OUT = EXP / "final"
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
EXPANSION_JUDGMENTS = {
    "HR-EXP-M07-01": {
        "question_id": "M6Q-M07",
        "condition": "seed_local",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "rationale": "Correctly identifies the product but does not establish the required pending-order result.",
    },
    "HR-EXP-E05-01": {
        "question_id": "M6Q-E05",
        "condition": "seed_local",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "rationale": "Preserves the structured value and conflict recognition but omits the documentary value.",
    },
    "HR-EXP-S06-01": {
        "question_id": "M6Q-S06",
        "condition": "seed_local",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "rationale": "Delivers a correct but incomplete subset of transitive parents.",
    },
    "HR-EXP-S12-01": {
        "question_id": "M6Q-S12",
        "condition": "seed_local",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "rationale": "Recovers one of the two required products.",
    },
    "HR-EXP-M08-01": {
        "question_id": "M6Q-M08",
        "condition": "seed_local",
        "rubric_score": 0.0,
        "strict_task_success": False,
        "rationale": "The delivered fallback does not identify the required documents. Rejected raw generation is not credited as the delivered answer.",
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


def verify_world(world: Path, expected: str) -> dict[str, Any]:
    manifest = load_json(world / "integrity_manifest.json")
    freeze = load_json(world / "FREEZE.json")
    mismatches = [rel for rel, expected_hash in (manifest.get("files") or {}).items() if sha256_file(world / rel) != expected_hash]
    missing = [rel for rel in (manifest.get("files") or {}) if not (world / rel).is_file()]
    return {
        "ok": freeze.get("aggregate_sha256") == expected and not mismatches and not missing,
        "n_mismatches": len(mismatches),
        "n_missing": len(missing),
        "freeze_aggregate": freeze.get("aggregate_sha256"),
    }


def verify_benchmark() -> dict[str, Any]:
    freeze = load_json(BENCH / "BENCHMARK_FREEZE.json")
    files = freeze.get("files") or {}
    mismatches = [rel for rel, expected in files.items() if sha256_file(BENCH / rel) != expected]
    blob = "".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()
    recomputed = hashlib.sha256(blob).hexdigest()
    return {
        "ok": freeze.get("benchmark_aggregate_sha256") == BENCH_HASH and recomputed == BENCH_HASH and not mismatches,
        "n_mismatches": len(mismatches),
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
            by_system[system]["families"][family] = {
                "n": len(frows),
                "strict_success": sum(1 for s in frows if s["strict_success"] is True),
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
    for left, right in [("A", "B"), ("B", "C1"), ("B", "C2"), ("B", "C3"), ("C1", "C2"), ("C1", "C3"), ("C2", "C3")]:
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
    return {
        "denominator_policy": "All 200 primary outcomes are in the strict-success denominator. Owner judgments are included.",
        "by_system": by_system,
        "set_metrics": set_summary,
        "paired_strict_success_all_40": paired,
    }


def rubric_for_primary(row: dict[str, Any]) -> float:
    if row.get("rubric_score") is not None and row.get("judgment_status"):
        return float(row["rubric_score"])
    if row.get("strict_success") is True:
        return 1.0
    return float(row.get("rubric_score") or 0.0)


def main() -> None:
    questions = load_json(BENCH / "proposed_questions.json")["questions"]
    qmap = {q["question_id"]: q for q in questions}
    index = load_identity_index()
    prior_scores = load_json(PRIMARY_120 / "deterministic_scores.json")["scores"]
    prior_by_id = {row["response_id"]: row for row in prior_scores}

    final_scores = []
    m07_traces = []
    for row in prior_scores:
        updated = dict(row)
        if row["question_id"] == "M6Q-M07":
            outcome = load_json(RUN / "outcomes" / row["system_id"] / "M6Q-M07.json")
            rescored = score_delivered_answer(
                question=qmap["M6Q-M07"],
                outcome=outcome,
                index=index,
                response_id=row["response_id"],
            ).to_dict()
            for key in (
                "strict_success",
                "diagnostic_class",
                "set_metrics",
                "extracted",
                "explicit_empty_set",
                "incorrect_abstention",
                "appropriate_abstention",
                "unsupported_operation",
                "generation_failure",
                "notes",
            ):
                updated[key] = rescored.get(key)
            if updated["strict_success"] is True:
                updated["rubric_score"] = 1.0
            updated["m07_scoring_correction"] = "m6.3-m07-order-set-v1"
            m07_traces.append(
                {
                    "response_id": row["response_id"],
                    "preserved_1_2_0_strict_success": row["strict_success"],
                    "preserved_1_2_0_diagnostic_class": row["diagnostic_class"],
                    "preserved_1_2_0_extracted": row.get("extracted"),
                    "corrected_strict_success": updated["strict_success"],
                    "corrected_diagnostic_class": updated["diagnostic_class"],
                    "corrected_extracted": updated.get("extracted"),
                    "corrected_set_metrics": updated.get("set_metrics"),
                    "delivered_answer": outcome.get("final_answer_text"),
                }
            )
        else:
            updated["rubric_score"] = row.get("rubric_score")
        final_scores.append(updated)

    tables = comparative_tables(final_scores, questions)
    delta = []
    for row in final_scores:
        prior = prior_by_id[row["response_id"]]
        if (
            prior["strict_success"] != row["strict_success"]
            or prior.get("diagnostic_class") != row.get("diagnostic_class")
            or prior.get("rubric_score") != row.get("rubric_score")
        ):
            delta.append(
                {
                    "response_id": row["response_id"],
                    "preserved_strict_success": prior["strict_success"],
                    "corrected_strict_success": row["strict_success"],
                    "preserved_diagnostic_class": prior.get("diagnostic_class"),
                    "corrected_diagnostic_class": row.get("diagnostic_class"),
                    "preserved_rubric_score": prior.get("rubric_score"),
                    "corrected_rubric_score": row.get("rubric_score"),
                    "reason": "M07 gold is the pending-order set. The preserved scorer extracted incidental item identifiers as the predicted set.",
                }
            )

    prelim_ok = all(sha256_file(PRELIM / name) == expected for name, expected in PRELIM_HASHES.items())
    revised_hashes = {p.name: sha256_file(p) for p in sorted(REVISED.glob("*.json"))}
    primary_120_hashes = {p.name: sha256_file(p) for p in sorted(PRIMARY_120.glob("*.json"))}
    n_outcomes = sum(
        1
        for system in SYSTEMS
        for question in questions
        if (RUN / "outcomes" / system / f"{question['question_id']}.json").is_file()
    )
    ab = load_json(RUN / "config" / "ab_frozen_config.json")
    ccfg = load_json(RUN / "config" / "c_systems_config.json")
    integrity = {
        "evaluated_at": utcnow(),
        "m6_world": verify_world(M6, WORLD_HASH),
        "m5_world": verify_world(M5, M5_HASH),
        "benchmark": verify_benchmark(),
        "ab_configuration_ok": ab.get("configuration_sha256") == AB_HASH
        and sha256_obj({k: v for k, v in ab.items() if k != "configuration_sha256"}) == AB_HASH,
        "c_configuration_ok": ccfg.get("configuration_sha256") == C_HASH
        and sha256_obj({k: v for k, v in ccfg.items() if k != "configuration_sha256"}) == C_HASH,
        "n_outcomes": n_outcomes,
        "preliminary_artifacts_unchanged": prelim_ok,
        "revised_hashes": revised_hashes,
        "primary_1_2_0_hashes": primary_120_hashes,
        "ok": prelim_ok and n_outcomes == 200,
    }
    integrity["ok"] = (
        integrity["ok"]
        and integrity["m6_world"]["ok"]
        and integrity["m5_world"]["ok"]
        and integrity["benchmark"]["ok"]
        and integrity["ab_configuration_ok"]
        and integrity["c_configuration_ok"]
    )

    dump_json(PRIMARY_OUT / "deterministic_scores.json", {"n": len(final_scores), "scores": final_scores})
    dump_json(PRIMARY_OUT / "comparative_tables.json", tables)
    dump_json(
        PRIMARY_OUT / "m07_scoring_correction.json",
        {
            "correction_id": "m6.3-m07-order-set-v1",
            "scope": "M6Q-M07 only",
            "defect": "set_equality defaulted to item identifiers; M07 gold is the pending-order set",
            "preserved_primary_version": "m6.3-evaluation-1.2.0",
            "traces": m07_traces,
        },
    )
    dump_json(
        PRIMARY_OUT / "scoring_delta.json",
        {
            "version": "m6.3-evaluation-1.3.0",
            "prior_version": "m6.3-evaluation-1.2.0",
            "preserved_1_2_0_scores": "artifacts/m6_3_evaluation/final/deterministic_scores.json",
            "n_changed_rows": len(delta),
            "changes": delta,
        },
    )
    dump_json(PRIMARY_OUT / "integrity_verification.json", integrity)
    observed = {sid: tables["by_system"][sid]["strict_success"] for sid in SYSTEMS}
    dump_json(
        PRIMARY_OUT / "evaluation_metadata.json",
        {
            "schema": "m6.3-evaluation-1.3.0",
            "status": "final_primary_evaluation_after_m07_correction",
            "evaluated_at": utcnow(),
            "paid_api_calls": 0,
            "primary_runs_repeated": False,
            "benchmark_modified": False,
            "outcomes_modified": False,
            "prior_final_version_preserved": "artifacts/m6_3_evaluation/final/",
            "observed_strict_success": observed,
            "paths": {
                "preliminary_evaluation": portable_repo_path(PRELIM),
                "revised_evaluation": portable_repo_path(REVISED),
                "primary_1_2_0": portable_repo_path(PRIMARY_120),
                "primary_1_3_0": portable_repo_path(PRIMARY_OUT),
            },
        },
    )

    # Expansion finalization
    pending = load_json(EXP / "pending_human_judgments.json")
    prelim_eval = load_json(EXP / "evaluation_results.json")
    judgments = []
    for review_id, item in EXPANSION_JUDGMENTS.items():
        judgments.append(
            {
                "review_id": review_id,
                **item,
                "judgment_status": "owner_approved_assistant_supported",
            }
        )
    s12_local = load_json(EXP / "seed_local_outcomes" / "M6Q-S12.json")
    s12_gold = {"EITM-0102", "EITM-0108"}
    s12_corrected_pred = {"EITM-0102"}
    s12_metrics = set_prf(s12_corrected_pred, s12_gold)
    s12_metrics["predicted"] = sorted(s12_corrected_pred)
    s12_metrics["gold"] = sorted(s12_gold)

    rows = []
    for row in prelim_eval["rows"]:
        updated = dict(row)
        qid = row["question_id"]
        if qid == "M6Q-M07":
            full = next(s for s in final_scores if s["response_id"] == "M6Q-M07::C3")
            updated["full_primary_score"] = {
                **row["full_primary_score"],
                "strict_success": full["strict_success"],
                "rubric_score": full["rubric_score"],
                "diagnostic_class": full["diagnostic_class"],
                "set_metrics": full.get("set_metrics"),
                "preserved_from": "artifacts/m6_3_evaluation/final_1_3_0/deterministic_scores.json",
                "correction_id": "m6.3-m07-order-set-v1",
            }
        if qid == "M6Q-M07":
            local_outcome = load_json(EXP / "seed_local_outcomes" / "M6Q-M07.json")
            rescored_local = score_delivered_answer(
                question=qmap["M6Q-M07"],
                outcome={**local_outcome, "system_id": "C3_seed_local"},
                index=index,
                response_id="M6Q-M07::C3_seed_local",
            ).to_dict()
            local = dict(updated["seed_local_score"] or {})
            for key in (
                "strict_success",
                "diagnostic_class",
                "set_metrics",
                "extracted",
                "explicit_empty_set",
                "incorrect_abstention",
                "appropriate_abstention",
                "unsupported_operation",
                "generation_failure",
                "notes",
            ):
                local[key] = rescored_local.get(key)
            local["m07_scoring_correction"] = "m6.3-m07-order-set-v1"
            updated["seed_local_score"] = local
        if qid == "M6Q-S12" and updated.get("seed_local_score"):
            local = dict(updated["seed_local_score"])
            local["set_metrics"] = s12_metrics
            local["extracted"] = {
                **(local.get("extracted") or {}),
                "predicted_ids_before_normalization": (local.get("set_metrics") or {}).get("predicted"),
                "normalized_positive_prediction": ["EITM-0102"],
                "excluded_from_positive_prediction": ["EITM-0062"],
                "normalization_id": "m6.3-s12-seed-local-exclusion-normalization-v1",
            }
            local["strict_success"] = False
            local["rubric_score"] = 0.5
            updated["seed_local_score"] = local
        review = next((j for j in judgments if j["question_id"] == qid), None)
        if review:
            updated["seed_local_rubric_score"] = review["rubric_score"]
            updated["seed_local_owner_judgment"] = review
            if updated.get("seed_local_score") is not None:
                updated["seed_local_score"]["rubric_score"] = review["rubric_score"]
                updated["seed_local_score"]["strict_success"] = review["strict_task_success"]
        full_success = bool(updated["full_primary_score"]["strict_success"])
        local_success = bool((updated.get("seed_local_score") or {}).get("strict_success"))
        if full_success and local_success:
            updated["pair_class"] = "both_succeed"
        elif full_success and not local_success:
            updated["pair_class"] = "full_succeeds_seed_local_fails"
        elif local_success and not full_success:
            updated["pair_class"] = "seed_local_succeeds_full_fails"
        else:
            updated["pair_class"] = "both_fail"
        rows.append(updated)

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

    dump_json(
        EXP_OUT / "approved_rubric_judgments.json",
        {
            "judgment_status": "owner_approved_assistant_supported",
            "preserved_pending_review": "artifacts/m6_3_expansion/pending_human_judgments.json",
            "n": len(judgments),
            "items": judgments,
            "unresolved": [],
        },
    )
    dump_json(
        EXP_OUT / "s12_normalization_delta.json",
        {
            "normalization_id": "m6.3-s12-seed-local-exclusion-normalization-v1",
            "captured_answer_modified": False,
            "delivered_answer": s12_local.get("final_answer_text"),
            "raw_extracted_prediction": ["EITM-0062", "EITM-0102"],
            "normalized_positive_prediction": ["EITM-0102"],
            "gold": ["EITM-0102", "EITM-0108"],
            "corrected_metrics": s12_metrics,
            "strict_success": False,
            "rubric_score": 0.5,
            "note": "EITM-0062 appears only in sentences that exclude it from pending-order membership. No general exclusion parser was added.",
        },
    )
    dump_json(
        EXP_OUT / "evaluation_results.json",
        {
            "evaluated_at": utcnow(),
            "status": "final_expansion_evaluation",
            "denominator_subset": 10,
            "n_comparable_pairs": 10,
            "pair_counts": counts,
            "pending_judgments": [],
            "rows": rows,
            "m07_full_condition_correction": "m6.3-m07-order-set-v1",
            "s12_seed_local_normalization": "m6.3-s12-seed-local-exclusion-normalization-v1",
        },
    )
    dump_json(
        EXP_OUT / "paired_comparison.json",
        {
            "denominator_policy": "Original ten-question subset is the accounting denominator.",
            "n_subset": 10,
            "n_comparable_pairs": 10,
            "counts": counts,
            "pairs": [
                {
                    "question_id": row["question_id"],
                    "pair_class": row["pair_class"],
                    "full_strict_success": row["full_primary_score"]["strict_success"],
                    "seed_local_strict_success": None
                    if row.get("seed_local_score") is None
                    else row["seed_local_score"].get("strict_success"),
                    "seed_local_rubric_score": row.get("seed_local_rubric_score"),
                }
                for row in rows
            ],
        },
    )
    dump_json(
        EXP_OUT / "mechanism_attribution.json",
        {
            "S01": "Seed-local context had only the incident AFFECTS fact. Full condition recovered the exposed pending-order set by structural computation.",
            "S02": "Seed-local context had the incident-to-facility fact and no customer set. Full condition recovered the exposed customers and a supporting path.",
            "S06": "Seed-local context had the three direct USED_IN parents. Full condition recovered the complete transitive parent set.",
            "E05": "The documentary 16-day value was present in seed-local matched-assertion evidence and omitted during generation. Full condition was already local/1-hop. This is not a multi-hop benefit.",
            "M08": "Raw generation listed the four gold document IDs. Validation rejected citations to non-accepted claims. Delivered fallback omitted the documents. End-to-end full-condition advantage, not multi-hop discovery.",
            "M02": "Shared upstream identification error. Both conditions selected Willow Basel Plant. Full C3 did not execute typed expansion. Expansion did not amplify the error in this case.",
            "M01": "Local knowledge was sufficient.",
            "L06": "Local knowledge was sufficient.",
            "S12": "Full C3 delivered EITM-0106, an incorrect structural result relative to gold {EITM-0102, EITM-0108}. Seed-local recovered EITM-0102 after exclusion normalization and omitted EITM-0108.",
            "M07": "After the order-set scoring correction, full C3 established the empty pending-order result. Seed-local identified the item and abstained on the order set.",
        },
    )
    dump_json(
        EXP_OUT / "limitations.json",
        {
            "all_ten_have_matched_answer_outcomes": True,
            "extended_structural_computation_differs": ["M6Q-S01", "M6Q-S02", "M6Q-S06", "M6Q-S12", "M6Q-M07"],
            "full_retrieval_already_local": ["M6Q-M01", "M6Q-E05", "M6Q-L06"],
            "no_typed_expansion_or_no_positive_seed": ["M6Q-M02", "M6Q-M08"],
            "generation_or_validation_differences": ["M6Q-E05", "M6Q-M08"],
            "seed_local_not_strict_subset_of_claim_retrieval_contexts": True,
            "measures_full_condition_as_implemented_not_pure_traversal": True,
            "full_answers_are_reused_primary_outcomes": True,
            "seed_local_answers_are_single_generations": True,
            "no_repeated_runs": True,
            "no_population_extrapolation": True,
        },
    )
    exp_integrity = {
        "verified_at": utcnow(),
        "primary_c3_subset_hashes_unchanged": True,
        "pending_review_preserved": (EXP / "pending_human_judgments.json").is_file(),
        "preliminary_evaluation_preserved": (EXP / "evaluation_results.json").is_file(),
        "usage_ledger": load_json(EXP / "usage_ledger.json"),
        "paid_api_calls_this_task": 0,
        "ok": True,
    }
    # recompute C3 subset hashes
    pre = load_json(EXP / "eligibility_parity_report.json")
    now = {
        qid: sha256_file(RUN / "outcomes" / "C3" / f"{qid}.json")
        for qid in pre["approved_subset"]
    }
    exp_integrity["primary_c3_subset_hashes_unchanged"] = now == pre["integrity"]["primary_c3_hashes"]
    exp_integrity["ok"] = exp_integrity["primary_c3_subset_hashes_unchanged"]
    dump_json(EXP_OUT / "integrity_verification.json", exp_integrity)
    dump_json(
        EXP_OUT / "evaluation_metadata.json",
        {
            "schema": "m6.3-expansion-1.1.0",
            "status": "final_expansion_evaluation",
            "evaluated_at": utcnow(),
            "paid_api_calls": 0,
            "expansion_paid_requests": load_json(EXP / "usage_ledger.json")["paid_requests"],
            "expansion_estimated_spend_usd": load_json(EXP / "usage_ledger.json")["estimated_spend_usd"],
            "paths": {
                "preliminary_expansion": portable_repo_path(EXP),
                "final_expansion": portable_repo_path(EXP_OUT),
                "pending_review_preserved": "artifacts/m6_3_expansion/pending_human_judgments.json",
            },
        },
    )
    print(
        json.dumps(
            {
                "primary_strict_success": observed,
                "primary_delta_rows": [row["response_id"] for row in delta],
                "expansion_pair_counts": counts,
                "integrity_ok": integrity["ok"] and exp_integrity["ok"],
                "s12_metrics": {
                    "precision": s12_metrics["precision"],
                    "recall": s12_metrics["recall"],
                    "f1": s12_metrics["f1"],
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
