"""Build the M5.0 unified development dataset (Stage A, offline).

Usage:
    uv run --locked python -m supply_chain_kg.evaluation.m5_world.build [--root PATH]

No paid LLM or embedding calls. Does not modify historical corpora.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from random import Random
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.evaluation.document_corpus.annotations import (
    ItemAliasCatalog,
    ItemAliasEntry,
    PartitionGraphBundle,
)
from supply_chain_kg.evaluation.document_corpus.build_helpers import (
    dump_json,
    write_partition_artifacts,
)
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.evaluation.generator import generate_world
from supply_chain_kg.evaluation.m5_world.aliases import build_item_aliases
from supply_chain_kg.evaluation.m1_fixture import write_heterogeneous_sources
from supply_chain_kg.evaluation.m5_world.config import (
    M5_DATASET_ROOT_NAME,
)
from supply_chain_kg.evaluation.m5_world.coverage import (
    apply_source_coverage,
    build_source_coverage,
)
from supply_chain_kg.evaluation.m5_world.documents import generate_documentary_corpus
from supply_chain_kg.evaluation.m5_world.extract_runner import (
    build_extraction_runner_plan,
    construction_config_defaults,
    ensure_m5_ledger,
    write_runner_plan,
)
from supply_chain_kg.evaluation.m5_world.reconstruct import (
    build_structured_provenance_bundle,
    persist_reconstruction,
    reconstruct_m5_structured,
)
from supply_chain_kg.evaluation.m5_world.topology import (
    analyze_topology,
    enrich_topology,
    needs_topology_extension,
)
from supply_chain_kg.evaluation.m5_world.world_spec import WorldBuildSpec, m5_world_spec
from supply_chain_kg.validation import validate_dataset


def default_root() -> Path:
    return REPO_ROOT / "data" / M5_DATASET_ROOT_NAME


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_fingerprint(root: Path) -> dict[str, str]:
    fps: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "FREEZE.json":
            rel = str(path.relative_to(root))
            fps[rel] = _sha256_file(path)
    return fps


def build_item_catalog(
    *,
    partition: str,
    aliases: dict[str, list[str]],
    dataset,
    catalog_version: str = "m5.0-item-catalog-1.0.0",
) -> ItemAliasCatalog:
    entries: list[ItemAliasEntry] = []
    for item in dataset.items:
        forms = aliases.get(item.id, [])
        display = forms[0] if forms else item.name
        entries.append(
            ItemAliasEntry(
                item_id=item.id,
                canonical_name=display,
                item_code=item.id,
                aliases=[a for a in forms if a != display],
            )
        )
    return ItemAliasCatalog(
        catalog_version=catalog_version,
        partition=partition,
        entries=entries,
        ambiguous_aliases={},
        notes=(
            "Runtime-visible aliases for documentary item linking. "
            "Generated deterministically; not hidden reference mappings."
        ),
    )


def _cross_source_path_candidates(
    *,
    reference,
    coverage,
    reconstructed,
) -> list[dict[str, Any]]:
    """Identify potential incident→order paths that depend on documentary-only knowledge."""
    from collections import defaultdict

    parents: dict[str, set[str]] = defaultdict(set)
    for u in reference.used_in:
        parents[u.constituent_item_id].add(u.parent_item_id)

    def dependents(start: str) -> set[str]:
        out: set[str] = set()
        stack = [start]
        while stack:
            n = stack.pop()
            for p in parents.get(n, ()):
                if p not in out:
                    out.add(p)
                    stack.append(p)
        return out

    pending = {o.id for o in reference.orders if o.status.value == "pending"}
    item_orders: dict[str, set[str]] = defaultdict(set)
    for oi in reference.order_items:
        if oi.order_id in pending:
            item_orders[oi.item_id].add(oi.order_id)

    ref_prod = {(p.facility_id, p.item_id): p for p in reference.produces}
    recon_prod = {(p.facility_id, p.item_id) for p in reconstructed.produces}
    recon_aff = {(a.incident_id, a.facility_id) for a in reconstructed.incident_facilities}
    recon_inc = {i.id for i in reconstructed.incidents}

    candidates: list[dict[str, Any]] = []
    for inc_id in coverage.documentary_only_incident_ids:
        facs = [
            a.facility_id
            for a in reference.incident_facilities
            if a.incident_id == inc_id
        ]
        for fac in facs:
            for (f, item), _prod in ref_prod.items():
                if f != fac:
                    continue
                reach = {item} | dependents(item)
                orders = sorted({oid for r in reach for oid in item_orders.get(r, ())})
                if not orders:
                    continue
                path_requires_doc = True  # incident withheld from structured
                produces_in_recon = (fac, item) in recon_prod
                candidates.append(
                    {
                        "reference_incident_id": inc_id,
                        "facility_id": fac,
                        "produced_item_id": item,
                        "example_order_ids": orders[:5],
                        "n_pending_orders": len(orders),
                        "requires_documentary_affects": path_requires_doc,
                        "produces_present_in_reconstruction": produces_in_recon,
                        "incident_present_in_reconstruction": inc_id in recon_inc,
                        "affects_present_in_reconstruction": (inc_id, fac) in recon_aff,
                        "note": (
                            "Intended path; Stage B verifies documentary construction recovery. "
                            "Runtime incident id will be DOCINC-* not the reference GINC-*."
                        ),
                    }
                )
                if len(candidates) >= 25:
                    return candidates
    return candidates


def build_m5_world(
    *,
    root: Path,
    force: bool = False,
    spec: WorldBuildSpec | None = None,
) -> dict[str, Any]:
    spec = spec or m5_world_spec()
    root = root.resolve()
    if root.exists() and any(root.iterdir()) and not force:
        freeze = root / "FREEZE.json"
        if freeze.exists():
            raise SystemExit(
                f"Refusing to overwrite frozen world at {root}. Pass --force to rebuild."
            )

    if root.exists() and force:
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)

    runtime_dir = root / spec.partition
    reference_dir = root / "reference"
    reports_dir = root / "reports"
    structured_dir = root / "structured"
    for d in (runtime_dir, reference_dir, reports_dir, structured_dir):
        d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 1. Generate shared reference world
    # ------------------------------------------------------------------
    world = generate_world(spec.generator_config)
    validate_dataset(world.canonical).raise_if_invalid()
    ref_topo_before = analyze_topology(world.canonical)

    topology_ext_meta: dict[str, Any]
    if needs_topology_extension(ref_topo_before):
        world, topology_ext_meta = enrich_topology(
            world, seed=spec.topology_seed, n_families=spec.n_topology_families
        )
        validate_dataset(world.canonical).raise_if_invalid()
        topology_ext_meta = {
            **topology_ext_meta,
            "version": spec.topology_extension_version,
            "pre_extension_notes": ref_topo_before.notes,
            "pre_extension_multi_path": ref_topo_before.n_multi_path_item_order_pairs,
            "pre_extension_diamonds": ref_topo_before.n_diamond_pairs,
        }
    else:
        topology_ext_meta = {
            "applied": False,
            "reason": "initial_topology_sufficient",
            "version": spec.topology_extension_version,
            "pre_extension_notes": ref_topo_before.notes,
        }

    ref_topo = analyze_topology(world.canonical)

    # ------------------------------------------------------------------
    # 2. Source coverage split
    # ------------------------------------------------------------------
    coverage = build_source_coverage(
        world,
        seed=spec.coverage_seed,
        n_doc_only_produces=spec.n_doc_only_produces,
        n_doc_only_incidents=spec.n_doc_only_incidents,
        n_corroboration=spec.n_corroboration,
    )
    observable_world = apply_source_coverage(world, coverage)
    observable_topo = analyze_topology(
        # Observable structural graph approximation: reference minus doc-only
        # incidents/affects and doc-only produces (ERP still complete).
        _observable_dataset_view(world.canonical, coverage)
    )

    # ------------------------------------------------------------------
    # 3. Aliases + documentary corpus
    # ------------------------------------------------------------------
    alias_rng = Random(spec.alias_seed)
    item_aliases = build_item_aliases(world.canonical, alias_rng)
    corpus = generate_documentary_corpus(
        reference=world.canonical,
        coverage=coverage,
        item_aliases=item_aliases,
        seed=spec.document_seed,
        target_documents=spec.target_documents,
        as_of_date=date.fromisoformat(spec.as_of_date),
        document_id_prefix=spec.document_id_prefix,
    )

    # ------------------------------------------------------------------
    # 4. M2 reconstruction on observable sources (frozen E3; not gold mappings)
    # ------------------------------------------------------------------
    reconstruction, er_cfg, recon_topo = reconstruct_m5_structured(observable_world)
    structured_prov = build_structured_provenance_bundle(
        reconstruction,
        observable_world,
        dataset_id=spec.structured_dataset_id,
    )
    recon_report = persist_reconstruction(
        out_dir=structured_dir,
        result=reconstruction,
        configuration=er_cfg,
        topology=recon_topo,
        provenance=structured_prov,
    )

    # Exact coverage-filtered heterogeneous sources (R-source inputs)
    sources_dir = structured_dir / "observable_sources"
    write_heterogeneous_sources(observable_world.sources, sources_dir)
    dump_json(structured_dir / "source_coverage_manifest.json", coverage.to_dict())
    dump_json(
        structured_dir / "observable_source_counts.json",
        {
            "procurement_sourcing": len(observable_world.sources.procurement.sourcing),
            "risk_incidents": len(observable_world.sources.risk.incidents),
            "risk_impacts": len(observable_world.sources.risk.impacts),
            "erp_bom": len(observable_world.sources.erp.bom),
            "erp_facilities": len(observable_world.sources.erp.facilities),
            "erp_suppliers": len(observable_world.sources.erp.suppliers),
            "erp_items": len(observable_world.sources.erp.items),
            "erp_orders": len(observable_world.sources.erp.orders),
            "procurement_vendors": len(observable_world.sources.procurement.vendors),
            "procurement_sites": len(observable_world.sources.procurement.sites),
            "risk_organizations": len(observable_world.sources.risk.organizations),
            "risk_facilities": len(observable_world.sources.risk.facilities),
        },
    )

    # ------------------------------------------------------------------
    # 5. Runtime partition artifacts (NO gold annotations in runtime tree)
    # ------------------------------------------------------------------
    item_catalog = build_item_catalog(
        partition=spec.partition,
        aliases=item_aliases,
        dataset=reconstruction.dataset,
        catalog_version=spec.item_catalog_version,
    )
    # Runtime base_graph = reconstructed M2 dataset (not full reference)
    write_dataset(reconstruction.dataset, runtime_dir / "base_graph")
    dump_json(runtime_dir / "item_catalog.json", item_catalog)

    docs_dir = runtime_dir / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for doc in corpus.documents:
        dump_json(docs_dir / f"{doc.document_id}.json", doc)

    runtime_manifest = {
        "partition": spec.partition,
        "world_version": spec.world_version,
        "benchmark_as_of_date": spec.as_of_date,
        "n_documents": len(corpus.documents),
        "documents": [
            {
                "document_id": d.document_id,
                "relative_path": f"documents/{d.document_id}.json",
                "document_type": d.document_type.value,
                "content_hash": d.content_hash,
            }
            for d in corpus.documents
        ],
        "notes": (
            "Runtime inputs only: reconstructed base_graph, item_catalog, documents. "
            "No gold annotations, scenario labels, or reference-world dumps."
        ),
    }
    dump_json(runtime_dir / "manifest.json", runtime_manifest)

    # ------------------------------------------------------------------
    # 6. Evaluation-only reference tree
    # ------------------------------------------------------------------
    write_dataset(world.canonical, reference_dir / "reference_world")
    # expected_final_graph: reference with same structure (construction delta is Stage B)
    write_dataset(world.canonical, reference_dir / "expected_reference_world")
    dump_json(reference_dir / "source_coverage_manifest.json", coverage.to_dict())
    dump_json(reference_dir / "item_aliases.json", item_aliases)
    dump_json(reference_dir / "world_config.json", asdict(spec.generator_config))
    dump_json(reference_dir / "world_metadata.json", world.metadata)
    dump_json(reference_dir / "topology_extension.json", topology_ext_meta)
    # Generator identity mappings — evaluation-only; never runtime ER inputs
    dump_json(
        reference_dir / "ground_truth_mappings.json",
        [m.model_dump(mode="json") for m in world.ground_truth.identity_mappings],
    )
    dump_json(
        reference_dir / "relationship_facts.json",
        [f.model_dump(mode="json") for f in world.ground_truth.in_scope_relationships],
    )

    ann_dir = reference_dir / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)
    for bundle in corpus.bundles:
        dump_json(ann_dir / f"{bundle.extraction.document_id}.json", bundle)

    # Full partition-style write for eval convenience (includes expected graphs)
    novel_ids = []
    corr_ids = []
    for b in corpus.bundles:
        for f in b.canonical_facts:
            if f.is_novel:
                novel_ids.append(f.fact_id)
            else:
                corr_ids.append(f.fact_id)
    graph_bundle = PartitionGraphBundle(
        partition=spec.partition,
        base_dataset_version=spec.world_version,
        final_dataset_version=f"{spec.world_version}+docs_intended",
        novel_fact_ids=sorted(set(novel_ids)),
        corroboration_fact_ids=sorted(set(corr_ids)),
        downstream_expectations=[],
    )
    write_partition_artifacts(
        partition_dir=reference_dir / "corpus_eval_bundle",
        partition=spec.partition,
        corpus_version=spec.world_version,
        annotation_version=spec.annotation_version,
        benchmark_as_of_date=spec.as_of_date,
        base_dataset_version=spec.world_version,
        generation_seed=spec.document_seed,
        documents=corpus.documents,
        bundles=corpus.bundles,
        base_graph=reconstruction.dataset,
        final_graph=world.canonical,
        item_catalog=item_catalog,
        graph_bundle=graph_bundle,
        scenario_by_doc=corpus.scenario_by_doc,
        notes="Evaluation-only bundle. Do not pass annotations to non-oracle runtime.",
    )

    # Review sample for owner
    review = []
    by_id = {d.document_id: d for d in corpus.documents}
    bundles_by_id = {b.extraction.document_id: b for b in corpus.bundles}
    for doc_id in corpus.review_sample_ids:
        doc = by_id[doc_id]
        bundle = bundles_by_id[doc_id]
        review.append(
            {
                "document_id": doc_id,
                "document_type": doc.document_type.value,
                "title": doc.title,
                "publication_date": doc.publication_date.isoformat(),
                "word_count": len(doc.text.split()),
                "text": doc.text,
                "scenarios": corpus.scenario_by_doc.get(doc_id, []),
                "assertions": [
                    {
                        "assertion_id": a.assertion_id,
                        "predicate": a.predicate.value,
                        "polarity": a.polarity.value,
                        "modality": a.modality.value,
                        "source_stance": a.source_stance.value,
                        "evidence_quotes": [e.quote for e in a.evidence_spans],
                    }
                    for a in bundle.extraction.assertions
                ],
                "eligibility": [
                    {"assertion_id": e.assertion_id, "disposition": e.disposition.value}
                    for e in bundle.eligibility
                ],
            }
        )
    dump_json(reports_dir / "annotation_review_sample.json", review)

    # ------------------------------------------------------------------
    # 7. Cross-source path candidates + suitability reports
    # ------------------------------------------------------------------
    cross_paths = _cross_source_path_candidates(
        reference=world.canonical,
        coverage=coverage,
        reconstructed=reconstruction.dataset,
    )
    dump_json(reports_dir / "cross_source_path_candidates.json", cross_paths)

    doc_lengths = [len(d.text) for d in corpus.documents]
    doc_words = [len(d.text.split()) for d in corpus.documents]
    type_counts: dict[str, int] = {}
    for d in corpus.documents:
        type_counts[d.document_type.value] = type_counts.get(d.document_type.value, 0) + 1

    suitability = {
        "world_version": spec.world_version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": asdict(spec.generator_config),
        "topology_extension": topology_ext_meta,
        "reference_topology": ref_topo.to_dict(),
        "reference_topology_before_extension": ref_topo_before.to_dict(),
        "observable_topology": observable_topo.to_dict(),
        "reconstructed_topology": recon_topo.to_dict(),
        "coverage": coverage.to_dict(),
        "documentary": {
            "n_documents": len(corpus.documents),
            "type_counts": type_counts,
            "chars_min": min(doc_lengths),
            "chars_median": sorted(doc_lengths)[len(doc_lengths) // 2],
            "chars_max": max(doc_lengths),
            "words_min": min(doc_words),
            "words_median": sorted(doc_words)[len(doc_words) // 2],
            "words_max": max(doc_words),
            "stats": corpus.stats,
            "review_sample_ids": corpus.review_sample_ids,
        },
        "reconstruction": {
            "configuration_id": er_cfg.configuration_id,
            "counts": recon_report["reconstructed_counts"],
            "quarantined": recon_report["quarantined_count"],
            "incomplete_incidents": recon_report["incomplete_incidents"],
            "lineage_count": recon_report["lineage_count"],
        },
        "cross_source_path_candidates": len(cross_paths),
        "textual_knowledge_estimate": {
            "documentary_chars": sum(doc_lengths),
            "documentary_words": sum(doc_words),
            "n_structured_source_records_approx": (
                len(observable_world.sources.erp.suppliers)
                + len(observable_world.sources.erp.facilities)
                + len(observable_world.sources.procurement.sourcing)
                + len(observable_world.sources.risk.impacts)
            ),
            "reconstructed_relationship_edges": (
                len(reconstruction.dataset.produces)
                + len(reconstruction.dataset.used_in)
                + len(reconstruction.dataset.order_items)
                + len(reconstruction.dataset.incident_facilities)
                + len(reconstruction.dataset.facilities)  # OPERATES
                + len(reconstruction.dataset.orders)  # PLACES
            ),
        },
        "runtime_reference_isolation": {
            "runtime_contains_annotations": False,
            "runtime_contains_reference_world": False,
            "runtime_contains_scenario_labels": False,
            "reference_dir": str(reference_dir.relative_to(root)),
        },
    }
    dump_json(reports_dir / "suitability_report.json", suitability)

    # ------------------------------------------------------------------
    # 8. Extraction runner preparation (no paid calls)
    # ------------------------------------------------------------------
    ledger_path = spec.ledger_path()
    ensure_m5_ledger(ledger_path)
    plan = build_extraction_runner_plan(
        document_ids=[d.document_id for d in corpus.documents],
        pilot_document_ids=list(corpus.review_sample_ids),
        ledger_path=ledger_path,
    )
    write_runner_plan(reports_dir / "extraction_runner_plan.json", plan)
    dump_json(reports_dir / "construction_config_defaults.json", construction_config_defaults())

    # ------------------------------------------------------------------
    # 9. Integrity / freeze
    # ------------------------------------------------------------------
    fingerprints = _file_fingerprint(root)
    aggregate = _sha256_bytes(
        json.dumps(fingerprints, sort_keys=True).encode("utf-8")
    )
    integrity = {
        "world_version": spec.world_version,
        "aggregate_sha256": aggregate,
        "n_files": len(fingerprints),
        "files": fingerprints,
    }
    dump_json(root / "integrity_manifest.json", integrity)

    freeze = {
        "world_version": spec.world_version,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "aggregate_sha256": aggregate,
        "stage": "A",
        "paid_extraction_executed": False,
        "notes": (
            "Stage A freeze: offline dataset + pipeline preparation. "
            "Stage B will add L2 extractions and combined materialization."
        ),
    }
    dump_json(root / "FREEZE.json", freeze)

    summary = {
        "ok": True,
        "root": portable_repo_path(root),
        "world_version": spec.world_version,
        "aggregate_sha256": aggregate,
        "n_documents": len(corpus.documents),
        "topology_extension_applied": bool(topology_ext_meta.get("applied")),
        "reconstruction_quarantined": recon_report["quarantined_count"],
        "cross_source_candidates": len(cross_paths),
        "pilot_document_ids": corpus.review_sample_ids,
        "indicative_full_extraction_usd": plan.indicative_full_usd,
        "ledger_path": spec.ledger_rel,
        "observable_sources_dir": str(sources_dir.relative_to(root)),
        "identity_mappings_path": "reference/ground_truth_mappings.json",
    }
    dump_json(reports_dir / "stage_a_summary.json", summary)
    return summary


def _observable_dataset_view(reference, coverage):
    """Reference dataset with documentary-only incidents/produces removed (analysis only)."""
    from supply_chain_kg.models import Dataset

    drop_inc = set(coverage.documentary_only_incident_ids)
    drop_prod = set(coverage.documentary_only_produces)
    return Dataset(
        suppliers=list(reference.suppliers),
        facilities=list(reference.facilities),
        items=list(reference.items),
        customers=list(reference.customers),
        orders=list(reference.orders),
        incidents=[i for i in reference.incidents if i.id not in drop_inc],
        produces=[
            p
            for p in reference.produces
            if (p.facility_id, p.item_id) not in drop_prod
        ],
        used_in=list(reference.used_in),
        order_items=list(reference.order_items),
        incident_facilities=[
            a
            for a in reference.incident_facilities
            if a.incident_id not in drop_inc
        ],
    )


def verify_reproducibility(
    *, root: Path, spec: WorldBuildSpec | None = None
) -> dict[str, Any]:
    """Regenerate into a temp sibling and compare aggregate hashes for key artifacts."""
    import tempfile

    spec = spec or m5_world_spec()
    with tempfile.TemporaryDirectory(prefix=f"{spec.dataset_root_name}_repro_") as tmp:
        tmp_root = Path(tmp) / spec.dataset_root_name
        summary2 = build_m5_world(root=tmp_root, force=True, spec=spec)
        freeze1 = json.loads((root / "FREEZE.json").read_text(encoding="utf-8"))
        # Compare selected stable artifacts (world config fingerprint + doc hashes)
        docs1 = sorted((root / spec.partition / "documents").glob("*.json"))
        docs2 = sorted((tmp_root / spec.partition / "documents").glob("*.json"))
        same_count = len(docs1) == len(docs2)
        same_hashes = same_count and all(
            _sha256_file(a) == _sha256_file(b) for a, b in zip(docs1, docs2)
        )
        cov1 = (root / "structured" / "source_coverage_manifest.json").read_text()
        cov2 = (tmp_root / "structured" / "source_coverage_manifest.json").read_text()
        map_path1 = root / "reference" / "ground_truth_mappings.json"
        map_path2 = tmp_root / "reference" / "ground_truth_mappings.json"
        if map_path1.exists() and map_path2.exists():
            mappings_match: bool | None = (
                map_path1.read_text() == map_path2.read_text()
            )
        else:
            mappings_match = None
        return {
            "document_count_match": same_count,
            "document_hashes_match": same_hashes,
            "coverage_match": cov1 == cov2,
            "identity_mappings_match": mappings_match,
            "original_aggregate": freeze1.get("aggregate_sha256"),
            "regenerated_aggregate": summary2.get("aggregate_sha256"),
            "regenerated_ok": summary2.get("ok"),
        }


def check_historical_integrity() -> dict[str, Any]:
    """Distinguish FREEZE presence from actual file-hash integrity verification."""
    hist_root = REPO_ROOT / "data" / "documents"
    freeze_path = hist_root / "FREEZE.json"
    if not freeze_path.exists():
        return {
            "ok": False,
            "check_kind": "freeze_manifest_presence",
            "reason": "historical_freeze_missing",
        }
    data = json.loads(freeze_path.read_text(encoding="utf-8"))
    result: dict[str, Any] = {
        "ok": True,
        "check_kind": "freeze_manifest_presence",
        "historical_freeze_present": True,
        "corpus_version": data.get("corpus_version") or data.get("version"),
        "freeze_integrity_aggregate": data.get("integrity_aggregate_sha256")
        or data.get("aggregate_sha256"),
        "path": str(freeze_path),
        "file_hash_verification": None,
    }
    integrity_path = hist_root / "integrity_manifest.json"
    if integrity_path.exists():
        try:
            from supply_chain_kg.evaluation.document_corpus.integrity import (
                verify_integrity_manifest,
            )

            errors = verify_integrity_manifest(hist_root)
            result["file_hash_verification"] = {
                "check_kind": "file_hash_verification",
                "ok": len(errors) == 0,
                "n_errors": len(errors),
                "errors_sample": errors[:10],
            }
            if errors:
                result["ok"] = False
        except Exception as exc:  # noqa: BLE001
            result["file_hash_verification"] = {
                "check_kind": "file_hash_verification",
                "ok": False,
                "error": str(exc),
            }
            result["ok"] = False
    else:
        result["file_hash_verification"] = {
            "check_kind": "file_hash_verification",
            "ok": None,
            "reason": "historical_integrity_manifest_missing_freeze_only_check",
        }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build M5.0 Stage A unified dataset")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verify-repro", action="store_true")
    args = parser.parse_args(argv)
    root = args.root or default_root()
    freeze_path = root / "FREEZE.json"
    if freeze_path.exists() and not args.force:
        summary = {
            "ok": True,
            "root": portable_repo_path(root),
            "skipped_rebuild": True,
            "reason": "already_frozen_use_force_to_rebuild",
            "aggregate_sha256": json.loads(freeze_path.read_text(encoding="utf-8")).get(
                "aggregate_sha256"
            ),
        }
    else:
        summary = build_m5_world(root=root, force=args.force)
    print(json.dumps(summary, indent=2))
    hist = check_historical_integrity()
    print(json.dumps({"historical_integrity": hist}, indent=2))
    if args.verify_repro:
        if not freeze_path.exists():
            print(json.dumps({"reproducibility": {"ok": False, "reason": "missing_freeze"}}))
            return 1
        repro = verify_reproducibility(root=root)
        print(json.dumps({"reproducibility": repro}, indent=2))
        if not repro.get("document_hashes_match") or not repro.get("coverage_match"):
            return 1
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
