"""M3.2 extraction benchmark CLI (fixture/development only by default)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.document_corpus.integrity import verify_integrity_manifest
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.extraction.metrics import (
    AggregateExtractionMetrics,
    aggregate_metrics,
    evaluate_extraction_result,
)
from supply_chain_kg.evaluation.extraction.oracle import OracleExtractor
from supply_chain_kg.knowledge_extraction.budget import (
    BudgetLimits,
    UsageLedger,
    estimate_request_cost,
    estimate_tokens_from_text,
)
from supply_chain_kg.knowledge_extraction.corpus import (
    DOCUMENTS_ROOT,
    load_partition_documents,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.extractors.llm import (
    LLMExtractor,
    LLMInferenceConfig,
)
from supply_chain_kg.knowledge_extraction.extractors.rules import (
    RuleBasedExtractor,
    RuleBasedExtractorV2,
)
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_MODEL_SNAPSHOT,
    PRICING_SOURCE,
    PRICING_VERSION,
    get_pricing,
)
from supply_chain_kg.knowledge_extraction.prompts.catalog import (
    PROMPT_L1_ZERO_SHOT,
    PROMPT_L2_FEW_SHOT,
    get_prompt_configuration,
    list_prompt_configurations,
)
from supply_chain_kg.knowledge_extraction.prompts.demos import demos_content_hash, load_l2_demos
from supply_chain_kg.knowledge_extraction.provider_schema import provider_schema_hash

OUTPUT_ROOT = REPO_ROOT / "extraction_output"
ALLOWED_PARTITIONS = ("fixture", "development")
HELDOUT_PARTITION = "heldout_test"


def _refuse_heldout(
    partition: str,
    *,
    allow_heldout_eval: bool,
    require_paid: bool = False,
    allow_paid_api: bool = False,
) -> None:
    """Centralized held-out gate (CLI flag + Phase B authorization + protocol pin)."""
    from supply_chain_kg.evaluation.e2e.protocol import (
        FROZEN_PROTOCOL_SHA256,
        assert_heldout_access,
    )

    try:
        assert_heldout_access(
            partition,
            allow_heldout_eval=allow_heldout_eval,
            require_paid=require_paid,
            allow_paid_api=allow_paid_api,
            expected_protocol_sha256=FROZEN_PROTOCOL_SHA256,
        )
    except PermissionError as exc:
        raise SystemExit(str(exc)) from exc


def _run_dir(name: str) -> Path:
    path = OUTPUT_ROOT / "runs" / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, default=str) + "\n")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def cmd_verify_integrity(args: argparse.Namespace) -> int:
    errors = verify_integrity_manifest(Path(args.root) if args.root else DOCUMENTS_ROOT)
    _json_print({"ok": not errors, "errors": errors})
    return 0 if not errors else 1


def cmd_estimate(args: argparse.Namespace) -> int:
    _refuse_heldout(
        args.partition,
        allow_heldout_eval=args.allow_heldout_eval,
        require_paid=False,
        allow_paid_api=False,
    )
    docs = load_partition_documents(args.partition)
    if args.document_id:
        docs = [d for d in docs if d.document_id == args.document_id]
    prompt_id = args.prompt or PROMPT_L1_ZERO_SHOT
    extractor = LLMExtractor(
        prompt_configuration_id=prompt_id,
        inference=LLMInferenceConfig(model=args.model or DEFAULT_MODEL_SNAPSHOT),
        allow_paid_api=False,
        mode="dry_run",
        limits=BudgetLimits(
            max_cumulative_usd=args.max_spend,
            max_output_tokens=args.max_output_tokens,
            max_paid_requests=args.max_requests,
        ),
    )
    per_doc = []
    total = 0.0
    for doc in docs:
        est = extractor.preflight_estimate(doc)
        per_doc.append({"document_id": doc.document_id, **est})
        total += float(est["estimated_max_cost_usd"])
    payload = {
        "partition": args.partition,
        "prompt": prompt_id,
        "model": args.model or DEFAULT_MODEL_SNAPSHOT,
        "reasoning_effort": "none",
        "documents": len(docs),
        "estimated_max_total_usd": total,
        "pricing_version": PRICING_VERSION,
        "pricing_source": PRICING_SOURCE,
        "remaining_budget_usd": extractor.ledger.remaining_usd(extractor.limits),
        "authorization_required": True,
        "proposed_command": (
            f"uv run --locked supply-chain-kg-extract run --extractor llm "
            f"--prompt {prompt_id} --partition {args.partition} "
            f"--allow-paid-api --mode paid"
        ),
        "per_document": per_doc,
        "note": (
            "This is a dry-run estimate only. Do not execute paid requests without "
            "explicit owner authorization."
        ),
    }
    _json_print(payload)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    paid = (getattr(args, "mode", None) == "paid") or bool(
        getattr(args, "allow_paid_api", False)
    )
    _refuse_heldout(
        args.partition,
        allow_heldout_eval=args.allow_heldout_eval,
        require_paid=paid and args.partition == HELDOUT_PARTITION,
        allow_paid_api=bool(getattr(args, "allow_paid_api", False)),
    )
    root = Path(args.root) if args.root else DOCUMENTS_ROOT
    docs = load_partition_documents(args.partition, root=root)
    if args.document_id:
        docs = [d for d in docs if d.document_id == args.document_id]
        if not docs:
            raise SystemExit(f"document not found: {args.document_id}")

    run_name = args.run_name or f"{args.extractor}_{args.partition}_{int(time.time())}"
    out = _run_dir(run_name)
    started = time.perf_counter()

    integrity_before = verify_integrity_manifest(root)
    if integrity_before:
        raise SystemExit(f"corpus integrity failed before run: {integrity_before}")

    results = []
    raw_rows = []
    grounded_rows = []
    rejected_rows = []
    alignment_rows = []
    doc_metric_rows = []
    evidence_review = []

    for doc in docs:
        extractor = _build_extractor(args, document_id=doc.document_id, root=root)
        result = extractor.extract(doc)
        results.append(result)
        gold = load_annotation_bundle(
            partition_root(args.partition, root) / "annotations" / f"{doc.document_id}.json"
        ).extraction
        grounded_metrics = evaluate_extraction_result(result, gold, layer="grounded")
        raw_metrics = evaluate_extraction_result(result, gold, layer="raw")
        doc_metric_rows.append(
            {
                "document_id": doc.document_id,
                "availability": result.availability,
                "mention_f1_strict": grounded_metrics.mention_strict.f1,
                "mention_f1_relaxed": grounded_metrics.mention_relaxed.f1,
                "event_f1": grounded_metrics.event.f1,
                "relation_f1": grounded_metrics.relation.f1,
                "qualified_assertion_f1": grounded_metrics.qualified_assertion.f1,
                "quote_validity": grounded_metrics.quote_validity.get("rate"),
                "raw_relation_f1": raw_metrics.relation.f1,
                "raw_qualified_f1": raw_metrics.qualified_assertion.f1,
            }
        )
        if result.raw is not None:
            raw_rows.append(result.raw.model_dump(mode="json"))
        if result.grounded is not None:
            g = result.grounded
            grounded_rows.append(
                {
                    "document_id": doc.document_id,
                    "status": g.status,
                    "mentions": [m.model_dump(mode="json") for m in g.mentions],
                    "events": [e.model_dump(mode="json") for e in g.events],
                    "assertions": [a.model_dump(mode="json") for a in g.assertions],
                }
            )
            for r in g.rejected:
                rejected_rows.append(
                    {"document_id": doc.document_id, **r.__dict__}
                )
            for a in g.ambiguities:
                rejected_rows.append(
                    {
                        "document_id": doc.document_id,
                        "component_kind": "ambiguity",
                        "component_id": a.component_id,
                        "reason_code": "ambiguous_quote_location",
                        "message": a.message,
                        "candidate_starts": a.candidate_starts,
                    }
                )
            alignment_rows.append(
                {
                    "document_id": doc.document_id,
                    **grounded_metrics.alignment_details,
                }
            )
        evidence_review.append(
            {
                "document_id": doc.document_id,
                "review_method": "deterministic_only",
                "semantic_support_status": "unverified",
                "unmatched_predictions": grounded_metrics.relation.fp,
                "missed_gold": grounded_metrics.relation.fn,
                "note": (
                    "Exact quote validity is not semantic entailment. "
                    "Human semantic review has not been performed in this run."
                ),
            }
        )

    grounded_docs = [
        evaluate_extraction_result(
            r,
            load_annotation_bundle(
                partition_root(args.partition, root)
                / "annotations"
                / f"{r.document_id}.json"
            ).extraction,
            layer="grounded",
        )
        for r in results
    ]
    raw_docs = [
        evaluate_extraction_result(
            r,
            load_annotation_bundle(
                partition_root(args.partition, root)
                / "annotations"
                / f"{r.document_id}.json"
            ).extraction,
            layer="raw",
        )
        for r in results
    ]
    grounded_agg = aggregate_metrics(grounded_docs, layer="grounded")
    raw_agg = aggregate_metrics(raw_docs, layer="raw")

    slice_rows = _slice_metrics(args.partition, grounded_docs, root=root)

    metadata = {
        "run_name": run_name,
        "extractor": args.extractor,
        "prompt": args.prompt,
        "partition": args.partition,
        "documents": [d.document_id for d in docs],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "duration_sec": time.perf_counter() - started,
        "allow_paid_api": bool(args.allow_paid_api),
        "mode": args.mode,
        "model": args.model or DEFAULT_MODEL_SNAPSHOT,
        "corpus_root": str(root),
        "grounded_summary": grounded_agg.summary_row(),
        "raw_summary": raw_agg.summary_row(),
        "heldout_used": False,
    }
    _write_json(out / "run_metadata.json", metadata)
    _write_jsonl(out / "raw_extractions.jsonl", raw_rows)
    _write_jsonl(out / "grounded_extractions.jsonl", grounded_rows)
    _write_jsonl(out / "rejected_components.jsonl", rejected_rows)
    _write_jsonl(out / "alignment_decisions.jsonl", alignment_rows)
    _write_jsonl(out / "evidence_review.jsonl", evidence_review)
    _write_csv(out / "document_metrics.csv", doc_metric_rows)
    _write_csv(
        out / "extraction_metrics.csv",
        [
            grounded_agg.summary_row(),
            raw_agg.summary_row(),
        ],
    )
    _write_csv(out / "slice_metrics.csv", slice_rows)
    ledger = UsageLedger.load()
    _write_json(
        out / "usage_metrics.json",
        {
            "estimated_spend_usd": ledger.estimated_spend_usd,
            "paid_requests": ledger.paid_requests,
            "uncertain_spend_events": ledger.uncertain_spend_events,
            "pricing_version": PRICING_VERSION,
        },
    )
    _write_json(
        out / "error_analysis.json",
        {
            "status": "auto_summary",
            "operational_failures": [
                {
                    "document_id": r.document_id,
                    "code": r.operational_error_code,
                    "error": r.operational_error,
                }
                for r in results
                if r.availability == "operational_failure"
            ],
            "low_qualified_f1": [
                row
                for row in doc_metric_rows
                if (row.get("qualified_assertion_f1") or 0) < 0.5
            ],
        },
    )

    integrity_after = verify_integrity_manifest(root)
    _json_print(
        {
            "ok": True,
            "run_dir": str(out),
            "grounded": grounded_agg.summary_row(),
            "raw": raw_agg.summary_row(),
            "integrity_ok": not integrity_after,
        }
    )
    return 0


def _slice_metrics(
    partition: str,
    docs_metrics: list,
    *,
    root: Path,
) -> list[dict[str, Any]]:
    from supply_chain_kg.knowledge_extraction.corpus import load_partition_manifest

    manifest = load_partition_manifest(partition, root=root)
    by_id = {e.document_id: e for e in manifest.documents}
    # Minimal slices by document type and scenario tags
    buckets: dict[str, list] = {}
    for m in docs_metrics:
        entry = by_id.get(m.document_id)
        dtype = entry.document_type.value if entry else "unknown"
        buckets.setdefault(f"document_type={dtype}", []).append(m)
        for sc in (entry.scenarios if entry else []):
            buckets.setdefault(f"scenario={sc}", []).append(m)
    rows = []
    for name, items in sorted(buckets.items()):
        agg = aggregate_metrics(items, layer="grounded")
        rows.append(
            {
                "slice": name,
                "n_docs": len(items),
                "relation_f1": agg.relation.f1,
                "qualified_assertion_f1": agg.qualified_assertion.f1,
                "mention_f1_relaxed": agg.mention_relaxed.f1,
                "event_f1": agg.event.f1,
            }
        )
    return rows


def _build_extractor(args: argparse.Namespace, *, document_id: str, root: Path):
    if args.extractor == "oracle":
        return OracleExtractor(
            annotation_path=partition_root(args.partition, root)
            / "annotations"
            / f"{document_id}.json"
        )
    if args.extractor == "rules":
        return RuleBasedExtractor()
    if args.extractor == "rules-v2":
        return RuleBasedExtractorV2()
    if args.extractor == "llm":
        mode = args.mode or ("paid" if args.allow_paid_api else "cached_only")
        return LLMExtractor(
            prompt_configuration_id=args.prompt or PROMPT_L1_ZERO_SHOT,
            inference=LLMInferenceConfig(
                model=args.model or DEFAULT_MODEL_SNAPSHOT,
                max_output_tokens=args.max_output_tokens,
            ),
            allow_paid_api=bool(args.allow_paid_api),
            mode=mode,
            max_retries=getattr(args, "max_retries", None),
            limits=BudgetLimits(
                max_cumulative_usd=args.max_spend,
                max_output_tokens=args.max_output_tokens,
                max_paid_requests=args.max_requests,
                max_retries=(
                    args.max_retries
                    if getattr(args, "max_retries", None) is not None
                    else 2
                ),
            ),
        )
    raise SystemExit(f"unknown extractor: {args.extractor}")


def cmd_inspect(args: argparse.Namespace) -> int:
    paid = (getattr(args, "mode", None) == "paid") or bool(
        getattr(args, "allow_paid_api", False)
    )
    _refuse_heldout(
        args.partition,
        allow_heldout_eval=args.allow_heldout_eval,
        require_paid=paid and args.partition == HELDOUT_PARTITION,
        allow_paid_api=bool(getattr(args, "allow_paid_api", False)),
    )
    root = Path(args.root) if args.root else DOCUMENTS_ROOT
    docs = [
        d
        for d in load_partition_documents(args.partition, root=root)
        if d.document_id == args.document_id
    ]
    if not docs:
        raise SystemExit(f"document not found: {args.document_id}")
    doc = docs[0]
    extractor = _build_extractor(args, document_id=doc.document_id, root=root)
    result = extractor.extract(doc)
    payload = {
        "document_id": doc.document_id,
        "extractor": args.extractor,
        "availability": result.availability,
        "operational_error": result.operational_error,
        "raw": result.raw.model_dump(mode="json") if result.raw else None,
        "grounded": None
        if result.grounded is None
        else {
            "status": result.grounded.status,
            "mentions": [m.model_dump(mode="json") for m in result.grounded.mentions],
            "events": [e.model_dump(mode="json") for e in result.grounded.events],
            "assertions": [a.model_dump(mode="json") for a in result.grounded.assertions],
            "rejected": [r.__dict__ for r in result.grounded.rejected],
        },
        "metadata": result.metadata,
    }
    if args.with_gold:
        gold = load_annotation_bundle(
            partition_root(args.partition, root) / "annotations" / f"{doc.document_id}.json"
        ).extraction
        payload["gold"] = gold.model_dump(mode="json")
        payload["metrics"] = evaluate_extraction_result(result, gold).alignment_details
    _json_print(payload)
    return 0


def cmd_freeze_config(args: argparse.Namespace) -> int:
    demos = load_l2_demos()
    selected = args.selected or "provisional:rules+L1"
    payload = {
        "configuration_version": "m3.2-extraction-config-1.0.0",
        "status": "provisional" if args.provisional else "frozen",
        "selected_configuration": selected,
        "selection_objective": [
            "qualified assertion correctness",
            "relation recall/precision",
            "dangerous FP (modality/stance)",
            "evidence validity",
            "operational reliability",
            "cost/latency",
        ],
        "selection_rationale": args.rationale
        or (
            "Provisional pending authorized live L1/L2 development runs. "
            "Offline oracle and rules baselines are available."
        ),
        "corpus_version": "m3.1-corpus-1.1.0",
        "corpus_integrity_aggregate": (
            "889e6832eca01516058bc3c916f757e7516f211f7068c9de361cd5e4bff407e0"
        ),
        "rule_extractor_version": "m3.2-rules-1.0.0",
        "model_snapshot": args.model or DEFAULT_MODEL_SNAPSHOT,
        "prompt_versions": {
            "L1": PROMPT_L1_ZERO_SHOT,
            "L2": PROMPT_L2_FEW_SHOT,
        },
        "few_shot_demos": {
            "version": "m3.2-demos-fixture-1.0.0",
            "partition": "fixture",
            "document_ids": list(get_prompt_configuration(PROMPT_L2_FEW_SHOT).demo_document_ids),
            "content_hash": demos_content_hash(demos),
        },
        "provider_schema_hash": provider_schema_hash(),
        "inference_configuration": {
            "reasoning_effort": "none",
            "max_output_tokens": args.max_output_tokens,
        },
        "normalization_version": "m3.2-normalization-1.0.0",
        "alignment_policies": {
            "mention": "m3.2-mention-align-1.0.0",
            "event": "m3.2-event-align-1.0.0",
            "assertion": "m3.2-assertion-match-1.0.0",
            "mention_iou_threshold": 0.5,
        },
        "pricing": {
            "version": PRICING_VERSION,
            "source": PRICING_SOURCE,
        },
        "heldout_results_used": False,
        "development_experiment_ids": args.experiments or [],
    }
    out = OUTPUT_ROOT / "frozen_extraction_config.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_json(out, payload)
    _json_print({"wrote": str(out), "status": payload["status"]})
    return 0


def cmd_list_prompts(_: argparse.Namespace) -> int:
    rows = []
    for cid in list_prompt_configurations():
        cfg = get_prompt_configuration(cid)
        rows.append(
            {
                "configuration_id": cid,
                "kind": cfg.kind,
                "hypothesis": cfg.hypothesis,
                "demo_document_ids": list(cfg.demo_document_ids),
            }
        )
    _json_print(rows)
    return 0


def _json_print(payload: Any) -> None:
    print(json.dumps(payload, indent=2, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="supply-chain-kg-extract",
        description="M3.2 knowledge extraction benchmark (no graph writes)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify-integrity", help="Verify frozen corpus integrity hashes")
    p_verify.add_argument("--root", default=None)
    p_verify.set_defaults(func=cmd_verify_integrity)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--partition",
            choices=["fixture", "development", "heldout_test"],
            default="fixture",
        )
        p.add_argument("--document-id", default=None)
        p.add_argument("--root", default=None)
        p.add_argument(
            "--allow-heldout-eval",
            action="store_true",
            help="Authorize held-out evaluation (reserved for M3.4)",
        )
        p.add_argument(
            "--extractor",
            choices=["oracle", "rules", "rules-v2", "llm"],
            default="rules",
        )
        p.add_argument("--prompt", default=PROMPT_L1_ZERO_SHOT)
        p.add_argument("--model", default=DEFAULT_MODEL_SNAPSHOT)
        p.add_argument("--mode", choices=["dry_run", "cached_only", "offline_replay", "paid"], default="cached_only")
        p.add_argument("--allow-paid-api", action="store_true")
        p.add_argument("--max-spend", type=float, default=5.0)
        p.add_argument("--max-requests", type=int, default=200)
        p.add_argument("--max-output-tokens", type=int, default=4096)
        p.add_argument(
            "--max-retries",
            type=int,
            default=None,
            help="Per-document operational retry allowance (SDK auto-retries disabled)",
        )
        p.add_argument("--run-name", default=None)

    p_est = sub.add_parser("estimate", help="Dry-run paid cost estimate (no API calls)")
    add_common(p_est)
    p_est.set_defaults(func=cmd_estimate)

    p_run = sub.add_parser("run", help="Run extraction benchmark on fixture/development")
    add_common(p_run)
    p_run.set_defaults(func=cmd_run)

    p_ins = sub.add_parser("inspect", help="Inspect a single document extraction")
    add_common(p_ins)
    p_ins.add_argument("--with-gold", action="store_true")
    p_ins.set_defaults(func=cmd_inspect)

    p_freeze = sub.add_parser("freeze-config", help="Write frozen/provisional extraction config")
    p_freeze.add_argument("--selected", default=None)
    p_freeze.add_argument("--rationale", default=None)
    p_freeze.add_argument("--provisional", action="store_true", default=True)
    p_freeze.add_argument("--model", default=DEFAULT_MODEL_SNAPSHOT)
    p_freeze.add_argument("--max-output-tokens", type=int, default=4096)
    p_freeze.add_argument("--experiments", nargs="*", default=[])
    p_freeze.set_defaults(func=cmd_freeze_config)

    p_prompts = sub.add_parser("list-prompts", help="List prompt configurations")
    p_prompts.set_defaults(func=cmd_list_prompts)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
