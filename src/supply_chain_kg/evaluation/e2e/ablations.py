"""One-factor-at-a-time validation ablations on frozen X2 predictions."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.e2e.fact_metrics import accepted_edges, novel_fact_metrics
from supply_chain_kg.evaluation.e2e.matrix import build_extract_fn
from supply_chain_kg.knowledge_construction.linking import M33_E3_CONFIGURATION
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.promotion import FROZEN_PROMOTION_CONTROLS, PromotionControls
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, load_partition_documents

ABLATION_CONTROLS: dict[str, PromotionControls] = {
    "V0": FROZEN_PROMOTION_CONTROLS,
    "V1": replace(FROZEN_PROMOTION_CONTROLS, enforce_modality=False),
    "V2": replace(FROZEN_PROMOTION_CONTROLS, enforce_stance=False),
    "V3": replace(FROZEN_PROMOTION_CONTROLS, enforce_assertion_temporal=False),
    "V4": replace(FROZEN_PROMOTION_CONTROLS, enforce_identity_abstention=False),
    "V5": replace(FROZEN_PROMOTION_CONTROLS, enforce_polarity=False),
}


def run_ablation(
    variant: str,
    partition: str,
    *,
    root: Path | None = None,
    reference_edges: set[tuple[str, str, str]] | None = None,
) -> dict[str, Any]:
    if variant not in ABLATION_CONTROLS:
        raise ValueError(f"unknown ablation {variant}")
    root = root or DOCUMENTS_ROOT
    docs = load_partition_documents(partition, root=root)
    extract_fn = build_extract_fn("l2", partition, root, allow_paid_api=False, llm_mode="offline_replay")
    controls = ABLATION_CONTROLS[variant]
    config = ConstructionConfig(
        configuration_id=f"m3.4-ablation-{variant.lower()}-{partition}",
        linking_mode="runtime",
        matching_configuration=M33_E3_CONFIGURATION,
        promotion_controls=controls,
        analytical_mode=True,  # never materialize permissive graphs
    )
    run, reconstructed, errors = construct_partition(
        partition=partition,
        documents=docs,
        extract_fn=extract_fn,
        config=config,
        root=root,
    )
    pred = accepted_edges(run.accepted_facts)
    report: dict[str, Any] = {
        "variant": variant,
        "partition": partition,
        "controls": {
            "enforce_modality": controls.enforce_modality,
            "enforce_stance": controls.enforce_stance,
            "enforce_assertion_temporal": controls.enforce_assertion_temporal,
            "enforce_identity_abstention": controls.enforce_identity_abstention,
            "enforce_polarity": controls.enforce_polarity,
            "require_incident_status": controls.require_incident_status,
            "require_produces_lead_time": controls.require_produces_lead_time,
        },
        "accepted_facts": len(run.accepted_facts),
        "predicted_edges": sorted(pred),
        "analytical_mode": True,
        "materialization_blocked": True,
        "validation_marker": errors[:1],
    }
    if reference_edges is not None:
        report["novel_fact_metrics"] = novel_fact_metrics(pred, reference_edges)
    return report


def run_all_ablations(
    partition: str,
    *,
    root: Path | None = None,
    reference_edges: set[tuple[str, str, str]] | None = None,
) -> dict[str, Any]:
    results = {
        v: run_ablation(v, partition, root=root, reference_edges=reference_edges)
        for v in ("V0", "V1", "V2", "V3", "V4", "V5")
    }
    v0_n = results["V0"]["accepted_facts"]
    deltas = {
        v: {
            "additional_accepted_facts": results[v]["accepted_facts"] - v0_n,
            "additional_edges": sorted(
                set(map(tuple, results[v]["predicted_edges"]))
                - set(map(tuple, results["V0"]["predicted_edges"]))
            ),
            "removed_edges": sorted(
                set(map(tuple, results["V0"]["predicted_edges"]))
                - set(map(tuple, results[v]["predicted_edges"]))
            ),
        }
        for v in results
        if v != "V0"
    }
    return {"partition": partition, "variants": results, "deltas_vs_v0": deltas}
