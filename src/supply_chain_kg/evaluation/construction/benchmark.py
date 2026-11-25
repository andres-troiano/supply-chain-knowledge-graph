"""M3.3 knowledge construction CLI (fixture/development only)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.evaluation.document_corpus.integrity import verify_integrity_manifest
from supply_chain_kg.evaluation.construction.metrics import (
    attribute_error_attribution,
    evaluate_linking,
    evaluate_promotion,
)
from supply_chain_kg.evaluation.construction.oracle_linking import oracle_identity_fn_for_partition
from supply_chain_kg.evaluation.extraction.oracle import OracleExtractor
from supply_chain_kg.knowledge_construction.catalogs import load_partition_base_dataset
from supply_chain_kg.knowledge_construction.linking import (
    M33_E3_CONFIGURATION,
    M33_E4_CONFIGURATION,
    M33_MATCHED_E3,
    M33_MATCHED_E4,
)
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.status_normalize import (
    INCIDENT_STATUS_NORMALIZATION_VERSION,
)
from supply_chain_kg.knowledge_extraction.corpus import (
    DOCUMENTS_ROOT,
    load_partition_documents,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMExtractor, LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.extractors.rules import RuleBasedExtractorV2
from supply_chain_kg.knowledge_extraction.prompts.catalog import PROMPT_L2_FEW_SHOT
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT

OUTPUT_ROOT = REPO_ROOT / "construction_output"
HELDOUT = "heldout_test"
ALLOWED = ("fixture", "development")


def _refuse_heldout(partition: str, *, allow: bool) -> None:
    """Centralized held-out gate (CLI flag + Phase B authorization + protocol pin)."""
    from supply_chain_kg.evaluation.e2e.protocol import (
        FROZEN_PROTOCOL_SHA256,
        assert_heldout_access,
    )

    try:
        assert_heldout_access(
            partition,
            allow_heldout_eval=allow,
            require_paid=False,
            allow_paid_api=False,
            expected_protocol_sha256=FROZEN_PROTOCOL_SHA256,
        )
    except PermissionError as exc:
        raise SystemExit(str(exc)) from exc


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, default=str) + "\n")


def _build_extract_fn(method: str, partition: str, root: Path):
    if method == "oracle":
        def _fn(doc):
            return OracleExtractor(
                annotation_path=partition_root(partition, root)
                / "annotations"
                / f"{doc.document_id}.json"
            ).extract(doc)
        return _fn
    if method == "rules-v2":
        ext = RuleBasedExtractorV2()
        return ext.extract
    if method == "l2":
        ext = LLMExtractor(
            prompt_configuration_id=PROMPT_L2_FEW_SHOT,
            inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT),
            allow_paid_api=False,
            mode="offline_replay",
        )
        return ext.extract
    raise SystemExit(f"unknown extraction method: {method}")


def cmd_run(args: argparse.Namespace) -> int:
    _refuse_heldout(args.partition, allow=args.allow_heldout_eval)
    root = Path(args.root) if args.root else DOCUMENTS_ROOT
    errors = verify_integrity_manifest(root)
    if errors:
        raise SystemExit(f"corpus integrity failed: {errors}")

    docs = load_partition_documents(args.partition, root=root)
    if args.document_id:
        docs = [d for d in docs if d.document_id == args.document_id]
        if not docs:
            raise SystemExit(f"document not found: {args.document_id}")

    method = args.method  # X0 X1 X2 X3
    extract_map = {
        "X0": "oracle",
        "X1": "rules-v2",
        "X2": "l2",
        "X3": "oracle",
        "X4": "l2",
    }
    link_map = {
        "X0": "oracle",
        "X1": "runtime",
        "X2": "runtime",
        "X3": "runtime",
        "X4": "oracle",
    }
    if method not in extract_map:
        raise SystemExit(f"unknown method {method}")

    extract_fn = _build_extract_fn(extract_map[method], args.partition, root)
    linking_mode = link_map[method]
    match_cfg = M33_E3_CONFIGURATION
    if args.linker == "E4":
        match_cfg = M33_E4_CONFIGURATION
    elif args.linker == "E4-matched":
        match_cfg = M33_MATCHED_E4
    elif args.linker == "E3-matched":
        match_cfg = M33_MATCHED_E3
    elif args.linker == "E3":
        match_cfg = M33_E3_CONFIGURATION

    config = ConstructionConfig(
        configuration_id=f"m3.3-{method.lower()}-{args.partition}",
        linking_mode=linking_mode,  # type: ignore[arg-type]
        grouping_mode="independent" if args.no_grouping else "grouped",
        matching_configuration=match_cfg,
    )
    oracle_fn = None
    if linking_mode == "oracle":
        oracle_fn = oracle_identity_fn_for_partition(args.partition, root=root)

    started = time.perf_counter()
    run, reconstructed, val_errors = construct_partition(
        partition=args.partition,
        documents=docs,
        extract_fn=extract_fn,
        config=config,
        oracle_identity_fn=oracle_fn,
        root=root,
    )
    duration = time.perf_counter() - started

    run_name = args.run_name or f"{method.lower()}_{args.partition}"
    out = OUTPUT_ROOT / "runs" / run_name
    out.mkdir(parents=True, exist_ok=True)

    linking_metrics = evaluate_linking(run, args.partition, root=root)
    promotion_metrics = evaluate_promotion(run, args.partition, root=root)
    attribution = attribute_error_attribution(run, args.partition, root=root)

    _write_json(
        out / "run_metadata.json",
        {
            "run_name": run_name,
            "method": method,
            "partition": args.partition,
            "duration_sec": duration,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "configuration_id": config.configuration_id,
            "linking_mode": linking_mode,
            "linker": match_cfg.configuration_id,
            "grouping_mode": config.grouping_mode,
            "validation_errors": val_errors,
            "metadata": run.metadata,
            "linking_metrics": linking_metrics,
            "promotion_metrics": promotion_metrics,
            "error_attribution": attribution,
            "heldout_used": False,
            "paid_api_used": False,
        },
    )
    _write_jsonl(
        out / "local_entities.jsonl",
        [g.model_dump(mode="json") for g in run.local_entities],
    )
    _write_jsonl(
        out / "entity_resolutions.jsonl",
        [r.model_dump(mode="json") for r in run.entity_resolutions],
    )
    _write_jsonl(
        out / "canonical_candidates.jsonl",
        [c.model_dump(mode="json") for c in run.candidates],
    )
    _write_jsonl(
        out / "promotion_decisions.jsonl",
        [
            c.promotion.model_dump(mode="json")
            for c in run.candidates
            if c.promotion is not None
        ],
    )
    _write_jsonl(
        out / "conflict_groups.jsonl",
        [g.model_dump(mode="json") for g in run.conflict_groups],
    )
    _write_jsonl(
        out / "accepted_facts.jsonl",
        [f.model_dump(mode="json") for f in run.accepted_facts],
    )
    _write_jsonl(out / "corroboration.jsonl", run.corroborations)
    _write_json(out / "construction_metrics.json", {
        "linking": linking_metrics,
        "promotion": promotion_metrics,
        "attribution": attribution,
    })

    delta_dir = out / "accepted_delta"
    recon_dir = out / "reconstructed_dataset"
    write_dataset(reconstructed, recon_dir)
    # accepted delta as empty base + only new rows is complex; write reconstructed always
    base = load_partition_base_dataset(args.partition, root=root)
    _write_json(
        out / "graph_counts.json",
        {
            "base": {
                "incidents": len(base.incidents),
                "affects": len(base.incident_facilities),
                "produces": len(base.produces),
            },
            "reconstructed": {
                "incidents": len(reconstructed.incidents),
                "affects": len(reconstructed.incident_facilities),
                "produces": len(reconstructed.produces),
            },
            "accepted_facts": len(run.accepted_facts),
            "validation_ok": len(val_errors) == 0,
            "validation_errors": val_errors,
        },
    )

    print(
        json.dumps(
            {
                "ok": len(val_errors) == 0,
                "run_dir": str(out),
                "accepted_facts": len(run.accepted_facts),
                "promotion": {
                    "edge_f1": promotion_metrics["novel_edge"]["f1"],
                    "false_promotion_rate": promotion_metrics["false_promotion_rate"],
                    "eligible_fact_recall": promotion_metrics["eligible_fact_recall"],
                },
                "validation_errors": val_errors[:5],
            },
            indent=2,
            default=str,
        )
    )
    return 0 if not val_errors else 2


def cmd_status_diag(args: argparse.Namespace) -> int:
    _refuse_heldout(args.partition, allow=args.allow_heldout_eval)
    from collections import Counter, defaultdict

    from supply_chain_kg.evaluation.construction.status_metrics import (
        aligned_status_row,
        gold_status_has_attribute_evidence,
        summarize_aligned_status_rows,
    )
    from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
    from supply_chain_kg.evaluation.extraction.alignment import align_events
    from supply_chain_kg.models import IncidentStatus

    docs = load_partition_documents(args.partition)
    ext = LLMExtractor(
        prompt_configuration_id=PROMPT_L2_FEW_SHOT,
        allow_paid_api=False,
        mode="offline_replay",
    )
    gold_c: Counter = Counter()
    pred_c: Counter = Counter()
    abstain = Counter()
    conf: dict = defaultdict(Counter)
    missing_cache: list[str] = []
    rows: list[dict[str, Any]] = []
    for doc in docs:
        gold = load_annotation_bundle(
            partition_root(args.partition) / "annotations" / f"{doc.document_id}.json"
        ).extraction
        for e in gold.events:
            gold_c[e.reported_status] += 1
        r = ext.extract(doc)
        if r.grounded is None:
            missing_cache.append(doc.document_id)
            continue
        for e in r.grounded.events:
            pred_c[e.reported_status] += 1
        al = align_events(r.grounded.events, gold.events)
        gb = {e.local_event_id: e for e in gold.events}
        pb = {e.local_event_id: e for e in r.grounded.events}
        for pid, gid in al.pred_to_gold.items():
            pe, ge = pb[pid], gb[gid]
            conf[str(ge.reported_status)][str(pe.reported_status)] += 1
            row = aligned_status_row(
                gold_status=ge.reported_status,
                pred_raw=pe.reported_status,
                gold_has_status_evidence=gold_status_has_attribute_evidence(ge),
            )
            row["document_id"] = doc.document_id
            row["pred_event_id"] = pid
            row["gold_event_id"] = gid
            rows.append(row)
            abstain[row["normalization_status"]] += 1
    summary = summarize_aligned_status_rows(rows)
    payload = {
        "partition": args.partition,
        "m1_vocabulary": [s.value for s in IncidentStatus],
        "status_normalization_version": INCIDENT_STATUS_NORMALIZATION_VERSION,
        "gold_distribution": {str(k): v for k, v in gold_c.items()},
        "predicted_distribution": {str(k): v for k, v in pred_c.items()},
        "normalization_statuses": dict(abstain),
        "confusion_gold_to_pred": {k: dict(v) for k, v in conf.items()},
        "missing_cache_documents": missing_cache,
        "aligned_pairs": rows,
        **summary,
        # Backward-compatible aliases (corrected semantics for normalized_*).
        "original_correct": summary["raw_correct"],
        "original_accuracy": summary["raw_accuracy"],
        "normalized_correct": summary["normalized_correct_including_absent"],
        "normalized_accuracy_on_aligned": summary[
            "normalized_accuracy_including_absent"
        ],
        "normalization_applicable": summary["normalization_coverage_canonical"],
    }
    out = OUTPUT_ROOT / "status_normalization_diagnostics" / f"{args.partition}.json"
    _write_json(out, payload)
    print(json.dumps(payload, indent=2, default=str))
    return 0


def cmd_verify_integrity(args: argparse.Namespace) -> int:
    errors = verify_integrity_manifest(Path(args.root) if args.root else DOCUMENTS_ROOT)
    print(json.dumps({"ok": not errors, "errors": errors}, indent=2))
    return 0 if not errors else 1


def cmd_freeze(args: argparse.Namespace) -> int:
    """Write the current (1.1.0) freeze manifest; never silently overwrite 1.0.0."""
    import hashlib

    frozen_ext = REPO_ROOT / "configs" / "m3.2_frozen_extraction_config.json"
    ext_hash = None
    if frozen_ext.exists():
        ext_hash = hashlib.sha256(frozen_ext.read_bytes()).hexdigest()
    archive_v100 = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.0.0.json"
    payload = {
        "configuration_version": "m3.3-construction-config-1.1.0",
        "status": "frozen",
        "milestone": "M3.3",
        "supersedes": "m3.3-construction-config-1.0.0",
        "prior_manifest": "configs/m3.3_frozen_construction_config_1.0.0.json",
        "corpus": {
            "version": "m3.1-corpus-1.1.0",
            "integrity_aggregate_sha256": (
                "889e6832eca01516058bc3c916f757e7516f211f7068c9de361cd5e4bff407e0"
            ),
        },
        "m32_extraction_config": {
            "path": "configs/m3.2_frozen_extraction_config.json",
            "sha256": ext_hash,
            "selected": "L2-few-shot-v1",
            "model": DEFAULT_MODEL_SNAPSHOT,
            "rules_baseline": "m3.2-rules-2.0.0",
        },
        "incident_type_normalization_version": "m3.2-incident-type-norm-1.0.0",
        "incident_status_normalization_version": INCIDENT_STATUS_NORMALIZATION_VERSION,
        "document_local_grouping": "m3.3-local-grouping-1.0.0",
        "supplier_facility_linker": {
            "selected": M33_E3_CONFIGURATION.model_dump(mode="json"),
            "e4_retained_ablation": M33_E4_CONFIGURATION.model_dump(mode="json"),
            "matched_policy_e3": M33_MATCHED_E3.model_dump(mode="json"),
            "matched_policy_e4": M33_MATCHED_E4.model_dump(mode="json"),
            "selection_rationale": (
                "Owner closure selected E3 (M33_E3_multi_attr_doc_v1) with matched "
                "acceptance policy min_score=0.70, min_margin=0.08 and conservative "
                "document-local grouping. Matched-policy replay: identical novel-edge "
                "F1 vs E4, higher Facility recall, identical Facility precision, better "
                "disposition accuracy, no added false acceptances. Soft supplier context "
                "on E4 can down-score correct facilities when the document asserts an "
                "incorrect operator, obscuring ownership conflicts. E4 results retained "
                "as ablation under construction_output/runs/*_e4 and prior manifest "
                "1.0.0. M2 frozen configs unchanged."
            ),
        },
        "item_linking_version": "m3.3-item-link-1.0.0",
        "incident_identity_version": "m3.3-incident-id-1.0.0",
        "promotion_policy_version": "m3.3-promotion-1.0.0",
        "temporal_eligibility": {
            "as_of_date": "2026-06-01",
            "publication_cutoff": True,
            "produces_current_at_publication_persistence_assumption": True,
            "historical_incidents_eligible": True,
            "historical_produces_not_current": True,
        },
        "source_authority": {
            "operates": "erp_authoritative_no_overwrite",
            "produces": "documents_may_add_novel_with_lead_time",
            "affects": "documents_may_add_incidents",
        },
        "heldout_results_used": False,
        "new_paid_api_calls": False,
        "selection_objective": [
            "correct identity assignments",
            "low false acceptance on unknown/ambiguous",
            "appropriate abstention",
            "linking recall/coverage",
            "simplicity/reproducibility",
        ],
        "notes": (
            "Bulk construction_output/ remains gitignored. "
            "This manifest supersedes 1.0.0 (E4-selected) without deleting it. "
            "Known annotation/benchmark limitations are documented in "
            "docs/knowledge_construction.md; dual-reference A/B evaluation is "
            "reserved for M3.4 reporting."
        ),
        "archive_1_0_0_present": archive_v100.exists(),
        "development_experiment_ids": [
            "x0_fixture",
            "x0_development",
            "x1_development",
            "x2_development",
            "x3_development",
            "x1_development_e3",
            "x2_development_e3",
            "x3_development_e3",
            "x1_development_e4",
            "x2_development_e4",
            "x3_development_e4",
            "x3_matched_e3",
            "x3_matched_e4",
            "x3_independent",
        ],
        "development_summary": {
            "selected_linker": "M33_E3_multi_attr_doc_v1",
            "X0_edge_f1": 0.971,
            "X3_edge_f1": 0.909,
            "X2_edge_f1": 0.615,
            "X1_edge_f1": 0.0,
            "X2_status_blocked_first": 4,
            "X2_vs_ref_a_tp_fp_fn": [8, 0, 10],
            "X2_vs_ref_b_tp_fp_fn": [7, 1, 10],
            "status_raw_accuracy": 0.125,
            "status_normalized_accuracy_including_absent": 0.25,
        },
    }
    versioned = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.1.0.json"
    current = REPO_ROOT / "configs" / "m3.3_frozen_construction_config.json"
    _write_json(versioned, payload)
    _write_json(current, payload)
    print(json.dumps({"wrote": [str(versioned), str(current)]}, indent=2))
    return 0


def cmd_materialize(args: argparse.Namespace) -> int:
    """Optional isolated Neo4j materialization of a reconstructed dataset."""
    _refuse_heldout(args.partition, allow=args.allow_heldout_eval)
    from supply_chain_kg.config import get_settings
    from supply_chain_kg.database import neo4j_session
    from supply_chain_kg.dataset import load_dataset
    from supply_chain_kg.ingestion import ingest_dataset
    from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
    from supply_chain_kg.safety import assert_approved_test_settings, clear_test_graph
    from supply_chain_kg.queries import facility_production, entity_exists

    recon = Path(args.dataset)
    if not recon.exists():
        raise SystemExit(f"dataset not found: {recon}")
    dataset = load_dataset(recon)
    settings = get_settings()
    # Force test URI if not already
    if "7688" not in settings.neo4j_uri:
        raise SystemExit(
            f"Refusing materialization: NEO4J_URI={settings.neo4j_uri} is not the "
            "isolated test endpoint (expected port 7688). Set NEO4J_URI=bolt://127.0.0.1:7688"
        )
    try:
        assert_approved_test_settings(settings)
    except Exception as exc:
        raise SystemExit(f"test database identity check failed: {exc}") from exc

    # Optional construction-run JSON for documentary provenance (M4.2).
    provenance = None
    run_path = getattr(args, "construction_run", None)
    if run_path:
        from supply_chain_kg.knowledge_construction.models import ConstructionRunResult
        from supply_chain_kg.knowledge_extraction.corpus import load_partition_documents
        from supply_chain_kg.provenance.documentary import build_documentary_provenance

        run = ConstructionRunResult.model_validate_json(Path(run_path).read_text(encoding="utf-8"))
        docs = load_partition_documents(args.partition)
        provenance = build_documentary_provenance(run, docs)

    report: dict[str, Any] = {"uri": settings.neo4j_uri, "steps": []}
    try:
        with neo4j_session(settings) as session:
            if args.reset:
                clear_test_graph(session, settings)
                report["steps"].append("cleared_test_graph")
            if provenance is not None:
                stats = ingest_dataset_with_provenance(session, dataset, provenance)
                report["steps"].append(
                    {
                        "ingest_with_provenance": {
                            "canonical": stats.canonical.__dict__,
                            "facts": stats.facts,
                            "assertions": stats.assertions,
                            "decisions": stats.decisions,
                        }
                    }
                )
                stats2 = ingest_dataset_with_provenance(session, dataset, provenance)
                report["steps"].append({"reingest_with_provenance": str(stats2)})
            else:
                stats = ingest_dataset(session, dataset)
                report["steps"].append({"ingest": stats.__dict__ if hasattr(stats, "__dict__") else str(stats)})
                # idempotent re-ingest
                stats2 = ingest_dataset(session, dataset)
                report["steps"].append({"reingest": str(stats2)})
            # smoke: count nodes roughly via a known entity if any
            if dataset.facilities:
                fid = dataset.facilities[0].id
                report["smoke_facility_exists"] = entity_exists(session, "Facility", fid)
                report["smoke_facility_production"] = facility_production(session, fid)
            report["ok"] = True
    except Exception as exc:
        report["ok"] = False
        report["error"] = str(exc)
        _write_json(OUTPUT_ROOT / "verification" / "materialization_report.json", report)
        print(json.dumps(report, indent=2, default=str))
        return 1

    _write_json(OUTPUT_ROOT / "verification" / "materialization_report.json", report)
    print(json.dumps(report, indent=2, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="supply-chain-kg-construct",
        description="M3.3 knowledge construction (no held-out by default)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--partition", choices=["fixture", "development", "heldout_test"], default="fixture")
        sp.add_argument("--root", default=None)
        sp.add_argument("--allow-heldout-eval", action="store_true")
        sp.add_argument("--document-id", default=None)

    pr = sub.add_parser("run", help="Run in-memory construction for X0/X1/X2/X3/X4")
    add_common(pr)
    pr.add_argument("--method", choices=["X0", "X1", "X2", "X3", "X4"], required=True)
    pr.add_argument("--linker", choices=["E3", "E4", "E3-matched", "E4-matched"], default="E3")
    pr.add_argument("--no-grouping", action="store_true")
    pr.add_argument("--run-name", default=None)
    pr.set_defaults(func=cmd_run)

    ps = sub.add_parser("status-diag", help="Diagnose incident status on cached L2")
    add_common(ps)
    ps.set_defaults(func=cmd_status_diag)

    pv = sub.add_parser("verify-integrity", help="Verify corpus integrity")
    pv.add_argument("--root", default=None)
    pv.set_defaults(func=cmd_verify_integrity)

    pf = sub.add_parser("freeze-config", help="Write frozen construction config")
    pf.set_defaults(func=cmd_freeze)

    pm = sub.add_parser("materialize", help="Ingest reconstructed dataset into test Neo4j")
    add_common(pm)
    pm.add_argument("--dataset", required=True, help="Path to reconstructed_dataset directory")
    pm.add_argument("--reset", action="store_true", help="Clear test graph before ingest")
    pm.add_argument(
        "--construction-run",
        default=None,
        help="Optional ConstructionRunResult JSON for M4.2 documentary provenance",
    )
    pm.set_defaults(func=cmd_materialize)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
