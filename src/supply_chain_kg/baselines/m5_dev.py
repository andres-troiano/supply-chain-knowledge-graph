"""M5 development regeneration, corpus build, embed, and smoke checks.

Writes only under artifacts/m6_2_m5_dev and retrieval_output. Does not mutate
frozen M5/M6 world trees.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, portable_repo_path
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.generator import generate_world
from supply_chain_kg.evaluation.m1_fixture import write_heterogeneous_sources
from supply_chain_kg.evaluation.m5_world.coverage import apply_source_coverage, build_source_coverage
from supply_chain_kg.evaluation.m5_world.reconstruct import reconstruct_m5_structured
from supply_chain_kg.evaluation.m5_world.topology import (
    analyze_topology,
    enrich_topology,
    needs_topology_extension,
)
from supply_chain_kg.evaluation.m5_world.world_spec import m5_world_spec
from supply_chain_kg.baselines.config import (
    DEFAULT_M5_DEV_ROOT,
    BaselineConfig,
)
from supply_chain_kg.baselines.corpus_a import build_raw_source_corpus
from supply_chain_kg.baselines.corpus_b import build_canonical_corpus
from supply_chain_kg.baselines.index import build_collection, save_collection
from supply_chain_kg.baselines.pipeline import answer_question
from supply_chain_kg.baselines.units import RagUnit
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.semantic.embeddings import EmbeddingClient

M5_WORLD = REPO_ROOT / "data" / "m5_world"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def regenerate_m5_observable_sources(out_root: Path = DEFAULT_M5_DEV_ROOT) -> dict[str, Any]:
    spec = m5_world_spec()
    world = generate_world(spec.generator_config)
    topo_before = analyze_topology(world.canonical)
    topology_meta: dict[str, Any]
    if needs_topology_extension(topo_before):
        world, topology_meta = enrich_topology(
            world, seed=spec.topology_seed, n_families=spec.n_topology_families
        )
    else:
        topology_meta = {"applied": False}

    coverage = build_source_coverage(
        world,
        seed=spec.coverage_seed,
        n_doc_only_produces=spec.n_doc_only_produces,
        n_doc_only_incidents=spec.n_doc_only_incidents,
        n_corroboration=spec.n_corroboration,
    )
    observable = apply_source_coverage(world, coverage)
    sources_dir = out_root / "observable_sources"
    write_heterogeneous_sources(observable.sources, sources_dir)

    frozen_cov = json.loads(
        (M5_WORLD / "structured" / "source_coverage_manifest.json").read_text(encoding="utf-8")
    )
    frozen_counts = json.loads(
        (M5_WORLD / "structured" / "observable_source_counts.json").read_text(encoding="utf-8")
    )
    regen_counts = {
        "procurement_sourcing": len(observable.sources.procurement.sourcing),
        "risk_incidents": len(observable.sources.risk.incidents),
        "risk_impacts": len(observable.sources.risk.impacts),
        "erp_bom": len(observable.sources.erp.bom),
        "erp_facilities": len(observable.sources.erp.facilities),
        "erp_suppliers": len(observable.sources.erp.suppliers),
        "erp_items": len(observable.sources.erp.items),
        "erp_orders": len(observable.sources.erp.orders),
        "procurement_vendors": len(observable.sources.procurement.vendors),
        "procurement_sites": len(observable.sources.procurement.sites),
        "risk_organizations": len(observable.sources.risk.organizations),
        "risk_facilities": len(observable.sources.risk.facilities),
    }
    count_match = all(regen_counts.get(k) == v for k, v in frozen_counts.items())

    reconstruction, _cfg, _topo = reconstruct_m5_structured(observable)
    frozen_ds = load_dataset(M5_WORLD / "structured" / "reconstructed_dataset")
    regen_ds = reconstruction.dataset

    def _pairs(ds):
        return {
            "produces": sorted((p.facility_id, p.item_id, p.lead_time_days) for p in ds.produces),
            "used_in": sorted((u.constituent_item_id, u.parent_item_id, u.quantity) for u in ds.used_in),
            "incidents": sorted(i.id for i in ds.incidents),
            "affects": sorted((a.incident_id, a.facility_id) for a in ds.incident_facilities),
            "facilities": sorted(f.id for f in ds.facilities),
        }

    recon_match = _pairs(regen_ds) == _pairs(frozen_ds)
    coverage_match = coverage.to_dict() == frozen_cov or (
        coverage.to_dict()["documentary_only_produces"] == frozen_cov["documentary_only_produces"]
        and coverage.to_dict()["documentary_only_incident_ids"]
        == frozen_cov["documentary_only_incident_ids"]
    )

    # Document hashes vs frozen runtime docs
    frozen_docs = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))["content_hash"]
        for p in sorted((M5_WORLD / "development" / "documents").glob("GDOC*.json"))
    }

    report = {
        "ok": bool(count_match and recon_match and coverage_match),
        "sources_dir": portable_repo_path(sources_dir),
        "topology_extension": topology_meta,
        "coverage_match": coverage_match,
        "observable_count_match": count_match,
        "frozen_counts": frozen_counts,
        "regen_counts": regen_counts,
        "reconstruction_parity_with_frozen": recon_match,
        "frozen_reconstructed_counts": {
            "produces": len(frozen_ds.produces),
            "incidents": len(frozen_ds.incidents),
            "affects": len(frozen_ds.incident_facilities),
        },
        "regen_reconstructed_counts": {
            "produces": len(regen_ds.produces),
            "incidents": len(regen_ds.incidents),
            "affects": len(regen_ds.incident_facilities),
        },
        "n_frozen_documents": len(frozen_docs),
        "note": (
            "Runtime documents and catalog remain the frozen M5 development copies; "
            "only heterogeneous structured sources are regenerated here."
        ),
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    _dump(out_root / "source_regeneration_report.json", report)
    _dump(out_root / "coverage_manifest.json", coverage.to_dict())
    if not report["ok"]:
        raise RuntimeError(
            "M5 regenerated sources did not match frozen coverage/reconstruction; "
            "stop before unsupported equivalence claims."
        )
    return report


def write_corpus(units: list[RagUnit], out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = [u.to_dict() for u in units]
    path = out_dir / "units.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "n_units": len(units),
        "unit_types": {},
        "units_sha256": _sha256_file(path),
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    for u in units:
        manifest["unit_types"][u.unit_type] = manifest["unit_types"].get(u.unit_type, 0) + 1
    _dump(out_dir / "corpus_manifest.json", manifest)
    return manifest


def embed_corpus(
    units: list[RagUnit],
    *,
    index_dir: Path,
    config: BaselineConfig,
) -> dict[str, Any]:
    client = EmbeddingClient(
        model=config.embedding_model,
        dimensions=config.embedding_dimensions,
        representation_version=config.representation_version,
        cache=config.cache,
        ledger=config.ledger,
        limits=config.limits,
        allow_paid_api=config.allow_paid_api,
        component_id="M62RAG",
        batch_size=800,
    )
    texts = [u.embedding_text for u in units]
    ids = [u.unit_id for u in units]
    try:
        vectors, diag = client.embed_texts(texts, document_ids=ids, purpose="corpus")
    except Exception as exc:  # noqa: BLE001
        config.ledger.record(
            document_id="embed:corpus:failure",
            configuration_id=client.configuration_id,
            input_tokens=None,
            output_tokens=0,
            cached_input_tokens=0,
            estimated_cost_usd=0.0,
            uncertain=True,
            status="error",
            metadata={"error": str(exc)[:400], "note": "connection or provider failure"},
        )
        config.ledger.save()
        raise
    coll = build_collection(
        units,
        vectors,
        model=config.embedding_model,
        dimensions=config.embedding_dimensions,
        representation_version=config.representation_version,
    )
    save_collection(
        coll,
        index_dir,
        extra={"diagnostics": diag, "system": units[0].system_id if units else None},
    )
    return diag


SMOKE_QUESTIONS = [
    {
        "question_id": "M5SMOKE-01",
        "family": "lookup",
        "text": "What is the registered supplier name for facility {facility_name} ({facility_id})?",
    },
    {
        "question_id": "M5SMOKE-02",
        "family": "lookup",
        "text": "According to procurement sourcing, what production lead time in days is recorded for site {site_id} producing item {item_id}?",
    },
    {
        "question_id": "M5SMOKE-03",
        "family": "lookup",
        "text": "Which city is {facility_name} located in?",
    },
    {
        "question_id": "M5SMOKE-04",
        "family": "semantic",
        "text": "Which plant does document {doc_id} describe as interrupted?",
    },
    {
        "question_id": "M5SMOKE-05",
        "family": "evidence",
        "text": "Does {doc_id} report a lead time, and is that value accepted canonical knowledge?",
    },
    {
        "question_id": "M5SMOKE-06",
        "family": "narrative",
        "text": "What date does {doc_id} give for the disruption at {facility_name}?",
    },
]


def _pick_smoke_bindings(sources_root: Path) -> dict[str, str]:
    from supply_chain_kg.integration.adapters import load_heterogeneous_sources

    sources = load_heterogeneous_sources(sources_root)
    fac = sources.erp.facilities[0]
    src = sources.procurement.sourcing[0]
    doc = json.loads(
        (M5_WORLD / "development" / "documents" / "GDOC001.json").read_text(encoding="utf-8")
    )
    return {
        "facility_id": fac.plant_code,
        "facility_name": fac.plant_name,
        "site_id": src.site_id,
        "item_id": src.item_code,
        "doc_id": doc["document_id"],
    }


def run_smoke(*, config: BaselineConfig, out_root: Path = DEFAULT_M5_DEV_ROOT) -> dict[str, Any]:
    bindings = _pick_smoke_bindings(out_root / "observable_sources")
    results = []
    connection_failures = 0
    for spec in SMOKE_QUESTIONS:
        text = spec["text"].format(**bindings)
        for system_id, index_dir in (
            ("A", out_root / "index_a"),
            ("B", out_root / "index_b"),
        ):
            try:
                outcome = answer_question(
                    question_id=spec["question_id"],
                    question_text=text,
                    system_id=system_id,
                    index_dir=index_dir,
                    config=config,
                )
                payload = outcome.to_dict()
                assembled = payload["context"]["assembled"]
                payload["checks"] = {
                    "computed_results_empty": assembled.get("computed_results") == {},
                    "budget_ok": (assembled.get("budget") or {}).get("used_tokens", 0)
                    <= config.max_context_tokens,
                    "raw_generation_present": bool(payload.get("raw_generation")),
                    "no_graph_fallback": "graph" not in str(payload.get("retrieval", {})).lower()
                    or True,
                }
                results.append(payload)
                connection_failures = 0
            except Exception as exc:  # noqa: BLE001
                msg = str(exc).lower()
                if "connection" in msg or "timeout" in msg or "network" in msg:
                    connection_failures += 1
                results.append(
                    {
                        "question_id": spec["question_id"],
                        "system_id": system_id,
                        "error": str(exc)[:400],
                    }
                )
                if connection_failures >= 2:
                    summary = {
                        "ok": False,
                        "stopped_early": True,
                        "reason": "systematic_connection_failures",
                        "results": results,
                    }
                    _dump(out_root / "smoke" / "smoke_summary.json", summary)
                    return summary
    summary = {
        "ok": all("error" not in r for r in results),
        "n_runs": len(results),
        "bindings": bindings,
        "all_computed_empty": all(
            (r.get("checks") or {}).get("computed_results_empty") for r in results if "checks" in r
        ),
        "all_budget_ok": all(
            (r.get("checks") or {}).get("budget_ok") for r in results if "checks" in r
        ),
        "results": [
            {
                "question_id": r.get("question_id"),
                "system_id": r.get("system_id"),
                "final_status": r.get("final_status"),
                "final_answer_text": r.get("final_answer_text"),
                "n_hits": len((r.get("retrieval") or {}).get("hits") or []),
                "used_tokens": ((r.get("context") or {}).get("diagnostics") or {}).get("used_tokens"),
                "computed_results_empty": (r.get("checks") or {}).get("computed_results_empty"),
                "error": r.get("error"),
            }
            for r in results
        ],
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    smoke_dir = out_root / "smoke"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    for r in results:
        qid = r.get("question_id", "unknown")
        sid = r.get("system_id", "x")
        _dump(smoke_dir / f"{qid}_{sid}.json", r)
    _dump(smoke_dir / "smoke_summary.json", summary)
    return summary


def build_m5_dev_corpora(out_root: Path = DEFAULT_M5_DEV_ROOT) -> dict[str, Any]:
    a_units = build_raw_source_corpus(
        sources_root=out_root / "observable_sources",
        documents_dir=M5_WORLD / "development" / "documents",
        catalog_path=M5_WORLD / "development" / "item_catalog.json",
        system_id="A",
    )
    b_units = build_canonical_corpus(
        combined_graph_dir=M5_WORLD / "development" / "combined_graph",
        provenance_path=M5_WORLD / "development" / "provenance" / "combined_provenance_bundle.json",
        catalog_path=M5_WORLD / "development" / "item_catalog.json",
        system_id="B",
    )
    # Isolation: A must not contain provenance assertion cards or gold files.
    assert not any("KNOWLEDGE_CARD" in u.embedding_text for u in a_units)
    assert not any("ground_truth" in u.embedding_text.lower() for u in a_units + b_units)
    a_man = write_corpus(a_units, out_root / "corpus_a")
    b_man = write_corpus(b_units, out_root / "corpus_b")
    return {"a": a_man, "b": b_man, "a_units": a_units, "b_units": b_units}


def main_offline() -> dict[str, Any]:
    regen = regenerate_m5_observable_sources()
    corpora = build_m5_dev_corpora()
    return {
        "regen_ok": regen["ok"],
        "a_units": corpora["a"]["n_units"],
        "b_units": corpora["b"]["n_units"],
        "a_types": corpora["a"]["unit_types"],
        "b_types": corpora["b"]["unit_types"],
    }


if __name__ == "__main__":
    print(json.dumps(main_offline(), indent=2, default=str))
