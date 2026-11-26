"""M5.0 Stage B closure: full L2 extraction, archive, construction, materialization.

Owner-authorized full-corpus run. Does not begin M5.1 / GraphRAG.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, Settings, get_settings
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.document_corpus.build_helpers import dump_json
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.evaluation.m5_world.config import (
    M5_AS_OF_DATE,
    M5_PARTITION,
    M5_WORLD_VERSION,
)
from supply_chain_kg.evaluation.m5_world.extract_runner import (
    DEFAULT_LEDGER_REL,
    M5_EXTRACTOR_CONFIG_ID,
    M5_PROMPT_ID,
    construction_config_defaults,
    ensure_m5_ledger,
    load_runtime_documents,
)
from supply_chain_kg.evaluation.m5_world.preflight import PILOT_DOCUMENT_IDS
from supply_chain_kg.evaluation.m5_world.provenance_prep import (
    prepare_combined_provenance,
    provenance_bundle_summary,
    write_construction_run_json,
)
from supply_chain_kg.evaluation.m5_world.stage_b import (
    ARCHIVE_DIR,
    _build_extractor,
    _result_payload,
    ensure_archive_layout,
)
from supply_chain_kg.evaluation.m5_world.world_spec import resolve_world_spec
from supply_chain_kg.knowledge_construction.linking import M33_E3_CONFIGURATION
from supply_chain_kg.knowledge_construction.models import ConstructionRunResult
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.promotion import M4_1_PROMOTION_CONTROLS
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import DEFAULT_CACHE_DIR, ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMExtractor, LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.grounding import GroundingResult, RejectedComponent
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    EntityMention,
    ExtractedIncident,
    Predicate,
)
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.knowledge_extraction.prompts.catalog import PROMPT_L2_FEW_SHOT
from supply_chain_kg.knowledge_extraction.raw_models import RawExtraction
from supply_chain_kg.models import Dataset

FULL_MAX_USD = 5.0
FULL_MAX_REQUESTS = 250
FULL_MAX_OUTPUT_TOKENS = 4096
DEFAULT_FULL_OUT = REPO_ROOT / "extraction_output" / "m5_full"
WORLD_ROOT = REPO_ROOT / "data" / "m5_world"


def _paths_for_world(world_root: Path) -> tuple[Path, Path, str, str]:
    """Return (ledger_path, extraction_out_dir, ledger_rel, world_version)."""
    spec = resolve_world_spec(world_root)
    return (
        spec.ledger_path(),
        spec.extraction_out_dir(),
        spec.ledger_rel,
        spec.world_version,
    )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_full_extractor(*, mode: str, allow_paid: bool, ledger: UsageLedger, cache: ExtractionCache | None = None) -> LLMExtractor:
    if DEFAULT_MODEL_SNAPSHOT != "gpt-5.4-mini-2026-03-17":
        raise RuntimeError(f"Unexpected model snapshot: {DEFAULT_MODEL_SNAPSHOT}")
    if M5_PROMPT_ID != PROMPT_L2_FEW_SHOT:
        raise RuntimeError(f"Prompt mismatch: {M5_PROMPT_ID}")
    return LLMExtractor(
        prompt_configuration_id=PROMPT_L2_FEW_SHOT,
        inference=LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            max_output_tokens=FULL_MAX_OUTPUT_TOKENS,
        ),
        allow_paid_api=allow_paid,
        mode=mode,  # type: ignore[arg-type]
        ledger=ledger,
        cache=cache or ExtractionCache(),
        limits=BudgetLimits(
            max_cumulative_usd=FULL_MAX_USD,
            max_paid_requests=FULL_MAX_REQUESTS,
            max_output_tokens=FULL_MAX_OUTPUT_TOKENS,
            max_retries=2,
        ),
    )


def run_full_extraction(
    *,
    world_root: Path = WORLD_ROOT,
    out_dir: Path = DEFAULT_FULL_OUT,
) -> dict[str, Any]:
    """Extract all 110 docs; reuse pilot cache hits; pay only for cache misses."""
    docs = load_runtime_documents(world_root / M5_PARTITION / "documents")
    docs.sort(key=lambda d: d.document_id)
    ledger_path, _default_out, ledger_rel, world_version = _paths_for_world(world_root)
    ledger = ensure_m5_ledger(ledger_path)
    before_requests = ledger.paid_requests
    before_spend = ledger.estimated_spend_usd

    out_dir.mkdir(parents=True, exist_ok=True)
    per_doc = out_dir / "documents"
    per_doc.mkdir(parents=True, exist_ok=True)

    # Seed out_dir with pilot artifacts so partial/success are preserved even if cache oddities
    pilot_name = "m6_pilot" if world_root.name == "m6_world" else "m5_pilot"
    pilot_docs = REPO_ROOT / "extraction_output" / pilot_name / "documents"
    if pilot_docs.exists():
        for p in pilot_docs.glob("*.json"):
            if not (per_doc / p.name).exists():
                shutil.copy2(p, per_doc / p.name)

    extractor = _build_full_extractor(mode="paid", allow_paid=True, ledger=ledger)
    if extractor.configuration_id != M5_EXTRACTOR_CONFIG_ID:
        raise RuntimeError(f"config mismatch: {extractor.configuration_id}")

    started = datetime.now(timezone.utc)
    results: list[ExtractionResult] = []
    cache_hits = 0
    paid_new = 0
    stop_reason = None

    for doc in docs:
        result = extractor.extract(doc)
        results.append(result)
        dump_json(per_doc / f"{doc.document_id}.json", _result_payload(result))
        cs = (result.metadata or {}).get("cache_status")
        if cs == "hit":
            cache_hits += 1
        elif result.availability != "operational_failure":
            # Newly paid or cache miss that succeeded
            if cs == "miss":
                paid_new += 1
        if result.availability == "operational_failure":
            code = result.operational_error_code or ""
            if code in {"budget_exhausted", "model_not_found", "missing_credentials"}:
                stop_reason = code
                break
            fails = [r for r in results if r.availability == "operational_failure"]
            if len(fails) >= 5 and all(
                (f.operational_error_code or "")
                in {"model_not_found", "authentication_error", "missing_credentials"}
                for f in fails[-5:]
            ):
                stop_reason = "systematic_operational_failure"
                break

    ledger = UsageLedger.load(ledger_path)
    summary = {
        "ok": stop_reason is None and len(results) == len(docs),
        "stage": "B_full",
        "world_version": world_version,
        "configuration_id": M5_EXTRACTOR_CONFIG_ID,
        "model_snapshot": DEFAULT_MODEL_SNAPSHOT,
        "prompt_id": M5_PROMPT_ID,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "n_documents": len(docs),
        "n_processed": len(results),
        "n_success": sum(
            1 for r in results if r.availability in {"available", "empty_success", "partial"}
        ),
        "n_available": sum(1 for r in results if r.availability == "available"),
        "n_partial": sum(1 for r in results if r.availability == "partial"),
        "n_empty": sum(1 for r in results if r.availability == "empty_success"),
        "n_failure": sum(1 for r in results if r.availability == "operational_failure"),
        "n_parse_failure": sum(1 for r in results if r.availability == "parse_failure"),
        "availability_counts": dict(Counter(r.availability for r in results)),
        "cache_hits": cache_hits,
        "estimated_new_paid_docs": paid_new,
        "pilot_document_ids": list(PILOT_DOCUMENT_IDS),
        "document_content_hashes": {d.document_id: d.content_hash for d in docs},
        "assertion_counts": {
            r.document_id: (len(r.grounded.assertions) if r.grounded else 0) for r in results
        },
        "mention_counts": {
            r.document_id: (len(r.grounded.mentions) if r.grounded else 0) for r in results
        },
        "event_counts": {
            r.document_id: (len(r.grounded.events) if r.grounded else 0) for r in results
        },
        "stop_reason": stop_reason,
        "ledger_before": {
            "paid_requests": before_requests,
            "estimated_spend_usd": before_spend,
        },
        "ledger_after": {
            "path": ledger_rel,
            "paid_requests": ledger.paid_requests,
            "estimated_spend_usd": ledger.estimated_spend_usd,
            "uncertain_spend_events": ledger.uncertain_spend_events,
            "n_entries": len(ledger.entries),
            "incremental_paid_requests": ledger.paid_requests - before_requests,
            "incremental_spend_usd": round(ledger.estimated_spend_usd - before_spend, 6),
        },
        "limits": {
            "max_cumulative_usd": FULL_MAX_USD,
            "max_paid_requests": FULL_MAX_REQUESTS,
            "max_output_tokens": FULL_MAX_OUTPUT_TOKENS,
        },
        "out_dir": str(out_dir.relative_to(REPO_ROOT)),
    }
    dump_json(out_dir / "full_run_summary.json", summary)
    with (out_dir / "grounded_extractions.jsonl").open("w", encoding="utf-8") as fh:
        for r in results:
            fh.write(json.dumps(_result_payload(r), sort_keys=True) + "\n")
    return summary


def finalize_extraction_archive(
    *,
    world_root: Path = WORLD_ROOT,
    full_out: Path = DEFAULT_FULL_OUT,
    archive_dir: Path = ARCHIVE_DIR,
) -> dict[str, Any]:
    """Copy extraction results + referenced cache entries into versionable archive."""
    ensure_archive_layout(world_root)
    world_version = resolve_world_spec(world_root).world_version
    docs_out = archive_dir / "documents"
    cache_out = archive_dir / "cache"
    if docs_out.exists():
        shutil.rmtree(docs_out)
    if cache_out.exists():
        shutil.rmtree(cache_out)
    docs_out.mkdir(parents=True)
    cache_out.mkdir(parents=True)

    documents = load_runtime_documents(world_root / M5_PARTITION / "documents")
    by_id = {d.document_id: d for d in documents}
    live_cache = ExtractionCache()
    cache_keys: dict[str, str] = {}
    copied_cache = 0
    missing_cache = []

    for path in sorted((full_out / "documents").glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        doc_id = payload["document_id"]
        shutil.copy2(path, docs_out / path.name)
        key = (payload.get("metadata") or {}).get("cache_key")
        if not key:
            # Derive by dry extract key via offline probe
            continue
        cache_keys[doc_id] = key
        src = live_cache.root / f"{key}.json"
        if src.exists():
            shutil.copy2(src, cache_out / f"{key}.json")
            copied_cache += 1
        else:
            missing_cache.append(doc_id)

    # Ensure cache keys for all docs by computing via extractor preflight identity
    ledger = UsageLedger(path=archive_dir / "_unused_ledger.json")
    ext = _build_full_extractor(
        mode="offline_replay",
        allow_paid=False,
        ledger=ledger,
        cache=ExtractionCache(root=live_cache.root),
    )
    for doc in documents:
        if doc.document_id in cache_keys:
            continue
        # extract once to discover key (offline; should hit live cache)
        r = ext.extract(doc)
        key = (r.metadata or {}).get("cache_key")
        if key:
            cache_keys[doc.document_id] = key
            src = live_cache.root / f"{key}.json"
            if src.exists() and not (cache_out / f"{key}.json").exists():
                shutil.copy2(src, cache_out / f"{key}.json")
                copied_cache += 1
            elif not src.exists():
                missing_cache.append(doc.document_id)

    manifest = {
        "archive_version": f"{world_version}-l2-extraction-1.0.0",
        "world_version": world_version,
        "configuration_id": M5_EXTRACTOR_CONFIG_ID,
        "model_snapshot": DEFAULT_MODEL_SNAPSHOT,
        "prompt_id": M5_PROMPT_ID,
        "n_documents": len(list(docs_out.glob("*.json"))),
        "n_cache_entries": len(list(cache_out.glob("*.json"))),
        "document_content_hashes": {d.document_id: d.content_hash for d in documents},
        "cache_keys_by_document": cache_keys,
        "missing_cache_documents": missing_cache,
        "populated": True,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "notes": (
            "Self-contained offline replay: point ExtractionCache at archives/l2_extraction/cache "
            "and load documents from development/documents. Do not require live ledger or "
            "extraction_output/cache."
        ),
    }
    dump_json(archive_dir / "ARCHIVE_MANIFEST.json", manifest)
    (archive_dir / "README.md").write_text(
        """# M5.0 Frozen L2 Extraction Archive

## Contents

- `documents/GDOC*.json` — per-document extraction outcomes (raw, grounded, status, metadata)
- `cache/*.json` — cache payloads keyed by content-addressed cache key (replay identity)
- `ARCHIVE_MANIFEST.json` — configuration identity, document content hashes, cache key map

## Offline replay (no API key, no live cache)

```bash
# Uses archive cache only (isolated temp or direct path)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --verify-archive-replay
```

Construction and materialization:

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize-offline
```

Do not store credentials or operational ledgers here.
""",
        encoding="utf-8",
    )
    dump_json(
        archive_dir / "integrity.json",
        {
            "aggregate_sha256": hashlib.sha256(
                json.dumps(
                    {
                        str(p.relative_to(archive_dir)): _sha256_file(p)
                        for p in sorted(archive_dir.rglob("*"))
                        if p.is_file() and p.name != "integrity.json"
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest(),
            "n_files": sum(1 for p in archive_dir.rglob("*") if p.is_file() and p.name != "integrity.json"),
        },
    )
    return manifest


def verify_archive_replay(
    *,
    world_root: Path = WORLD_ROOT,
    archive_dir: Path = ARCHIVE_DIR,
) -> dict[str, Any]:
    """Replay using ONLY archive cache in a temp directory; paid disabled; no live cache."""
    with tempfile.TemporaryDirectory(prefix="m5_archive_replay_") as tmp:
        tmp_cache = Path(tmp) / "cache"
        shutil.copytree(archive_dir / "cache", tmp_cache)
        # Fresh empty ledger in temp
        ledger_path = Path(tmp) / "ledger.json"
        ledger = UsageLedger(path=ledger_path)
        ledger.save()
        extractor = _build_full_extractor(
            mode="offline_replay",
            allow_paid=False,
            ledger=ledger,
            cache=ExtractionCache(root=tmp_cache),
        )
        docs = load_runtime_documents(world_root / M5_PARTITION / "documents")
        outcomes = []
        for doc in docs:
            r = extractor.extract(doc)
            outcomes.append(
                {
                    "document_id": doc.document_id,
                    "ok": r.availability
                    in {"available", "empty_success", "partial"}
                    or (
                        # Preserve explicit failed cache payloads as offline-reproducible failures
                        r.availability == "operational_failure"
                        and (r.metadata or {}).get("cache_status") == "hit"
                    ),
                    "availability": r.availability,
                    "cache_status": (r.metadata or {}).get("cache_status"),
                    "error_code": r.operational_error_code,
                }
            )
        after = UsageLedger.load(ledger_path)
        report = {
            "ok": all(o["ok"] for o in outcomes) and after.paid_requests == 0,
            "n_documents": len(outcomes),
            "n_ok": sum(1 for o in outcomes if o["ok"]),
            "n_fail": sum(1 for o in outcomes if not o["ok"]),
            "paid_requests": after.paid_requests,
            "spend": after.estimated_spend_usd,
            "failures": [o for o in outcomes if not o["ok"]][:20],
            "availability_counts": dict(Counter(o["availability"] for o in outcomes)),
            "isolated_cache": True,
            "used_live_cache": False,
            "used_live_ledger": False,
        }
        dump_json(archive_dir / "offline_archive_replay_verification.json", report)
        dump_json(world_root / "reports" / "offline_archive_replay_verification.json", report)
        return report


def _result_from_archive_file(path: Path) -> ExtractionResult:
    payload = json.loads(path.read_text(encoding="utf-8"))
    grounded = None
    g = payload.get("grounded")
    if g is not None:
        rejected = []
        for r in g.get("rejected") or []:
            if isinstance(r, dict):
                rejected.append(
                    RejectedComponent(
                        component_kind=r.get("component_kind", "unknown"),
                        component_id=r.get("component_id", ""),
                        reason_code=r.get("reason_code", "unknown"),
                        message=r.get("message", ""),
                        severity=r.get("severity", "component"),
                        raw_payload=r.get("raw_payload"),
                    )
                )
        grounded = GroundingResult(
            document_id=payload["document_id"],
            status=g.get("status", "partial"),
            mentions=[EntityMention.model_validate(m) for m in g.get("mentions") or []],
            events=[ExtractedIncident.model_validate(e) for e in g.get("events") or []],
            assertions=[Assertion.model_validate(a) for a in g.get("assertions") or []],
            rejected=rejected,
        )
    raw = None
    if payload.get("raw"):
        raw = RawExtraction.model_validate(payload["raw"])
    return ExtractionResult(
        document_id=payload["document_id"],
        extractor_id=payload.get("extractor_id", "X2"),
        configuration_id=payload.get("configuration_id", M5_EXTRACTOR_CONFIG_ID),
        availability=payload.get("availability", "operational_failure"),
        raw=raw,
        grounded=grounded,
        operational_error=payload.get("operational_error"),
        operational_error_code=payload.get("operational_error_code"),
        metadata=payload.get("metadata") or {},
    )


def run_full_construction(
    *,
    world_root: Path = WORLD_ROOT,
    archive_dir: Path = ARCHIVE_DIR,
    out_dir: Path = DEFAULT_FULL_OUT,
) -> tuple[ConstructionRunResult, Dataset, dict[str, Any]]:
    """Non-oracle construction from archive-backed extraction results."""
    docs = load_runtime_documents(world_root / M5_PARTITION / "documents")
    by_id = {d.document_id: d for d in docs}
    archive_docs = {p.stem: p for p in (archive_dir / "documents").glob("*.json")}

    def extract_fn(document: Document) -> ExtractionResult:
        path = archive_docs.get(document.document_id)
        if path is None:
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id="archive",
                configuration_id=M5_EXTRACTOR_CONFIG_ID,
                availability="operational_failure",
                operational_error="missing archive extraction",
                operational_error_code="archive_miss",
            )
        return _result_from_archive_file(path)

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

    dispositions = Counter()
    predicates = Counter()
    materialization = Counter()
    unknown_attr_accepted = []
    for cand in run.candidates:
        disp = (
            cand.promotion.primary_disposition.value
            if cand.promotion
            else "no_promotion"
        )
        dispositions[disp] += 1
        predicates[cand.predicate.value] += 1
        materialization[cand.materialization_status] += 1

    accepted_by_pred = Counter(f.predicate.value for f in run.accepted_facts)
    for f in run.accepted_facts:
        if f.predicate == Predicate.PRODUCES:
            lt = (f.relationship_attributes or {}).get("lead_time_days")
            status = (f.relationship_attributes or {}).get("lead_time_status")
            if lt is None or status == "missing":
                unknown_attr_accepted.append(
                    {
                        "fact_id": f.fact_id,
                        "predicate": "PRODUCES",
                        "subject": f.subject_canonical_id,
                        "object": f.object_canonical_id,
                        "lead_time_days": lt,
                        "lead_time_status": status,
                    }
                )
        if f.predicate == Predicate.AFFECTS and f.incident_attributes:
            attrs = f.incident_attributes
            if attrs.get("type") is None or attrs.get("status") is None or attrs.get("start_date") is None:
                unknown_attr_accepted.append(
                    {
                        "fact_id": f.fact_id,
                        "predicate": "AFFECTS",
                        "subject": f.subject_canonical_id,
                        "object": f.object_canonical_id,
                        "incident_attributes": attrs,
                    }
                )

    report = {
        "ok": True,
        "construction_config": construction_config_defaults(),
        "n_documents": len(docs),
        "n_candidates": len(run.candidates),
        "n_accepted_facts": len(run.accepted_facts),
        "n_corroborations": len(run.corroborations),
        "n_withheld": len(run.withheld_candidates),
        "accepted_facts_by_predicate": dict(accepted_by_pred),
        "disposition_counts": dict(dispositions),
        "predicate_counts": dict(predicates),
        "materialization_counts": dict(materialization),
        "validation_error_count": len(val_errors),
        "validation_errors_sample": val_errors[:20],
        "reconstructed_counts": {
            "suppliers": len(reconstructed.suppliers),
            "facilities": len(reconstructed.facilities),
            "items": len(reconstructed.items),
            "customers": len(reconstructed.customers),
            "orders": len(reconstructed.orders),
            "incidents": len(reconstructed.incidents),
            "produces": len(reconstructed.produces),
            "used_in": len(reconstructed.used_in),
            "order_items": len(reconstructed.order_items),
            "incident_facilities": len(reconstructed.incident_facilities),
        },
        "base_counts": {
            "produces": len(load_dataset(world_root / M5_PARTITION / "base_graph").produces),
            "incidents": len(load_dataset(world_root / M5_PARTITION / "base_graph").incidents),
            "incident_facilities": len(
                load_dataset(world_root / M5_PARTITION / "base_graph").incident_facilities
            ),
        },
        "accepted_facts_with_unknown_attributes": unknown_attr_accepted[:40],
        "n_accepted_with_unknown_attributes": len(unknown_attr_accepted),
        "accepted_fact_ids": [f.fact_id for f in run.accepted_facts],
        "corroboration_samples": run.corroborations[:30],
    }
    write_construction_run_json(out_dir / "construction_run.json", run)
    write_dataset(reconstructed, out_dir / "combined_dataset")
    write_dataset(reconstructed, world_root / "development" / "combined_graph")
    dump_json(out_dir / "construction_report.json", report)
    dump_json(world_root / "reports" / "full_construction_report.json", report)
    return run, reconstructed, report


def build_and_persist_provenance(
    *,
    world_root: Path,
    run: ConstructionRunResult,
    combined: Dataset,
    out_dir: Path,
) -> dict[str, Any]:
    """Rebuild structured provenance from persisted reconstruction + documentary merge."""
    from supply_chain_kg.evaluation.generator import generate_world
    from supply_chain_kg.evaluation.m5_world.coverage import (
        SourceCoverageManifest,
        apply_source_coverage,
    )
    from supply_chain_kg.evaluation.m5_world.topology import (
        analyze_topology,
        enrich_topology,
        needs_topology_extension,
    )
    from supply_chain_kg.evaluation.m5_world.reconstruct import (
        reconstruct_m5_structured,
        build_structured_provenance_bundle,
    )
    from supply_chain_kg.provenance.documentary import build_documentary_provenance, merge_provenance_bundles
    from supply_chain_kg.provenance.models import ProvenanceBundle

    spec = resolve_world_spec(world_root)
    # Prefer loading sources via regenerating observable world (deterministic, offline)
    world = generate_world(spec.generator_config)
    before = analyze_topology(world.canonical)
    if needs_topology_extension(before):
        world, _ = enrich_topology(
            world, seed=spec.topology_seed, n_families=spec.n_topology_families
        )
    # Load coverage from frozen manifest to stay exact
    coverage = SourceCoverageManifest.from_dict(
        json.loads((world_root / "structured" / "source_coverage_manifest.json").read_text())
    )
    observable = apply_source_coverage(world, coverage)
    # Prefer persisted observable sources when present (exact Stage A dump).
    sources_dir = world_root / "structured" / "observable_sources"
    if sources_dir.exists():
        from supply_chain_kg.integration.adapters import load_heterogeneous_sources
        from dataclasses import replace

        observable = replace(
            observable, sources=load_heterogeneous_sources(sources_dir)
        )
    recon, _, _ = reconstruct_m5_structured(observable)
    structured = build_structured_provenance_bundle(
        recon, observable, dataset_id=spec.structured_dataset_id
    )
    docs = load_runtime_documents(world_root / M5_PARTITION / "documents")
    documentary = build_documentary_provenance(run, docs)
    combined_prov = merge_provenance_bundles(structured, documentary)

    prov_dir = world_root / "development" / "provenance"
    prov_dir.mkdir(parents=True, exist_ok=True)
    from dataclasses import asdict

    dump_json(prov_dir / "combined_provenance_bundle.json", asdict(combined_prov))
    summary = provenance_bundle_summary(combined_prov)
    dump_json(prov_dir / "combined_provenance_summary.json", summary)
    dump_json(out_dir / "combined_provenance_summary.json", summary)
    dump_json(world_root / "reports" / "combined_provenance_summary.json", summary)
    # Also keep construction run for rematerialization
    write_construction_run_json(world_root / "development" / "construction_run.json", run)
    return {"summary": summary, "bundle": combined_prov, "reconstruction": recon}


def load_provenance_bundle(path: Path):
    from dataclasses import fields

    from supply_chain_kg.provenance.models import (
        ProvAssertionRecord,
        ProvAttributeFactRecord,
        ProvDecisionRecord,
        ProvDocumentRecord,
        ProvFactRecord,
        ProvenanceBundle,
        ProvSourceRecord,
        ProvSupportLink,
    )

    raw = json.loads(path.read_text(encoding="utf-8"))

    def _load(cls, rows):
        names = {f.name for f in fields(cls)}
        return [cls(**{k: v for k, v in row.items() if k in names}) for row in rows]

    bindings = [tuple(x) for x in raw.get("relationship_fact_bindings") or []]
    return ProvenanceBundle(
        documents=_load(ProvDocumentRecord, raw.get("documents") or []),
        assertions=_load(ProvAssertionRecord, raw.get("assertions") or []),
        decisions=_load(ProvDecisionRecord, raw.get("decisions") or []),
        facts=_load(ProvFactRecord, raw.get("facts") or []),
        attribute_facts=_load(ProvAttributeFactRecord, raw.get("attribute_facts") or []),
        source_records=_load(ProvSourceRecord, raw.get("source_records") or []),
        support_links=_load(ProvSupportLink, raw.get("support_links") or []),
        relationship_fact_bindings=bindings,  # type: ignore[arg-type]
        metadata=dict(raw.get("metadata") or {}),
    )


def materialize_combined(
    *,
    combined: Dataset,
    provenance,
    reset: bool = True,
    world_root: Path = WORLD_ROOT,
    out_dir: Path = DEFAULT_FULL_OUT,
) -> dict[str, Any]:
    from supply_chain_kg.database import neo4j_session
    from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
    from supply_chain_kg.safety import assert_approved_test_settings, clear_test_graph

    settings = Settings(
        neo4j_uri="bolt://127.0.0.1:7688",
        neo4j_user="neo4j",
        neo4j_password="changeme-test-password",
        neo4j_database="neo4j",
    )
    assert_approved_test_settings(settings)
    report: dict[str, Any] = {"uri": settings.neo4j_uri, "steps": []}
    with neo4j_session(settings) as session:
        if reset:
            clear_test_graph(session, settings)
            report["steps"].append("cleared_test_graph")
        stats = ingest_dataset_with_provenance(session, combined, provenance)
        report["steps"].append(
            {
                "ingest": {
                    "canonical": stats.canonical.__dict__
                    if hasattr(stats.canonical, "__dict__")
                    else str(stats.canonical),
                    "documents": stats.documents,
                    "assertions": stats.assertions,
                    "decisions": stats.decisions,
                    "facts": stats.facts,
                    "attribute_facts": stats.attribute_facts,
                    "source_records": stats.source_records,
                    "support_links": stats.support_links,
                }
            }
        )
        stats2 = ingest_dataset_with_provenance(session, combined, provenance)
        report["steps"].append(
            {
                "reingest_idempotent": {
                    "facts": stats2.facts,
                    "assertions": stats2.assertions,
                    "decisions": stats2.decisions,
                }
            }
        )
        report["ok"] = True
    (world_root / "reports").mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    dump_json(world_root / "reports" / "materialization_report.json", report)
    dump_json(out_dir / "materialization_report.json", report)
    return report


def refresh_world_integrity(world_root: Path = WORLD_ROOT, *, stage: str = "B_full") -> str:
    world_version = resolve_world_spec(world_root).world_version
    fps: dict[str, str] = {}
    for path in sorted(world_root.rglob("*")):
        if not path.is_file() or path.name in {"FREEZE.json", "integrity_manifest.json"}:
            continue
        fps[str(path.relative_to(world_root))] = _sha256_file(path)
    aggregate = hashlib.sha256(json.dumps(fps, sort_keys=True).encode()).hexdigest()
    dump_json(
        world_root / "integrity_manifest.json",
        {
            "world_version": world_version,
            "aggregate_sha256": aggregate,
            "n_files": len(fps),
            "files": fps,
            "stage": stage,
        },
    )
    freeze = {
        "world_version": world_version,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "aggregate_sha256": aggregate,
        "stage": stage,
        "paid_extraction_executed": True,
        "paid_scope": "full_corpus",
        "configuration_id": M5_EXTRACTOR_CONFIG_ID,
        "notes": (
            f"{world_version} Stage B full corpus extracted and archived. "
            "Combined graph under development/combined_graph; "
            "L2 archive under archives/l2_extraction/."
        ),
    }
    dump_json(world_root / "FREEZE.json", freeze)
    return aggregate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage B full closure (M5 or M6 world root)")
    parser.add_argument("--world-root", type=Path, default=WORLD_ROOT)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--extract", action="store_true")
    parser.add_argument("--finalize-archive", action="store_true")
    parser.add_argument("--verify-archive-replay", action="store_true")
    parser.add_argument("--construct", action="store_true")
    parser.add_argument("--provenance", action="store_true")
    parser.add_argument("--materialize", action="store_true")
    parser.add_argument("--all", action="store_true", help="extract→archive→replay→construct→prov→materialize")
    parser.add_argument("--skip-extract", action="store_true")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env")
    except Exception:  # noqa: BLE001
        pass

    world_root = args.world_root.resolve()
    _ledger_path, default_out, _ledger_rel, _wv = _paths_for_world(world_root)
    out_dir = (args.out or default_out).resolve()
    archive_dir = resolve_world_spec(world_root).archive_dir(world_root)

    if args.all:
        args.extract = not args.skip_extract
        args.finalize_archive = True
        args.verify_archive_replay = True
        args.construct = True
        args.provenance = True
        args.materialize = True

    if args.extract:
        summary = run_full_extraction(world_root=world_root, out_dir=out_dir)
        print(json.dumps({"extraction": {
            "ok": summary.get("ok"),
            "n_processed": summary.get("n_processed"),
            "n_success": summary.get("n_success"),
            "n_partial": summary.get("n_partial"),
            "n_failure": summary.get("n_failure"),
            "cache_hits": summary.get("cache_hits"),
            "ledger": summary.get("ledger_after"),
            "stop_reason": summary.get("stop_reason"),
        }}, indent=2))
        if not summary.get("ok"):
            return 2

    if args.finalize_archive:
        man = finalize_extraction_archive(
            world_root=world_root, full_out=out_dir, archive_dir=archive_dir
        )
        print(json.dumps({"archive": {
            "n_documents": man["n_documents"],
            "n_cache_entries": man["n_cache_entries"],
            "missing_cache": man["missing_cache_documents"],
        }}, indent=2))

    if args.verify_archive_replay:
        rep = verify_archive_replay(world_root=world_root, archive_dir=archive_dir)
        print(json.dumps({"archive_replay": {
            "ok": rep.get("ok"),
            "n_ok": rep.get("n_ok"),
            "n_fail": rep.get("n_fail"),
            "paid_requests": rep.get("paid_requests"),
        }}, indent=2))
        if not rep.get("ok"):
            return 3

    run = None
    combined = None
    if args.construct:
        run, combined, crep = run_full_construction(
            world_root=world_root, archive_dir=archive_dir, out_dir=out_dir
        )
        print(json.dumps({"construction": {
            "ok": crep.get("ok"),
            "n_accepted": crep.get("n_accepted_facts"),
            "n_candidates": crep.get("n_candidates"),
            "accepted_by_pred": crep.get("accepted_facts_by_predicate"),
            "dispositions": crep.get("disposition_counts"),
        }}, indent=2))

    prov_bundle = None
    if args.provenance:
        if run is None:
            from supply_chain_kg.evaluation.m5_world.provenance_prep import load_construction_run_json

            run = load_construction_run_json(out_dir / "construction_run.json")
            combined = load_dataset(out_dir / "combined_dataset")
        prov_info = build_and_persist_provenance(
            world_root=world_root, run=run, combined=combined, out_dir=out_dir
        )
        prov_bundle = prov_info["bundle"]
        print(json.dumps({"provenance": prov_info["summary"]}, indent=2))

    if args.materialize:
        if combined is None:
            combined = load_dataset(out_dir / "combined_dataset")
        if prov_bundle is None:
            prov_bundle = load_provenance_bundle(
                world_root / "development" / "provenance" / "combined_provenance_bundle.json"
            )
        mat = materialize_combined(
            combined=combined,
            provenance=prov_bundle,
            reset=True,
            world_root=world_root,
            out_dir=out_dir,
        )
        print(json.dumps({"materialization": {"ok": mat.get("ok"), "steps": len(mat.get("steps", []))}}, indent=2))

    if args.all or args.finalize_archive:
        agg = refresh_world_integrity(world_root=world_root, stage="B_full")
        print(json.dumps({"integrity_aggregate": agg}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
