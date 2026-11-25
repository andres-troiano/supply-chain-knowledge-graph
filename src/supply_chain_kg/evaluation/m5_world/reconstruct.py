"""M2 reconstruction for the M5.0 world using frozen E3 only."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from supply_chain_kg.entity_resolution.models import MatchingConfiguration
from supply_chain_kg.entity_resolution.resolver import resolve_entities
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.evaluation.generator import GeneratedWorld
from supply_chain_kg.evaluation.m5_world.topology import TopologyStats, analyze_topology
from supply_chain_kg.integration.adapters import build_master_catalog, extract_matching_records
from supply_chain_kg.integration.reconstruction import ReconstructionResult, reconstruct_canonical_dataset
from supply_chain_kg.provenance.structured import build_structured_provenance
from supply_chain_kg.provenance.models import ProvenanceBundle

FROZEN_E3_PATH = Path("benchmark_output/frozen_configurations.json")
SELECTED_M2_E3_KEY = "E3"


def load_frozen_m2_e3(path: Path | None = None) -> MatchingConfiguration:
    frozen_path = path or FROZEN_E3_PATH
    raw = json.loads(frozen_path.read_text(encoding="utf-8"))
    if SELECTED_M2_E3_KEY not in raw:
        raise KeyError(f"frozen configurations missing {SELECTED_M2_E3_KEY}")
    return MatchingConfiguration.model_validate(raw[SELECTED_M2_E3_KEY])


def reconstruct_m5_structured(
    world: GeneratedWorld,
    *,
    frozen_config_path: Path | None = None,
) -> tuple[ReconstructionResult, MatchingConfiguration, TopologyStats]:
    """Run non-oracle E3 reconstruction. No threshold tuning."""
    cfg = load_frozen_m2_e3(frozen_config_path)
    catalog = build_master_catalog(world.sources.erp)
    records = extract_matching_records(world.sources)
    bundle = resolve_entities(records, catalog, cfg)
    result = reconstruct_canonical_dataset(world.sources, bundle)
    stats = analyze_topology(result.dataset)
    return result, cfg, stats


def build_structured_provenance_bundle(
    result: ReconstructionResult,
    world: GeneratedWorld,
    *,
    dataset_id: str = "m5_development",
) -> ProvenanceBundle:
    return build_structured_provenance(
        result,
        world.sources,
        resolution=None,
        dataset_id=dataset_id,
    )


def persist_reconstruction(
    *,
    out_dir: Path,
    result: ReconstructionResult,
    configuration: MatchingConfiguration,
    topology: TopologyStats,
    provenance: ProvenanceBundle | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    write_dataset(result.dataset, out_dir / "reconstructed_dataset")
    report = {
        "configuration": configuration.model_dump(mode="json"),
        "reconstructed_counts": {
            "suppliers": len(result.dataset.suppliers),
            "facilities": len(result.dataset.facilities),
            "items": len(result.dataset.items),
            "customers": len(result.dataset.customers),
            "orders": len(result.dataset.orders),
            "incidents": len(result.dataset.incidents),
            "produces": len(result.dataset.produces),
            "used_in": len(result.dataset.used_in),
            "order_items": len(result.dataset.order_items),
            "affects": len(result.dataset.incident_facilities),
        },
        "quarantined_count": len(result.quarantined),
        "incomplete_incidents": list(result.incomplete_incidents),
        "ownership_conflicts": len(result.ownership_conflicts),
        "lineage_count": len(result.lineage),
        "topology": topology.to_dict(),
    }
    (out_dir / "reconstruction_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    (out_dir / "quarantined.json").write_text(
        json.dumps([asdict(q) for q in result.quarantined], indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    (out_dir / "lineage.json").write_text(
        json.dumps([asdict(e) for e in result.lineage], indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    if provenance is not None:
        # Persist a compact summary; full bundle can be rebuilt.
        summary = {
            "facts": len(provenance.facts),
            "attribute_facts": len(provenance.attribute_facts),
            "source_records": len(provenance.source_records),
            "support_links": len(provenance.support_links),
            "documents": len(provenance.documents),
            "assertions": len(provenance.assertions),
            "decisions": len(provenance.decisions),
        }
        (out_dir / "structured_provenance_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
    return report
