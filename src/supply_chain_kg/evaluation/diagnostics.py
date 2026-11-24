"""Post-hoc controlled relational-context diagnostics.

These experiments are labeled post-hoc because original held-out outcomes were
already inspected. They must not be presented as untouched test-set evaluation
or used to select a new production configuration.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
)
from supply_chain_kg.entity_resolution.resolver import resolve_entities
from supply_chain_kg.evaluation.benchmark import (
    DEFAULT_OUTPUT,
    _write_json,
    persist_run,
    run_method,
    summarize_comparison,
)
from supply_chain_kg.evaluation.error_attribution import attribute_facility_delta
from supply_chain_kg.evaluation.generator import TEST_CONFIG, generate_world
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth
from supply_chain_kg.integration.adapters import (
    build_master_catalog,
    extract_matching_records,
)
from supply_chain_kg.integration.source_models import HeterogeneousSources


DIAGNOSTIC_LABEL = (
    "POST-HOC DIAGNOSTIC — held-out outcomes previously inspected; "
    "not an untouched test evaluation; do not select production configs from these results."
)


def _load_frozen(path: Path) -> dict[str, MatchingConfiguration]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: MatchingConfiguration.model_validate(v) for k, v in raw.items()}


def _supplier_map_from_bundle(bundle) -> dict[tuple[str, str], str]:
    return bundle.accepted_map(EntityType.SUPPLIER)


def run_context_ablation(
    sources: HeterogeneousSources,
    ground_truth: EvaluationGroundTruth,
    frozen: dict[str, MatchingConfiguration],
    output_dir: Path,
) -> list[dict[str, Any]]:
    """Run original E3/E4 plus controlled equal-policy E4 / E4x variants."""
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog = build_master_catalog(sources.erp)
    records = extract_matching_records(sources)

    e3_cfg = frozen["E3"]
    e4_cfg = frozen["E4"]

    # Fixed supplier predictions from E3 (shared across controlled facility variants)
    e3_supplier_bundle = resolve_entities(records, catalog, e3_cfg)
    fixed_suppliers = _supplier_map_from_bundle(e3_supplier_bundle)

    e4_matched = deepcopy(e3_cfg)
    e4_matched.method = MatchingMethod.RELATIONSHIP_AWARE
    e4_matched.configuration_id = "E4_matched_E3_policy_predicted_suppliers"
    e4_matched.notes = (
        "POST-HOC: E4 scoring with E3 acceptance policy; suppliers frozen from E3"
    )

    e4x_matched = deepcopy(e3_cfg)
    e4x_matched.method = MatchingMethod.RELATIONSHIP_AWARE_ORACLE_SUPPLIER
    e4x_matched.configuration_id = "E4x_matched_E3_policy_oracle_suppliers"
    e4x_matched.notes = (
        "POST-HOC DIAGNOSTIC: oracle supplier context only; E3 acceptance policy; "
        "not a deployable method"
    )
    oracle_suppliers = ground_truth.oracle_supplier_predictions()

    results: list[dict[str, Any]] = []
    results.append(run_method("E3_original", sources, ground_truth, e3_cfg))
    results.append(run_method("E4_original", sources, ground_truth, e4_cfg))

    # Controlled predicted-context variant with frozen suppliers
    from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
    from supply_chain_kg.evaluation.metrics import (
        evaluate_downstream,
        evaluate_entity_resolution,
        evaluate_graph_reconstruction,
        metrics_to_dict,
    )
    import time
    from dataclasses import asdict

    def _run_frozen_suppliers(key: str, cfg: MatchingConfiguration, suppliers: dict) -> dict:
        t0 = time.perf_counter()
        bundle = resolve_entities(
            records,
            catalog,
            cfg,
            supplier_predictions=suppliers,
            freeze_supplier_predictions=True,
        )
        runtime = time.perf_counter() - t0
        reconstructed = reconstruct_canonical_dataset(sources, bundle)
        return {
            "method_key": key,
            "method": bundle.method.value,
            "configuration": cfg.model_dump(),
            "runtime_seconds": runtime,
            "entity_metrics": [
                metrics_to_dict(m)
                for m in evaluate_entity_resolution(bundle, ground_truth)
            ],
            "graph_metrics": [
                metrics_to_dict(m)
                for m in evaluate_graph_reconstruction(reconstructed, ground_truth)
            ],
            "downstream": metrics_to_dict(
                evaluate_downstream(reconstructed, ground_truth)
            ),
            "decisions": [d.model_dump() for d in bundle.decisions],
            "quarantined": [asdict(q) for q in reconstructed.quarantined],
            "incomplete_incidents": reconstructed.incomplete_incidents,
            "ownership_conflicts": [asdict(q) for q in reconstructed.ownership_conflicts],
            "lineage": [asdict(e) for e in reconstructed.lineage],
            "reconstructed_counts": {
                "suppliers": len(reconstructed.dataset.suppliers),
                "facilities": len(reconstructed.dataset.facilities),
                "items": len(reconstructed.dataset.items),
                "orders": len(reconstructed.dataset.orders),
                "incidents": len(reconstructed.dataset.incidents),
                "produces": len(reconstructed.dataset.produces),
                "affects": len(reconstructed.dataset.incident_facilities),
            },
            "_reconstructed": reconstructed,
            "_bundle": bundle,
            "post_hoc_diagnostic": True,
        }

    results.append(
        _run_frozen_suppliers("E4_matched_policy", e4_matched, fixed_suppliers)
    )
    results.append(
        _run_frozen_suppliers("E4x_oracle_supplier", e4x_matched, oracle_suppliers)
    )

    # Attribution between original E3 and original E4
    lookup = ground_truth.mapping_lookup()
    e3 = results[0]
    e4 = results[1]
    e3_map = {
        (d["source_system"], d["entity_type"], d["source_record_id"]): d
        for d in e3["decisions"]
        if d["entity_type"] == "facility"
    }
    attributions = []
    for d4 in e4["decisions"]:
        if d4["entity_type"] != "facility":
            continue
        key = (d4["source_system"], d4["entity_type"], d4["source_record_id"])
        d3 = e3_map.get(key)
        if not d3:
            continue
        true_id = lookup.get(key)
        if true_id is None:
            continue
        if (
            d3.get("accepted_canonical_id") == true_id
        ) == (d4.get("accepted_canonical_id") == true_id) and d3[
            "decision_status"
        ] == d4["decision_status"]:
            continue
        attributions.append(
            attribute_facility_delta(
                d3,
                d4,
                true_id=true_id,
                e3_min_margin=float(e3_cfg.min_margin),
                e4_min_margin=float(e4_cfg.min_margin),
            )
        )

    # Controlled: E3 vs E4_matched_policy (same acceptance, context on/off)
    controlled = []
    e4m = results[2]
    e3_fac = {
        (d["source_system"], d["entity_type"], d["source_record_id"]): d
        for d in e3["decisions"]
        if d["entity_type"] == "facility"
    }
    for d4 in e4m["decisions"]:
        if d4["entity_type"] != "facility":
            continue
        key = (d4["source_system"], d4["entity_type"], d4["source_record_id"])
        d3 = e3_fac.get(key)
        if not d3:
            continue
        true_id = lookup.get(key)
        if true_id is None:
            continue
        score_delta = (d4.get("top_candidate_score") or 0) - (
            d3.get("top_candidate_score") or 0
        )
        e3_ok = d3.get("accepted_canonical_id") == true_id
        e4_ok = d4.get("accepted_canonical_id") == true_id
        if e3_ok == e4_ok and abs(score_delta) < 1e-12:
            continue
        controlled.append(
            {
                "source_key": key,
                "true": true_id,
                "e3_status": d3["decision_status"],
                "e4_matched_status": d4["decision_status"],
                "e3_accepted": d3.get("accepted_canonical_id"),
                "e4_matched_accepted": d4.get("accepted_canonical_id"),
                "score_delta": score_delta,
                "effect": (
                    "context_improved"
                    if e4_ok and not e3_ok
                    else (
                        "context_degraded"
                        if e3_ok and not e4_ok
                        else "score_changed_same_correctness"
                    )
                ),
            }
        )

    persist_run(
        output_dir,
        partition="heldout_test_posthoc_context_ablation",
        results=results,
        configurations={
            "E3_original": e3_cfg,
            "E4_original": e4_cfg,
            "E4_matched_policy": e4_matched,
            "E4x_oracle_supplier": e4x_matched,
        },
        metadata={
            "label": DIAGNOSTIC_LABEL,
            "partition": "heldout_test",
            "seed": TEST_CONFIG.seed,
            "fixed_supplier_source": "E3_original_accepted_links",
            "methods": [r["method_key"] for r in results],
        },
        ground_truth=ground_truth,
    )
    _write_json(
        output_dir / "original_e3_e4_attribution.json",
        {
            "label": DIAGNOSTIC_LABEL,
            "deltas": attributions,
            "policy_only_count": sum(
                1 for a in attributions if a["attribution"] == "acceptance_policy"
            ),
            "context_score_change_count": sum(
                1
                for a in attributions
                if a["attribution"] == "supplier_context_score_change"
            ),
        },
    )
    _write_json(
        output_dir / "controlled_context_deltas.json",
        {"label": DIAGNOSTIC_LABEL, "deltas": controlled},
    )
    comparison = summarize_comparison(results)
    _write_json(output_dir / "comparison_summary.json", comparison)
    return results


def cmd_context_ablation(args) -> int:
    frozen_path = Path(args.frozen_config or (DEFAULT_OUTPUT / "frozen_configurations.json"))
    output_dir = Path(
        args.output or (DEFAULT_OUTPUT / "posthoc_context_ablation")
    )
    world = generate_world(TEST_CONFIG)
    frozen = _load_frozen(frozen_path)
    results = run_context_ablation(world.sources, world.ground_truth, frozen, output_dir)
    print(json.dumps({"label": DIAGNOSTIC_LABEL, "comparison": summarize_comparison(results)}, indent=2))
    return 0
