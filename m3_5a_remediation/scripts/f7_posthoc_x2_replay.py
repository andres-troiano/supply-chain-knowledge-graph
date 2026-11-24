#!/usr/bin/env python3
"""Post-hoc F7 defect-remediation diagnostics: replay X2 with construction 1.2.0.

Uses archived L2 extractions only (offline_replay). Results are diagnostic —
NOT a new independent held-out evaluation. Original M3.4 artifacts are not
modified; outputs go under m3_5a_remediation/f7_replay_construction_1.2.0/.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.construction.dual_reference import (
    compare_edges,
    load_reference_a_novel_edges,
    load_reference_b_from_x0_run,
)
from supply_chain_kg.evaluation.e2e.downstream import (
    build_query_universe,
    evaluate_q4_q7,
)
from supply_chain_kg.evaluation.e2e.fact_metrics import (
    accepted_edges,
    base_preservation,
    novel_fact_metrics,
)
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.e2e.matrix import load_expected_final_dataset, run_method
from supply_chain_kg.knowledge_construction.catalogs import load_partition_base_dataset
from supply_chain_kg.knowledge_construction.models import ITEM_LINKING_VERSION_1_1_0
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT

OUT_ROOT = REPO_ROOT / "m3_5a_remediation" / "f7_replay_construction_1.2.0"
ORIG_ROOT = REPO_ROOT / "m3_benchmark_output"
CFG_120 = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.2.0.json"
X4_TARGETS = [
    ("PRODUCES", "M3TFAC-0011", "M3TITM-003", "M3TDOC010"),
    ("PRODUCES", "M3TFAC-0011", "M3TITM-005", "M3TDOC036"),
    ("PRODUCES", "M3TFAC-0011", "M3TITM-006", "M3TDOC062"),
]
PARTITIONS = ("fixture", "development", "heldout_test")


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _item_identity_map(candidates: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Map (document_id, mention_id) → item endpoint resolution for Item mentions."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for c in candidates:
        did = c.get("document_id")
        for ep_key in ("subject", "object"):
            ep = c.get(ep_key) or {}
            if str(ep.get("entity_type", "")).lower() != "item":
                continue
            if ep.get("local_ref_kind") != "mention":
                continue
            mid = ep.get("local_ref_id")
            if did and mid:
                out[(did, mid)] = {
                    "document_id": did,
                    "mention_id": mid,
                    "canonical_id": ep.get("canonical_id"),
                    "resolution_status": ep.get("resolution_status"),
                    "reason": ep.get("reason") or ep.get("resolution_reason"),
                    "assertion_id": c.get("assertion_id"),
                    "predicate": c.get("predicate"),
                }
    return out


def _compare_identities(
    original: dict[tuple[str, str], dict[str, Any]],
    corrected: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    keys = set(original) | set(corrected)
    changed = []
    newly_resolved = []
    newly_unresolved = []
    incorrectly_changed = []
    for k in sorted(keys):
        o = original.get(k)
        c = corrected.get(k)
        o_id = (o or {}).get("canonical_id")
        c_id = (c or {}).get("canonical_id")
        o_st = (o or {}).get("resolution_status")
        c_st = (c or {}).get("resolution_status")
        if o_id == c_id and o_st == c_st:
            continue
        row = {
            "document_id": k[0],
            "mention_id": k[1],
            "original": o,
            "corrected": c,
        }
        changed.append(row)
        o_ok = o_st in {"accepted", "oracle", "ACCEPTED", "ORACLE"} and o_id
        c_ok = c_st in {"accepted", "oracle", "ACCEPTED", "ORACLE"} and c_id
        # Normalize status enums that may be serialized differently
        o_accepted = bool(o_id) and str(o_st).lower() in {"accepted", "oracle"}
        c_accepted = bool(c_id) and str(c_st).lower() in {"accepted", "oracle"}
        if not o_accepted and c_accepted:
            newly_resolved.append(row)
        elif o_accepted and not c_accepted:
            newly_unresolved.append(row)
        elif o_accepted and c_accepted and o_id != c_id:
            incorrectly_changed.append(row)
    return {
        "changed_count": len(changed),
        "changed_identity_assignments": changed,
        "newly_resolved_mentions": newly_resolved,
        "newly_unresolved_or_lost": newly_unresolved,
        "identity_reassignments": incorrectly_changed,
    }


def _item_linking_slice(linking: dict[str, Any] | None) -> dict[str, Any]:
    if not linking:
        return {}
    item = (linking.get("by_type") or {}).get("Item") or {}
    denom = (linking.get("gold_mention_coverage_denom") or {}).get("Item")
    return {
        "tp": item.get("tp"),
        "fp": item.get("fp"),
        "fn": item.get("fn"),
        "precision": item.get("precision"),
        "recall": item.get("recall"),
        "f1": item.get("f1"),
        "coverage_denom_item_gold_mentions": denom,
        "coverage": None
        if denom in (None, 0) or item.get("tp") is None
        else (item["tp"] + item.get("fp", 0)) / denom,
    }


def replay_partition(partition: str) -> dict[str, Any]:
    out = OUT_ROOT / "graphs" / "x2" / partition
    result = run_method(
        "X2",
        partition,
        root=DOCUMENTS_ROOT,
        out_root=OUT_ROOT,
        allow_paid_api=False,
        llm_mode="offline_replay",
        run_name=f"x2_{partition}_construction_1.2.0_posthoc",
        item_linking_version=ITEM_LINKING_VERSION_1_1_0,
        configuration_id=f"m3.3-construction-config-1.2.0-x2-{partition}-posthoc",
    )

    orig_dir = ORIG_ROOT / "graphs" / "x2" / partition
    orig_facts = {
        (r["predicate"], r["subject_canonical_id"], r["object_canonical_id"])
        for r in _load_jsonl(orig_dir / "accepted_facts.jsonl")
    }
    corr_facts = accepted_edges(result["accepted_facts"])
    orig_cands = _load_jsonl(orig_dir / "canonical_candidates.jsonl")
    corr_cands = [c.model_dump(mode="json") for c in result["run"].candidates]
    identity_delta = _compare_identities(
        _item_identity_map(orig_cands),
        _item_identity_map(corr_cands),
    )

    ref_a = load_reference_a_novel_edges(partition, root=DOCUMENTS_ROOT)
    x0_dir = ORIG_ROOT / "graphs" / "x0" / partition
    ref_b = load_reference_b_from_x0_run(x0_dir)

    novel_a_orig = novel_fact_metrics(orig_facts, ref_a)
    novel_a_corr = novel_fact_metrics(corr_facts, ref_a)
    novel_b_orig = novel_fact_metrics(orig_facts, ref_b)
    novel_b_corr = novel_fact_metrics(corr_facts, ref_b)

    added = sorted(corr_facts - orig_facts)
    removed = sorted(orig_facts - corr_facts)

    base = load_partition_base_dataset(partition, root=DOCUMENTS_ROOT)
    ref_a_ds = load_expected_final_dataset(partition, root=DOCUMENTS_ROOT)
    univ_a = build_query_universe(base, ref_a_ds, "reference_a")
    orig_ds = result["dataset"]  # corrected dataset
    # Load original reconstructed dataset for downstream comparison
    orig_recon = load_dataset(orig_dir / "reconstructed_dataset")
    unmatched_corr = sorted({i.id for i in orig_ds.incidents} - set(univ_a.all_incident_ids))
    unmatched_orig = sorted({i.id for i in orig_recon.incidents} - set(univ_a.all_incident_ids))
    down_orig = evaluate_q4_q7(
        orig_recon, ref_a_ds, univ_a, unmatched_predicted_incidents=unmatched_orig
    )
    down_corr = evaluate_q4_q7(
        orig_ds, ref_a_ds, univ_a, unmatched_predicted_incidents=unmatched_corr
    )

    preservation = base_preservation(base, orig_ds)

    x4_recovery = []
    for pred, subj, obj, doc in X4_TARGETS:
        edge = (pred, subj, obj)
        x4_recovery.append(
            {
                "document": doc,
                "edge": list(edge),
                "in_original_x2": edge in orig_facts,
                "in_corrected_x2": edge in corr_facts,
                "recovered_by_corrected_runtime": edge not in orig_facts and edge in corr_facts,
            }
        )

    orig_metrics = _load_json(orig_dir / "construction_metrics.json")
    report = {
        "label": "posthoc_defect_remediation_diagnostic",
        "not_a_new_independent_heldout_evaluation": True,
        "partition": partition,
        "construction_config": "m3.3-construction-config-1.2.0",
        "item_linking_version": ITEM_LINKING_VERSION_1_1_0,
        "construction_config_sha256": hashlib.sha256(CFG_120.read_bytes()).hexdigest(),
        "original_artifact_root": str(orig_dir.relative_to(REPO_ROOT)),
        "corrected_artifact_root": str(Path(result["run_dir"]).relative_to(REPO_ROOT)),
        "item_linking": {
            "original": _item_linking_slice(orig_metrics.get("linking")),
            "corrected": _item_linking_slice(result.get("linking_metrics")),
        },
        "identity_deltas": identity_delta,
        "novel_facts": {
            "reference_a": {
                "original": novel_a_orig["overall"],
                "corrected": novel_a_corr["overall"],
            },
            "reference_b": {
                "original": novel_b_orig["overall"],
                "corrected": novel_b_corr["overall"],
            },
            "added_canonical_facts": [list(e) for e in added],
            "removed_canonical_facts": [list(e) for e in removed],
        },
        "fully_qualified_fact_correctness": {
            "original": (orig_metrics.get("promotion") or {}).get("novel_qualified"),
            "corrected": (result.get("promotion_metrics") or {}).get("novel_qualified"),
        },
        "downstream_q4_q7_reference_a": {
            "original": {
                "q4": down_orig["q4_micro"],
                "q5": down_orig["q5_customers_micro"],
                "q6": down_orig["q6_micro"],
                "q7": down_orig["q7"],
                "availability": down_orig["incident_availability"],
            },
            "corrected": {
                "q4": down_corr["q4_micro"],
                "q5": down_corr["q5_customers_micro"],
                "q6": down_corr["q6_micro"],
                "q7": down_corr["q7"],
                "availability": down_corr["incident_availability"],
            },
        },
        "base_graph_preservation": preservation,
        "x4_recovered_fact_check": x4_recovery,
        "compare_edges_vs_ref_a": {
            "original": compare_edges(orig_facts, ref_a),
            "corrected": compare_edges(corr_facts, ref_a),
        },
    }
    # Strip bulky edge lists from nested compare for top-level readability copy
    for side in ("original", "corrected"):
        for ref in ("reference_a", "reference_b"):
            block = report["novel_facts"][ref][side]
            # keep tp_edges etc — useful for delta tracing; OK size
            pass
    _write(OUT_ROOT / "reports" / f"{partition}_comparison.json", report)
    return report


def main() -> int:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    _write(
        OUT_ROOT / "README.json",
        {
            "kind": "posthoc_defect_remediation_diagnostic",
            "finding": "F7",
            "not_a_new_independent_heldout_evaluation": True,
            "construction_config": "configs/m3.3_frozen_construction_config_1.2.0.json",
            "item_linking_version": ITEM_LINKING_VERSION_1_1_0,
            "original_primary_evaluation": "m3_benchmark_output (frozen M3.4)",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "note": (
                "Corrected X2 construction replay using archived L2 extractions only. "
                "Do not treat these metrics as superseding the original held-out evaluation."
            ),
        },
    )
    summaries = {}
    for partition in PARTITIONS:
        print(f"Replaying X2 / {partition} with construction 1.2.0 ...", flush=True)
        summaries[partition] = replay_partition(partition)
    _write(OUT_ROOT / "reports" / "all_partitions_summary.json", summaries)

    # Compact headline
    headline = {
        "label": "posthoc_defect_remediation_diagnostic",
        "partitions": {},
    }
    for p, rep in summaries.items():
        headline["partitions"][p] = {
            "item_linking": rep["item_linking"],
            "identity_changed": rep["identity_deltas"]["changed_count"],
            "newly_resolved": len(rep["identity_deltas"]["newly_resolved_mentions"]),
            "newly_unresolved": len(rep["identity_deltas"]["newly_unresolved_or_lost"]),
            "novel_ref_a_original_tp_fp_fn_f1": [
                rep["novel_facts"]["reference_a"]["original"]["tp"],
                rep["novel_facts"]["reference_a"]["original"]["fp"],
                rep["novel_facts"]["reference_a"]["original"]["fn"],
                rep["novel_facts"]["reference_a"]["original"]["f1"],
            ],
            "novel_ref_a_corrected_tp_fp_fn_f1": [
                rep["novel_facts"]["reference_a"]["corrected"]["tp"],
                rep["novel_facts"]["reference_a"]["corrected"]["fp"],
                rep["novel_facts"]["reference_a"]["corrected"]["fn"],
                rep["novel_facts"]["reference_a"]["corrected"]["f1"],
            ],
            "added_facts": rep["novel_facts"]["added_canonical_facts"],
            "removed_facts": rep["novel_facts"]["removed_canonical_facts"],
            "x4_target_recovery": rep["x4_recovered_fact_check"],
        }
    _write(OUT_ROOT / "reports" / "headline.json", headline)
    print(json.dumps(headline, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
