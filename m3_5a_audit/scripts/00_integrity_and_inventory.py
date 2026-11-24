#!/usr/bin/env python3
"""M3.5a — Integrity fingerprints, corpus verify, artifact inventory (read-only)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.evaluation.document_corpus.integrity import (  # noqa: E402
    build_integrity_manifest,
    verify_integrity_manifest,
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_info() -> dict:
    def run(args: list[str]) -> str:
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    status = run(["status", "--porcelain=v1"])
    return {
        "commit": run(["rev-parse", "HEAD"]),
        "branch": run(["branch", "--show-current"]),
        "status_porcelain": status,
        "working_tree_clean": status == "",
        "recent_commits": run(["log", "-8", "--oneline"]).splitlines(),
    }


def main() -> None:
    expected_protocol = "a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d"
    expected_corpus = "889e6832eca01516058bc3c916f757e7516f211f7068c9de361cd5e4bff407e0"
    expected_extraction = "83f7a6a9e7b806f273cb26b9bdd82810011771602e787bb9b221f1b886887314"

    files = {
        "protocol": ROOT / "configs/m3.4_evaluation_protocol.json",
        "extraction": ROOT / "configs/m3.2_frozen_extraction_config.json",
        "construction_1_1_0": ROOT / "configs/m3.3_frozen_construction_config_1.1.0.json",
        "construction_alias": ROOT / "configs/m3.3_frozen_construction_config.json",
        "phase_b_auth": ROOT / "configs/m3.4_phase_b_authorization.json",
        "freeze": ROOT / "data/documents/FREEZE.json",
        "integrity_manifest": ROOT / "data/documents/integrity_manifest.json",
        "protocol_copy": ROOT / "m3_benchmark_output/protocol/m3.4_evaluation_protocol.json",
        "protocol_sha_txt": ROOT / "m3_benchmark_output/protocol/protocol_sha256.txt",
    }
    file_hashes = {k: sha256_file(v) if v.exists() else None for k, v in files.items()}

    integrity_errors = verify_integrity_manifest(ROOT / "data/documents")
    recomputed = build_integrity_manifest(root=ROOT / "data/documents")
    freeze = json.loads(files["freeze"].read_text(encoding="utf-8"))
    protocol = json.loads(files["protocol"].read_text(encoding="utf-8"))
    auth = json.loads(files["phase_b_auth"].read_text(encoding="utf-8"))
    stats = json.loads((ROOT / "data/documents/corpus_statistics.json").read_text(encoding="utf-8"))

    partition_counts = {}
    for part in ("fixture", "development", "heldout_test"):
        docs = list((ROOT / "data/documents" / part / "documents").glob("*.json"))
        anns = list((ROOT / "data/documents" / part / "annotations").glob("*.json"))
        partition_counts[part] = {
            "documents": len(docs),
            "annotations": len(anns),
            "doc_ids": sorted(p.stem for p in docs),
            "ann_ids": sorted(p.stem for p in anns),
        }

    # Artifact inventory presence
    required_artifacts = [
        "m3_benchmark_output/metrics/heldout_test/summary.json",
        "m3_benchmark_output/metrics/heldout_test/phase_b_headline.json",
        "m3_benchmark_output/downstream/heldout_test/summary.json",
        "m3_benchmark_output/ablations/heldout_test/summary.json",
        "m3_benchmark_output/domain_counterfactuals/heldout_test/summary.json",
        "m3_benchmark_output/error_attribution/heldout_test/propagation.json",
        "m3_benchmark_output/semantic_review/heldout_test/sample.json",
        "m3_benchmark_output/verification/heldout_parity.json",
        "extraction_output/runs/l2_heldout_m34/extraction_metrics.csv",
        "extraction_output/runs/l2_heldout_m34/raw_extractions.jsonl",
        "extraction_output/runs/l2_heldout_m34/grounded_extractions.jsonl",
        "extraction_output/usage_ledger.json",
    ]
    for method in ("base", "x0", "x1", "x2", "x3", "x4", "reference_a"):
        required_artifacts.append(
            f"m3_benchmark_output/graphs/{method}/heldout_test/reconstructed_dataset/incidents.csv"
        )
        if method != "reference_a":
            required_artifacts.append(
                f"m3_benchmark_output/graphs/{method}/heldout_test/accepted_facts.jsonl"
            )

    inventory = {
        path: (ROOT / path).exists() for path in required_artifacts
    }

    report = {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "git": git_info(),
        "file_hashes": file_hashes,
        "checks": {
            "protocol_sha_matches_claimed": file_hashes["protocol"] == expected_protocol,
            "protocol_copy_matches": file_hashes["protocol"] == file_hashes["protocol_copy"],
            "extraction_config_sha_matches": file_hashes["extraction"] == expected_extraction,
            "construction_alias_eq_1_1_0": file_hashes["construction_1_1_0"]
            == file_hashes["construction_alias"],
            "freeze_aggregate_matches_claimed": freeze.get("integrity_aggregate_sha256")
            == expected_corpus,
            "recomputed_aggregate_matches_claimed": recomputed["aggregate_sha256"]
            == expected_corpus,
            "integrity_manifest_verify_errors": integrity_errors,
            "corpus_version": freeze.get("corpus_version"),
            "protocol_heldout_flag_false_in_frozen_file": protocol.get(
                "heldout_execution_authorized"
            )
            is False,
            "phase_b_auth_heldout_true": auth.get("heldout_execution_authorized") is True,
            "phase_b_auth_protocol_sha": auth.get("frozen_protocol_sha256")
            == expected_protocol,
            "protocol_status": protocol.get("status"),
            "protocol_phase": protocol.get("phase"),
        },
        "partition_counts": {
            k: {"documents": v["documents"], "annotations": v["annotations"]}
            for k, v in partition_counts.items()
        },
        "partition_id_mismatches": {
            k: {
                "docs_without_ann": sorted(set(v["doc_ids"]) - set(v["ann_ids"])),
                "anns_without_doc": sorted(set(v["ann_ids"]) - set(v["doc_ids"])),
            }
            for k, v in partition_counts.items()
        },
        "corpus_statistics_partitions": stats.get("partitions"),
        "artifact_inventory": inventory,
        "missing_artifacts": [p for p, ok in inventory.items() if not ok],
        "expected": {
            "protocol_sha256": expected_protocol,
            "corpus_aggregate": expected_corpus,
            "extraction_sha256": expected_extraction,
        },
    }
    out_path = OUT / "00_integrity_inventory.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"wrote": str(out_path), "checks": report["checks"], "missing": report["missing_artifacts"]}, indent=2))


if __name__ == "__main__":
    main()
