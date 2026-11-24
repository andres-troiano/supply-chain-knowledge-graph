"""Domain-model counterfactuals D0–D3 (attribute optionality; analytical only)."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.construction.oracle_linking import oracle_identity_fn_for_partition
from supply_chain_kg.evaluation.e2e.analytical import (
    AnalyticalDataset,
    apply_delta_analytical,
    collect_accepted_facts_analytical,
)
from supply_chain_kg.evaluation.e2e.fact_metrics import accepted_edges, novel_fact_metrics
from supply_chain_kg.evaluation.e2e.matrix import build_extract_fn
from supply_chain_kg.knowledge_construction.linking import M33_E3_CONFIGURATION
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.promotion import FROZEN_PROMOTION_CONTROLS, PromotionControls
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, load_partition_documents

DOMAIN_VARIANTS: dict[str, PromotionControls] = {
    "D0": FROZEN_PROMOTION_CONTROLS,
    "D1": replace(FROZEN_PROMOTION_CONTROLS, require_incident_status=False, analytical_partial_knowledge=True),
    "D2": replace(FROZEN_PROMOTION_CONTROLS, require_produces_lead_time=False, analytical_partial_knowledge=True),
    "D3": replace(
        FROZEN_PROMOTION_CONTROLS,
        require_incident_status=False,
        require_produces_lead_time=False,
        analytical_partial_knowledge=True,
    ),
}


def _run_domain_variant(
    variant: str,
    partition: str,
    *,
    extraction: str,
    root: Path,
) -> dict[str, Any]:
    controls = DOMAIN_VARIANTS[variant]
    docs = load_partition_documents(partition, root=root)
    extract_fn = build_extract_fn(extraction, partition, root, allow_paid_api=False, llm_mode="offline_replay")
    oracle_fn = None
    linking_mode = "runtime"
    if extraction == "oracle":
        linking_mode = "oracle"
        oracle_fn = oracle_identity_fn_for_partition(partition, root=root)

    collect_fn = partial(
        collect_accepted_facts_analytical,
        require_incident_status=controls.require_incident_status,
        require_produces_lead_time=controls.require_produces_lead_time,
    )
    apply_fn = partial(apply_delta_analytical, variant=variant)

    analytical = variant != "D0"
    config = ConstructionConfig(
        configuration_id=f"m3.4-domain-{variant.lower()}-{extraction}-{partition}",
        linking_mode=linking_mode,  # type: ignore[arg-type]
        matching_configuration=M33_E3_CONFIGURATION,
        promotion_controls=controls,
        analytical_mode=analytical,
    )
    kwargs: dict[str, Any] = {
        "partition": partition,
        "documents": docs,
        "extract_fn": extract_fn,
        "config": config,
        "oracle_identity_fn": oracle_fn,
        "root": root,
    }
    if analytical:
        kwargs["collect_accepted_fn"] = collect_fn
        kwargs["apply_delta_fn"] = apply_fn

    run, reconstructed, errors = construct_partition(**kwargs)
    pred = accepted_edges(run.accepted_facts)
    incomplete = {}
    if isinstance(reconstructed, AnalyticalDataset):
        incomplete = {
            "unknown_incident_status_ids": list(reconstructed.unknown_incident_status_ids),
            "unknown_lead_time_keys": [list(k) for k in reconstructed.unknown_lead_time_keys],
            "materializable": False,
        }
    return {
        "variant": variant,
        "extraction": extraction,
        "partition": partition,
        "accepted_facts": len(run.accepted_facts),
        "predicted_edges": sorted(pred),
        "incomplete": incomplete,
        "errors": errors,
        "dataset": reconstructed,
        "run": run,
    }


def run_domain_counterfactuals(
    partition: str,
    *,
    root: Path | None = None,
    reference_a: set[tuple[str, str, str]] | None = None,
) -> dict[str, Any]:
    """Run D0–D3 for X2 predictions and oracle policy-conditioned refs B_Dx."""
    root = root or DOCUMENTS_ROOT
    x2_variants = {
        v: _run_domain_variant(v, partition, extraction="l2", root=root)
        for v in ("D0", "D1", "D2", "D3")
    }
    oracle_variants = {
        v: _run_domain_variant(v, partition, extraction="oracle", root=root)
        for v in ("D0", "D1", "D2", "D3")
    }

    reports: dict[str, Any] = {"partition": partition, "x2": {}, "oracle_policy_refs": {}}
    for v, payload in x2_variants.items():
        pred = set(map(tuple, payload["predicted_edges"]))
        entry: dict[str, Any] = {
            "accepted_facts": payload["accepted_facts"],
            "predicted_edges": payload["predicted_edges"],
            "incomplete": payload["incomplete"],
            "materialization_blocked": v != "D0",
        }
        if reference_a is not None:
            entry["against_reference_a"] = novel_fact_metrics(pred, reference_a)
        # Variant-specific policy oracle B_Dv
        b_edges = set(map(tuple, oracle_variants[v]["predicted_edges"]))
        entry["against_variant_oracle_B"] = novel_fact_metrics(pred, b_edges)
        entry["variant_oracle_edge_count"] = len(b_edges)
        entry["edges_only_in_variant_oracle"] = sorted(b_edges - pred)
        reports["x2"][v] = entry
        reports["oracle_policy_refs"][f"B_{v}"] = {
            "edge_count": len(b_edges),
            "edges": sorted(b_edges),
            "incomplete": oracle_variants[v]["incomplete"],
        }

    # Additional facts admitted vs D0
    d0 = set(map(tuple, x2_variants["D0"]["predicted_edges"]))
    reports["additional_vs_d0"] = {
        v: sorted(set(map(tuple, x2_variants[v]["predicted_edges"])) - d0)
        for v in ("D1", "D2", "D3")
    }
    return reports
