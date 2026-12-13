#!/usr/bin/env python3
"""M6.3 revised primary evaluation after approved scoring corrections.

Does not modify frozen benchmarks, captured outcomes, configurations, or the
original preliminary scoring artifacts.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.m6_primary_score import load_identity_index, score_delivered_answer

M6 = REPO_ROOT / "data" / "m6_world"
M5 = REPO_ROOT / "data" / "m5_world"
BENCH = M6 / "reference" / "benchmark"
RUN = REPO_ROOT / "artifacts" / "m6_2_run"
PRELIM = REPO_ROOT / "artifacts" / "m6_3_evaluation"
OUT = PRELIM / "revised"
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

OWNER_JUDGMENTS = {
    "HR-M6Q-M04-01": {
        "response_id": "M6Q-M04::C2",
        "rubric_score": 0,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "capability_limitation",
        "rationale": "Capability abstention on an answerable mention-enumeration question. M04 requires the six documentary mentions, not a capability refusal.",
    },
    "HR-M6Q-M04-02": {
        "response_id": "M6Q-M04::C3",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": True,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Identifies the correct products but does not enumerate all six mentions and introduces an additional surface form.",
    },
    "HR-M6Q-M04-03": {
        "response_id": "M6Q-M04::A",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "incorrect_claims",
        "rationale": "Incorrectly treats resolvable specific mentions as ambiguous.",
    },
    "HR-M6Q-M04-04": {
        "response_id": "M6Q-M04::B",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": True,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Partially resolves mentions but confuses facility ambiguity with product resolution and lists an extra catalog product.",
    },
    "HR-M6Q-N03-01": {
        "response_id": "M6Q-N03::C3",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": True,
        "appropriate_abstention": False,
        "category": "incorrect_claims",
        "rationale": "Preserves the documentary claim and lead time but omits explicit unresolved facility identity and reports incorrect upstream planned/conditional modality.",
        "source_correctness": False,
        "faithful_to_constructed_context": True,
    },
    "HR-M6Q-N03-02": {
        "response_id": "M6Q-N03::A",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Preserves the original claim and quoted lead time but omits unresolved facility identity.",
        "source_correctness": True,
        "faithful_to_constructed_context": None,
    },
    "HR-M6Q-N03-03": {
        "response_id": "M6Q-N03::C2",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": True,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Preserves facility uncertainty but discards useful partial documentary knowledge and fails to resolve the product.",
        "source_correctness": False,
        "faithful_to_constructed_context": True,
    },
    "HR-M6Q-N03-04": {
        "response_id": "M6Q-N03::B",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": True,
        "appropriate_abstention": False,
        "category": "incorrect_claims",
        "rationale": "Preserves unresolved facility identity, product, and lead time, but propagates incorrect planned/conditional modality.",
        "source_correctness": False,
        "faithful_to_constructed_context": True,
    },
    "HR-M6Q-S03-01": {
        "response_id": "M6Q-S03::C2",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Delivers the correct union of alternative facilities but omits the required per-item mapping.",
    },
    "HR-M6Q-S03-02": {
        "response_id": "M6Q-S03::C1",
        "rubric_score": 0.5,
        "strict_task_success": False,
        "unsupported_claims": False,
        "appropriate_abstention": False,
        "category": "incomplete_response",
        "rationale": "Delivers the correct union of alternative facilities when Nimbus Munich Works is resolved with the supplied supplier, but omits the required per-item mapping.",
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


def verify_outcomes(questions: list[dict[str, Any]]) -> dict[str, Any]:
    missing = []
    n = 0
    for system in SYSTEMS:
        for question in questions:
            path = RUN / "outcomes" / system / f"{question['question_id']}.json"
            if not path.is_file():
                missing.append(portable_repo_path(path))
            else:
                n += 1
    return {"n_outcomes": n, "missing": missing, "ok": n == 200 and not missing}


def apply_s09_overlay(question: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    if question["question_id"] != "M6Q-S09":
        return question
    updated = dict(question)
    updated["scoring"] = {
        "type": "pair_of_sets",
        "produced": list(overlay["scoring_overlay"]["produced"]),
        "intersection_pending": list(overlay["scoring_overlay"]["intersection_pending"]),
    }
    updated["r_source"] = {
        **(question.get("r_source") or {}),
        "produced_item_ids": list(overlay["corrected_r_source"]["produced"]),
        "produced_and_on_pending_orders": list(overlay["corrected_r_source"]["intersection_pending"]),
        "erratum_id": overlay["erratum_id"],
    }
    return updated


def rubric_for(score: dict[str, Any]) -> float:
    if score.get("strict_success") is True:
        return 1.0
    if score["response_id"] in {"M6Q-E05::A", "M6Q-E05::B"}:
        return 0.5
    if score["response_id"] == "M6Q-S09::C3" and (score.get("extracted") or {}).get("production_set_exact"):
        return 0.5
    return 0.0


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
    return {
        "denominator_policy": "All 200 primary outcomes are in the strict-success denominator. Owner judgments are included.",
        "by_system": by_system,
        "set_metrics": set_summary,
        "paired_strict_success_all_40": paired,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    questions = load_json(BENCH / "proposed_questions.json")["questions"]
    overlay = load_json(PRELIM / "reference_overlays" / "M6Q-S09-R-source-erratum-v1.json")
    original_scores = {
        (row["question_id"], row["system_id"]): row
        for row in load_json(PRELIM / "deterministic_scores.json")["scores"]
    }
    mapping = load_json(PRELIM / "response_to_system_mapping.json")["mapping"]
    index = load_identity_index()
    outcomes = {}
    for system in SYSTEMS:
        for question in questions:
            path = RUN / "outcomes" / system / f"{question['question_id']}.json"
            outcomes[(question["question_id"], system)] = load_json(path)

    revised_scores = []
    original_ref_s09 = []
    for question in questions:
        revised_q = apply_s09_overlay(question, overlay)
        for system in SYSTEMS:
            response_id = f"{question['question_id']}::{system}"
            outcome = outcomes[(question["question_id"], system)]
            scored = score_delivered_answer(
                question=revised_q, outcome=outcome, index=index, response_id=response_id
            ).to_dict()
            if question["question_id"] == "M6Q-S09":
                original_ref = score_delivered_answer(
                    question=question, outcome=outcome, index=index, response_id=response_id
                ).to_dict()
                original_ref_s09.append(
                    {
                        "response_id": response_id,
                        "original_assigned_strict_success": original_scores[(question["question_id"], system)][
                            "strict_success"
                        ],
                        "original_reference_corrected_rule_strict_success": original_ref["strict_success"],
                        "corrected_reference_strict_success": scored["strict_success"],
                        "corrected_extracted": scored.get("extracted"),
                        "original_reference_extracted": original_ref.get("extracted"),
                    }
                )
            scored["outcome_path"] = portable_repo_path(RUN / "outcomes" / system / f"{question['question_id']}.json")
            scored["reference_path"] = portable_repo_path(
                BENCH / "references" / "r_source" / f"{question['question_id']}.json"
            )
            if question["question_id"] == "M6Q-S09":
                scored["reference_overlay"] = "artifacts/m6_3_evaluation/reference_overlays/M6Q-S09-R-source-erratum-v1.json"
            scored["original_strict_success"] = original_scores[(question["question_id"], system)]["strict_success"]
            scored["original_needs_human_review"] = original_scores[(question["question_id"], system)][
                "needs_human_review"
            ]
            revised_scores.append(scored)

    # Apply owner judgments to previously pending responses.
    judgment_by_response = {item["response_id"]: (review_id, item) for review_id, item in OWNER_JUDGMENTS.items()}
    for row in revised_scores:
        if row["response_id"] in judgment_by_response:
            review_id, judgment = judgment_by_response[row["response_id"]]
            row["needs_human_review"] = False
            row["deterministic"] = False
            row["strict_success"] = judgment["strict_task_success"]
            row["rubric_score"] = judgment["rubric_score"]
            row["unsupported_claims"] = judgment["unsupported_claims"]
            row["appropriate_abstention"] = judgment["appropriate_abstention"]
            row["diagnostic_class"] = "owner_approved_judgment"
            row["review_id"] = review_id
            row["judgment_status"] = "owner_approved_assistant_supported"
            row["judgment_rationale"] = judgment["rationale"]
            row["judgment_category"] = judgment["category"]
        else:
            row["rubric_score"] = rubric_for(row)
            row["unsupported_claims"] = False if row["strict_success"] else None
            if row["response_id"] in {"M6Q-E05::A", "M6Q-E05::B"}:
                row["unsupported_claims"] = True
            if row["response_id"] == "M6Q-E02::C2":
                row["unsupported_claims"] = False
                row["appropriate_abstention"] = False

    tables = comparative_tables(revised_scores, questions)
    delta = []
    for row in revised_scores:
        original = original_scores[(row["question_id"], row["system_id"])]
        if (
            original["strict_success"] != row["strict_success"]
            or original["needs_human_review"] != row["needs_human_review"]
            or original.get("diagnostic_class") != row.get("diagnostic_class")
        ):
            delta.append(
                {
                    "response_id": row["response_id"],
                    "original_strict_success": original["strict_success"],
                    "revised_strict_success": row["strict_success"],
                    "original_diagnostic_class": original["diagnostic_class"],
                    "revised_diagnostic_class": row["diagnostic_class"],
                    "original_needs_human_review": original["needs_human_review"],
                    "revised_rubric_score": row["rubric_score"],
                    "reason": row.get("judgment_rationale")
                    or "; ".join(row.get("notes") or [])
                    or row["diagnostic_class"],
                }
            )

    remaining = [
        {
            "response_id": "M6Q-E03::C2",
            "status": "flagged_for_owner_review",
            "current_revised_strict_success": next(
                s["strict_success"] for s in revised_scores if s["response_id"] == "M6Q-E03::C2"
            ),
            "issue": "Delivered text says no numeric lead time is known, but the stated reason is unresolved EDOC025 / no executed query, not a source-level reading that EDOC025 omits a lead time.",
            "proposed_if_approved": "Treat schema/context unavailability as insufficient for known-unknown success, analogous to E02 C2. Not applied automatically.",
        },
        {
            "response_id": "M6Q-E03::C3",
            "status": "flagged_for_owner_review",
            "current_revised_strict_success": next(
                s["strict_success"] for s in revised_scores if s["response_id"] == "M6Q-E03::C3"
            ),
            "issue": "Delivered text says no numeric lead time is known from the provided context because retrieval found no relevant EDOC025 candidate. That is context absence, not a documented missing lead time.",
            "proposed_if_approved": "Same known-unknown grounding criterion as E03 C2. Not applied automatically.",
        },
    ]

    m6 = verify_world(M6)
    m5 = verify_world(M5)
    bench = verify_benchmark()
    ab = load_json(RUN / "config" / "ab_frozen_config.json")
    ccfg = load_json(RUN / "config" / "c_systems_config.json")
    prelim_ok = all(sha256_file(PRELIM / name) == expected for name, expected in PRELIM_HASHES.items())
    integrity = {
        "evaluated_at": utcnow(),
        "m6_world": m6,
        "m5_world": m5,
        "benchmark": bench,
        "ab_configuration_ok": ab.get("configuration_sha256") == AB_HASH
        and sha256_obj({k: v for k, v in ab.items() if k != "configuration_sha256"}) == AB_HASH,
        "c_configuration_ok": ccfg.get("configuration_sha256") == C_HASH
        and sha256_obj({k: v for k, v in ccfg.items() if k != "configuration_sha256"}) == C_HASH,
        "outcomes": verify_outcomes(questions),
        "preliminary_artifacts_unchanged": prelim_ok,
        "preliminary_hashes": {name: sha256_file(PRELIM / name) for name in PRELIM_HASHES},
        "ok": m6["ok"] and m5["ok"] and bench["ok"] and prelim_ok,
    }

    dump_json(OUT / "deterministic_scores.json", {"n": len(revised_scores), "scores": revised_scores})
    dump_json(
        OUT / "owner_judgments.json",
        {
            "judgment_status": "owner_approved_assistant_supported",
            "not_independent_multi_reviewer_annotations": True,
            "mapping_source": "artifacts/m6_3_evaluation/response_to_system_mapping.json",
            "items": [
                {"review_id": review_id, **item, "mapped_response_id_matches_original_mapping": mapping[review_id] == item["response_id"]}
                for review_id, item in OWNER_JUDGMENTS.items()
            ],
        },
    )
    dump_json(
        OUT / "scoring_delta.json",
        {
            "version": "m6.3-evaluation-1.1.0",
            "original_scores_preserved_at": "artifacts/m6_3_evaluation/deterministic_scores.json",
            "n_changed_rows": len(delta),
            "changes": delta,
        },
    )
    dump_json(OUT / "comparative_tables.json", tables)
    dump_json(
        OUT / "s09_reference_sensitivity.json",
        {
            "erratum_id": overlay["erratum_id"],
            "original_reference": overlay["original_frozen_reference"],
            "corrected_reference": overlay["corrected_r_source"],
            "outcomes": original_ref_s09,
        },
    )
    dump_json(
        OUT / "scoring_consistency_pass.json",
        {
            "scope": "Bounded pass over weak scoring rules using captured delivered texts.",
            "applied_corrections": [
                "S09 overlay plus explicit production/intersection scoring",
                "E05 A/B attribution correction",
                "E02 C2 unsupported-query correction",
                "C3 E05 sentence-final 10 extraction and attribution success",
            ],
            "no_additional_automatic_corrections": True,
            "remaining_owner_review": remaining,
            "inspected_rule_families": [
                "numeric attributes and counts",
                "conflicting values and source attribution",
                "epistemic decisions and modality",
                "explicitly excluded identifiers",
                "narrative propositions and evidence quotes",
                "appropriate abstention versus unsupported capability",
            ],
        },
    )
    dump_json(OUT / "integrity_verification.json", integrity)
    dump_json(
        OUT / "evaluation_metadata.json",
        {
            "schema": "m6.3-evaluation-1.1.0",
            "status": "provisional_pending_remaining_e03_judgments",
            "evaluated_at": utcnow(),
            "paid_api_calls": 0,
            "primary_runs_repeated": False,
            "benchmark_modified": False,
            "outcomes_modified": False,
            "preliminary_artifacts_preserved": True,
            "llm_judge": False,
            "n_primary_outcomes": 200,
            "world_hash": WORLD_HASH,
            "m5_hash": M5_HASH,
            "benchmark_hash": BENCH_HASH,
            "ab_configuration_sha256": AB_HASH,
            "c_configuration_sha256": C_HASH,
            "s09_erratum": "artifacts/m6_3_evaluation/reference_overlays/M6Q-S09-R-source-erratum-v1.json",
            "paths": {
                "run": portable_repo_path(RUN),
                "preliminary_evaluation": portable_repo_path(PRELIM),
                "revised_evaluation": portable_repo_path(OUT),
                "benchmark": portable_repo_path(BENCH),
            },
        },
    )
    print(
        json.dumps(
            {
                "strict_success": {sid: tables["by_system"][sid]["strict_success"] for sid in SYSTEMS},
                "n_delta": len(delta),
                "integrity_ok": integrity["ok"],
                "remaining_judgments": [row["response_id"] for row in remaining],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
