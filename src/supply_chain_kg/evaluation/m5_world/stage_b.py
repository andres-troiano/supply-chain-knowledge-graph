"""M5.0 Stage B: paid L2 pilot, offline replay, and construction verification.

Authorized pilot only (~14 documents). Does not extract the remaining corpus.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.document_corpus.build_helpers import dump_json
from supply_chain_kg.evaluation.m5_world.config import M5_AS_OF_DATE, M5_PARTITION, M5_WORLD_VERSION
from supply_chain_kg.evaluation.m5_world.extract_runner import (
    DEFAULT_LEDGER_REL,
    M5_EXTRACTOR_CONFIG_ID,
    M5_PROMPT_ID,
    construction_config_defaults,
    ensure_m5_ledger,
    load_runtime_documents,
)
from supply_chain_kg.evaluation.m5_world.world_spec import resolve_world_spec
from supply_chain_kg.evaluation.m5_world.preflight import PILOT_DOCUMENT_IDS
from supply_chain_kg.knowledge_construction.linking import M33_E3_CONFIGURATION
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.promotion import M4_1_PROMOTION_CONTROLS
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMExtractor, LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.models import Document
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.knowledge_extraction.prompts.catalog import PROMPT_L2_FEW_SHOT

PILOT_MAX_USD = 1.0
PILOT_MAX_REQUESTS = 42
PILOT_MAX_OUTPUT_TOKENS = 4096
DEFAULT_OUT = REPO_ROOT / "extraction_output" / "m5_pilot"
# Historical default archive path (M5). Prefer resolve_world_spec(...).archive_dir(world_root).
ARCHIVE_DIR = REPO_ROOT / "data" / "m5_world" / "archives" / "l2_extraction"


def _ledger_for_world(world_root: Path) -> tuple[Path, str]:
    spec = resolve_world_spec(world_root)
    return spec.ledger_path(), spec.ledger_rel


def _result_payload(result) -> dict[str, Any]:
    grounded = None
    if result.grounded is not None:
        g = result.grounded
        grounded = {
            "status": g.status,
            "mentions": [m.model_dump(mode="json") for m in g.mentions],
            "events": [e.model_dump(mode="json") for e in g.events],
            "assertions": [a.model_dump(mode="json") for a in g.assertions],
            "rejected": [
                r if isinstance(r, dict) else getattr(r, "__dict__", {"repr": str(r)})
                for r in (g.rejected or [])
            ],
        }
    return {
        "document_id": result.document_id,
        "extractor_id": result.extractor_id,
        "configuration_id": result.configuration_id,
        "availability": result.availability,
        "operational_error": result.operational_error,
        "operational_error_code": result.operational_error_code,
        "raw": result.raw.model_dump(mode="json") if result.raw else None,
        "grounded": grounded,
        "metadata": result.metadata,
    }


def _build_extractor(*, mode: str, allow_paid: bool, ledger: UsageLedger) -> LLMExtractor:
    if DEFAULT_MODEL_SNAPSHOT != "gpt-5.4-mini-2026-03-17":
        raise RuntimeError(
            f"Configured model snapshot changed unexpectedly: {DEFAULT_MODEL_SNAPSHOT}. "
            "Do not silently substitute models."
        )
    if M5_PROMPT_ID != PROMPT_L2_FEW_SHOT:
        raise RuntimeError(f"Prompt id mismatch: {M5_PROMPT_ID} vs {PROMPT_L2_FEW_SHOT}")
    return LLMExtractor(
        prompt_configuration_id=PROMPT_L2_FEW_SHOT,
        inference=LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            max_output_tokens=PILOT_MAX_OUTPUT_TOKENS,
        ),
        allow_paid_api=allow_paid,
        mode=mode,  # type: ignore[arg-type]
        ledger=ledger,
        cache=ExtractionCache(),
        limits=BudgetLimits(
            max_cumulative_usd=PILOT_MAX_USD,
            max_paid_requests=PILOT_MAX_REQUESTS,
            max_output_tokens=PILOT_MAX_OUTPUT_TOKENS,
            max_retries=2,
        ),
    )


def run_paid_pilot(
    *,
    world_root: Path,
    out_dir: Path,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Execute the bounded paid L2 pilot and persist artifacts."""
    ids = list(document_ids or PILOT_DOCUMENT_IDS)
    docs_dir = world_root / M5_PARTITION / "documents"
    all_docs = {d.document_id: d for d in load_runtime_documents(docs_dir)}
    missing = [i for i in ids if i not in all_docs]
    if missing:
        raise RuntimeError(f"pilot documents missing from runtime corpus: {missing}")
    documents = [all_docs[i] for i in ids]

    ledger_path, ledger_rel = _ledger_for_world(world_root)
    ledger = ensure_m5_ledger(ledger_path)
    if ledger.estimated_spend_usd > 0 or ledger.paid_requests > 0:
        # Allow resume only for cache hits; budget still enforced from ledger totals.
        pass

    out_dir.mkdir(parents=True, exist_ok=True)
    per_doc_dir = out_dir / "documents"
    per_doc_dir.mkdir(parents=True, exist_ok=True)

    extractor = _build_extractor(mode="paid", allow_paid=True, ledger=ledger)
    if extractor.configuration_id != M5_EXTRACTOR_CONFIG_ID:
        raise RuntimeError(
            f"configuration_id mismatch: {extractor.configuration_id} != {M5_EXTRACTOR_CONFIG_ID}"
        )

    started = datetime.now(timezone.utc)
    results = []
    stop_reason = None
    for doc in documents:
        result = extractor.extract(doc)
        results.append(result)
        dump_json(per_doc_dir / f"{doc.document_id}.json", _result_payload(result))
        if result.availability == "operational_failure":
            code = result.operational_error_code or ""
            if code in {"budget_exhausted", "model_not_found", "missing_credentials"}:
                stop_reason = code
                break
            # Systematic auth/model failures: stop if first few fail the same way
            failures = [
                r for r in results if r.availability == "operational_failure"
            ]
            if len(failures) >= 3 and all(
                (f.operational_error_code or "").startswith(("model", "auth", "missing"))
                or f.operational_error_code in {"model_not_found", "authentication_error"}
                for f in failures
            ):
                stop_reason = "systematic_operational_failure"
                break

    ledger = UsageLedger.load(ledger_path)
    summary = {
        "ok": stop_reason is None
        and all(r.availability in {"available", "empty_success", "partial"} for r in results)
        and len(results) == len(documents),
        "stage": "B_pilot",
        "world_version": M5_WORLD_VERSION,
        "configuration_id": M5_EXTRACTOR_CONFIG_ID,
        "model_snapshot": DEFAULT_MODEL_SNAPSHOT,
        "prompt_id": M5_PROMPT_ID,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "requested_document_ids": ids,
        "processed_document_ids": [r.document_id for r in results],
        "n_success": sum(
            1 for r in results if r.availability in {"available", "empty_success", "partial"}
        ),
        "n_failure": sum(1 for r in results if r.availability == "operational_failure"),
        "n_parse_failure": sum(1 for r in results if r.availability == "parse_failure"),
        "availability_counts": dict(Counter(r.availability for r in results)),
        "assertion_counts": {
            r.document_id: (len(r.grounded.assertions) if r.grounded else 0) for r in results
        },
        "mention_counts": {
            r.document_id: (len(r.grounded.mentions) if r.grounded else 0) for r in results
        },
        "event_counts": {
            r.document_id: (len(r.grounded.events) if r.grounded else 0) for r in results
        },
        "document_content_hashes": {d.document_id: d.content_hash for d in documents},
        "stop_reason": stop_reason,
        "ledger": {
            "path": ledger_rel,
            "estimated_spend_usd": ledger.estimated_spend_usd,
            "paid_requests": ledger.paid_requests,
            "uncertain_spend_events": ledger.uncertain_spend_events,
            "n_entries": len(ledger.entries),
        },
        "limits": {
            "max_cumulative_usd": PILOT_MAX_USD,
            "max_paid_requests": PILOT_MAX_REQUESTS,
            "max_output_tokens": PILOT_MAX_OUTPUT_TOKENS,
        },
        "out_dir": str(out_dir.relative_to(REPO_ROOT)),
    }
    dump_json(out_dir / "pilot_run_summary.json", summary)
    dump_json(
        out_dir / "grounded_extractions.jsonl".replace(".jsonl", "_index.json"),
        [_result_payload(r) for r in results],
    )
    # Also write jsonl for tooling parity
    with (out_dir / "grounded_extractions.jsonl").open("w", encoding="utf-8") as fh:
        for r in results:
            if r.grounded is not None:
                fh.write(json.dumps(_result_payload(r), sort_keys=True) + "\n")
    return summary


def verify_offline_replay(
    *,
    world_root: Path,
    out_dir: Path,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Replay successful pilot docs in offline_replay mode; require zero new paid requests."""
    ids = list(document_ids or PILOT_DOCUMENT_IDS)
    docs = {
        d.document_id: d
        for d in load_runtime_documents(world_root / M5_PARTITION / "documents")
    }
    ledger_path, _ledger_rel = _ledger_for_world(world_root)
    before = UsageLedger.load(ledger_path)
    before_requests = before.paid_requests
    before_spend = before.estimated_spend_usd

    extractor = _build_extractor(
        mode="offline_replay",
        allow_paid=False,
        ledger=UsageLedger.load(ledger_path),
    )
    outcomes = []
    for doc_id in ids:
        if doc_id not in docs:
            outcomes.append({"document_id": doc_id, "ok": False, "reason": "missing_document"})
            continue
        # Only verify docs that succeeded in paid run
        paid_path = out_dir / "documents" / f"{doc_id}.json"
        if not paid_path.exists():
            outcomes.append({"document_id": doc_id, "ok": False, "reason": "no_paid_artifact"})
            continue
        paid = json.loads(paid_path.read_text(encoding="utf-8"))
        if paid.get("availability") not in {"available", "empty_success", "partial"}:
            outcomes.append(
                {
                    "document_id": doc_id,
                    "ok": True,
                    "skipped": True,
                    "reason": "paid_run_failed_skip_replay",
                }
            )
            continue
        result = extractor.extract(docs[doc_id])
        outcomes.append(
            {
                "document_id": doc_id,
                "ok": result.availability in {"available", "empty_success", "partial"}
                and result.grounded is not None,
                "availability": result.availability,
                "operational_error_code": result.operational_error_code,
                "cache_status": (result.metadata or {}).get("cache_status"),
            }
        )

    after = UsageLedger.load(ledger_path)
    report = {
        "ok": all(o.get("ok") for o in outcomes)
        and after.paid_requests == before_requests
        and after.estimated_spend_usd == before_spend,
        "paid_requests_before": before_requests,
        "paid_requests_after": after.paid_requests,
        "spend_before": before_spend,
        "spend_after": after.estimated_spend_usd,
        "outcomes": outcomes,
    }
    dump_json(out_dir / "offline_replay_verification.json", report)
    return report


def run_pilot_construction(
    *,
    world_root: Path,
    out_dir: Path,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Non-oracle construction on pilot extractions (offline replay extract_fn)."""
    ids = list(document_ids or PILOT_DOCUMENT_IDS)
    docs = [
        d
        for d in load_runtime_documents(world_root / M5_PARTITION / "documents")
        if d.document_id in ids
    ]
    ledger_path, _ = _ledger_for_world(world_root)
    ledger = UsageLedger.load(ledger_path)
    extractor = _build_extractor(mode="offline_replay", allow_paid=False, ledger=ledger)

    def extract_fn(document: Document):
        return extractor.extract(document)

    config = ConstructionConfig(
        linking_mode="runtime",
        matching_configuration=M33_E3_CONFIGURATION,
        promotion_controls=M4_1_PROMOTION_CONTROLS,
        as_of_date=date.fromisoformat(M5_AS_OF_DATE),
    )
    run, reconstructed, val_errors = construct_partition(
        partition=M5_PARTITION,
        documents=docs,
        extract_fn=extract_fn,
        config=config,
        root=world_root,
    )

    # Summarize promotion decisions without gold/oracle
    dispositions = Counter()
    predicates = Counter()
    materialization = Counter()
    samples: list[dict[str, Any]] = []
    for cand in run.candidates:
        disp = (
            cand.promotion.primary_disposition.value
            if cand.promotion is not None
            else "no_promotion"
        )
        dispositions[disp] += 1
        predicates[str(cand.predicate.value if hasattr(cand.predicate, "value") else cand.predicate)] += 1
        materialization[cand.materialization_status] += 1
        if len(samples) < 40:
            samples.append(
                {
                    "document_id": cand.document_id,
                    "predicate": cand.predicate.value,
                    "disposition": disp,
                    "materialization_status": cand.materialization_status,
                    "subject": cand.subject.canonical_id if cand.subject else None,
                    "object": cand.object.canonical_id if cand.object else None,
                    "reason_codes": list(cand.promotion.reason_codes) if cand.promotion else [],
                }
            )

    report = {
        "ok": True,
        "construction_config": construction_config_defaults(),
        "linking_configuration_id": M33_E3_CONFIGURATION.configuration_id,
        "promotion_controls": getattr(
            M4_1_PROMOTION_CONTROLS, "policy_version", "m4.1-promotion-1.0.0"
        ),
        "n_documents": len(docs),
        "n_accepted_facts": len(run.accepted_facts),
        "n_candidates": len(run.candidates),
        "disposition_counts": dict(dispositions),
        "predicate_counts": dict(predicates),
        "materialization_counts": dict(materialization),
        "validation_errors": val_errors[:20],
        "validation_error_count": len(val_errors),
        "reconstructed_counts": {
            "produces": len(getattr(reconstructed, "produces", []) or []),
            "incidents": len(getattr(reconstructed, "incidents", []) or []),
            "incident_facilities": len(getattr(reconstructed, "incident_facilities", []) or []),
        },
        "sample_candidates": samples,
        "accepted_fact_samples": [
            {
                "fact_id": f.fact_id,
                "predicate": f.predicate.value,
                "subject": f.subject_canonical_id,
                "object": f.object_canonical_id,
                "is_novel": f.is_novel,
            }
            for f in run.accepted_facts[:30]
        ],
    }
    dump_json(out_dir / "pilot_construction_report.json", report)

    # Compare a few focus docs to intended reference dispositions (evaluation only)
    comparisons = []
    for doc_id in ("GDOC014", "GDOC037", "GDOC046", "GDOC069", "GDOC094", "GDOC098"):
        gold_path = world_root / "reference" / "annotations" / f"{doc_id}.json"
        paid_path = out_dir / "documents" / f"{doc_id}.json"
        if not gold_path.exists() or not paid_path.exists():
            continue
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        paid = json.loads(paid_path.read_text(encoding="utf-8"))
        comparisons.append(
            {
                "document_id": doc_id,
                "gold_scenarios": gold["extraction"].get("scenarios"),
                "gold_eligibility": gold.get("eligibility"),
                "gold_assertion_predicates": [
                    a["predicate"] for a in gold["extraction"]["assertions"]
                ],
                "extracted_availability": paid.get("availability"),
                "extracted_assertion_predicates": [
                    a["predicate"] for a in (paid.get("grounded") or {}).get("assertions", [])
                ],
                "extracted_n_mentions": len((paid.get("grounded") or {}).get("mentions", [])),
                "extracted_n_events": len((paid.get("grounded") or {}).get("events", [])),
                "note": "Comparison is diagnostic only; not an F1 benchmark.",
            }
        )
    dump_json(out_dir / "pilot_reference_comparisons.json", comparisons)
    report["reference_comparisons"] = comparisons
    return report


def ensure_archive_layout(world_root: Path | None = None) -> Path:
    world_root = (world_root or (REPO_ROOT / "data" / "m5_world")).resolve()
    spec = resolve_world_spec(world_root)
    archive_dir = spec.archive_dir(world_root)
    archive_dir.mkdir(parents=True, exist_ok=True)
    readme = archive_dir / "README.md"
    if not readme.exists():
        readme.write_text(
            f"""# L2 extraction archive (future freeze)

World root: `{world_root}`

After owner-approved full-corpus extraction, place here (or link) sufficient
artifacts for an offline clone to reconstruct the combined graph **without**
paid API calls:

- Document IDs and content hashes (runtime manifest)
- Extraction configuration identity (`X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17`)
- Frozen prompt / demonstration references (fixture-based; do not retune)
- Grounded extraction outputs for all documents
- Validation outcomes
- Cache entries required for `offline_replay`
- Request / retry counts, token usage, and recorded costs (summary only)
- Failure information

Do **not** store credentials, operational live ledgers, or unrelated cache contents
in the versioned archive.

Stage B pilot does not populate the full archive.
""",
            encoding="utf-8",
        )
    manifest_path = archive_dir / "ARCHIVE_MANIFEST.json"
    # Never clobber an already-populated frozen archive manifest (M5/M6).
    if manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            existing = {}
        if existing.get("populated") is True or existing.get("n_documents"):
            return archive_dir
    pointer = {
        "archive_role": f"future_frozen_{spec.dataset_root_name}_l2_extraction",
        "world_root": portable_repo_path(world_root),
        "ledger": spec.ledger_rel,
        "populated": False,
    }
    dump_json(manifest_path, pointer)
    return archive_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M5.0 Stage B pilot runner")
    parser.add_argument("--world-root", type=Path, default=REPO_ROOT / "data" / "m5_world")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--skip-paid", action="store_true")
    parser.add_argument("--replay-only", action="store_true")
    parser.add_argument("--construction-only", action="store_true")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
    except Exception:  # noqa: BLE001
        pass

    world = args.world_root.resolve()
    ensure_archive_layout(world)
    out = args.out
    if world.name == "m6_world" and out == DEFAULT_OUT:
        out = REPO_ROOT / "extraction_output" / "m6_pilot"

    if args.construction_only:
        report = run_pilot_construction(world_root=world, out_dir=out)
        print(json.dumps({"construction": {"ok": report.get("ok"), "n_accepted": report.get("n_accepted_facts")}}, indent=2))
        return 0 if report.get("ok") else 1

    if args.replay_only:
        replay = verify_offline_replay(world_root=world, out_dir=out)
        print(json.dumps({"offline_replay": replay}, indent=2))
        return 0 if replay.get("ok") else 1

    summary: dict[str, Any]
    if args.skip_paid:
        summary = json.loads((out / "pilot_run_summary.json").read_text(encoding="utf-8"))
    else:
        summary = run_paid_pilot(world_root=world, out_dir=out)
        print(json.dumps({"pilot": {
            "ok": summary.get("ok"),
            "n_success": summary.get("n_success"),
            "n_failure": summary.get("n_failure"),
            "stop_reason": summary.get("stop_reason"),
            "spend": summary.get("ledger"),
        }}, indent=2))
        if summary.get("stop_reason") in {
            "model_not_found",
            "missing_credentials",
            "systematic_operational_failure",
        }:
            return 2

    replay = verify_offline_replay(world_root=world, out_dir=out)
    print(json.dumps({"offline_replay": {"ok": replay.get("ok")}}, indent=2))
    construction = run_pilot_construction(world_root=world, out_dir=out)
    print(json.dumps({
        "construction": {
            "ok": construction.get("ok"),
            "n_accepted_facts": construction.get("n_accepted_facts"),
            "disposition_counts": construction.get("disposition_counts"),
        }
    }, indent=2))

    stage_report = {
        "pilot": summary,
        "offline_replay": replay,
        "construction": {
            k: construction[k]
            for k in (
                "ok",
                "n_accepted_facts",
                "n_candidates",
                "disposition_counts",
                "predicate_counts",
                "validation_error_count",
                "reconstructed_counts",
                "reference_comparisons",
            )
            if k in construction
        },
    }
    dump_json(out / "stage_b_pilot_report.json", stage_report)
    dump_json(world / "reports" / "stage_b_pilot_report.json", stage_report)

    # Refresh world integrity after report/archive writes (exclude FREEZE from fingerprint).
    import hashlib

    fps: dict[str, str] = {}
    for path in sorted(world.rglob("*")):
        if not path.is_file() or path.name in {"FREEZE.json", "integrity_manifest.json"}:
            continue
        fps[str(path.relative_to(world))] = hashlib.sha256(path.read_bytes()).hexdigest()
    aggregate = hashlib.sha256(json.dumps(fps, sort_keys=True).encode("utf-8")).hexdigest()
    dump_json(
        world / "integrity_manifest.json",
        {
            "world_version": M5_WORLD_VERSION,
            "aggregate_sha256": aggregate,
            "n_files": len(fps),
            "files": fps,
            "preflight": "stage_b_pilot",
        },
    )
    freeze = json.loads((world / "FREEZE.json").read_text(encoding="utf-8"))
    freeze.update(
        {
            "aggregate_sha256": aggregate,
            "stage": "B_pilot",
            "paid_extraction_executed": True,
            "paid_scope": "pilot_only",
            "pilot_out_dir": str(out.relative_to(REPO_ROOT)),
            "frozen_at": datetime.now(timezone.utc).isoformat(),
            "notes": (
                "Stage B pilot complete. Full-corpus extraction not authorized. "
                "Pilot artifacts under extraction_output/m5_pilot/ (gitignored). "
                "Future full L2 archive: archives/l2_extraction/."
            ),
        }
    )
    dump_json(world / "FREEZE.json", freeze)
    return 0 if summary.get("ok") and replay.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
