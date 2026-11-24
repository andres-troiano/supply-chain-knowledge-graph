"""Reproducible M2 benchmark entry point.

Supports dataset generation, development-only configuration selection,
held-out evaluation, and optional isolated Neo4j downstream checks.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.entity_resolution.models import MatchingConfiguration, MatchingMethod
from supply_chain_kg.entity_resolution.resolver import default_configurations, resolve_entities
from supply_chain_kg.evaluation.generator import (
    DEV_CONFIG,
    TEST_CONFIG,
    generate_world,
    write_generation_summary,
)
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth
from supply_chain_kg.evaluation.m1_fixture import (
    FIXTURE_ROOT,
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
    write_m1_fixture,
)
from supply_chain_kg.evaluation.metrics import (
    evaluate_downstream,
    evaluate_entity_resolution,
    evaluate_graph_reconstruction,
    metrics_to_dict,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.evaluation.threshold_selection import select_thresholds
from supply_chain_kg.integration.adapters import (
    assert_unique_source_ids,
    build_master_catalog,
    extract_matching_records,
    load_heterogeneous_sources,
)
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.integration.source_models import HeterogeneousSources


DEFAULT_OUTPUT = REPO_ROOT / "benchmark_output"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    # Flatten nested dicts lightly
    flat_rows = []
    fieldnames: list[str] = []
    for row in rows:
        flat: dict[str, Any] = {}
        for k, v in row.items():
            if isinstance(v, dict):
                flat[k] = json.dumps(v)
            else:
                flat[k] = v
        flat_rows.append(flat)
        for k in flat:
            if k not in fieldnames:
                fieldnames.append(k)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(flat_rows)


def fingerprint_graph(settings: Settings) -> dict[str, Any]:
    """Read-only fingerprint of a Neo4j graph (node/rel counts + sample ids)."""
    from supply_chain_kg.database import neo4j_session

    with neo4j_session(settings) as session:
        node_counts = {
            record["label"]: record["c"]
            for record in session.run(
                """
                MATCH (n)
                UNWIND labels(n) AS label
                RETURN label, count(*) AS c
                ORDER BY label
                """
            )
        }
        rel_counts = {
            record["type"]: record["c"]
            for record in session.run(
                """
                MATCH ()-[r]->()
                RETURN type(r) AS type, count(*) AS c
                ORDER BY type
                """
            )
        }
        sample = [
            record["id"]
            for record in session.run(
                """
                MATCH (n)
                WHERE n.id IS NOT NULL
                RETURN n.id AS id
                ORDER BY n.id
                LIMIT 25
                """
            )
        ]
    return {
        "uri": settings.neo4j_uri,
        "database": settings.neo4j_database,
        "node_counts": node_counts,
        "relationship_counts": rel_counts,
        "sample_ids": sample,
        "total_nodes": sum(node_counts.values()),
        "total_relationships": sum(rel_counts.values()),
    }


def run_method(
    method_key: str,
    sources: HeterogeneousSources,
    ground_truth: EvaluationGroundTruth,
    configuration: MatchingConfiguration,
    *,
    use_oracle: bool = False,
    oracle_supplier_ablation: bool = False,
) -> dict[str, Any]:
    assert_unique_source_ids(sources)
    catalog = build_master_catalog(sources.erp)
    records = extract_matching_records(sources)

    t0 = time.perf_counter()
    if use_oracle:
        bundle = resolve_with_oracle(records, ground_truth)
    else:
        supplier_preds = None
        if oracle_supplier_ablation:
            supplier_preds = ground_truth.oracle_supplier_predictions()
            configuration = configuration.model_copy(
                update={
                    "method": MatchingMethod.RELATIONSHIP_AWARE_ORACLE_SUPPLIER,
                    "configuration_id": configuration.configuration_id + "_oracle_supplier",
                }
            )
        bundle = resolve_entities(
            records, catalog, configuration, supplier_predictions=supplier_preds
        )
    er_runtime = time.perf_counter() - t0

    reconstructed = reconstruct_canonical_dataset(sources, bundle)
    entity_metrics = evaluate_entity_resolution(bundle, ground_truth)
    graph_metrics = evaluate_graph_reconstruction(reconstructed, ground_truth)
    downstream = evaluate_downstream(reconstructed, ground_truth)

    return {
        "method_key": method_key,
        "method": bundle.method.value,
        "configuration": configuration.model_dump(),
        "runtime_seconds": er_runtime,
        "entity_metrics": [metrics_to_dict(m) for m in entity_metrics],
        "graph_metrics": [metrics_to_dict(m) for m in graph_metrics],
        "downstream": metrics_to_dict(downstream),
        "decisions": [d.model_dump() for d in bundle.decisions],
        "quarantined": [asdict(q) for q in reconstructed.quarantined],
        "incomplete_incidents": reconstructed.incomplete_incidents,
        "ownership_conflicts": [asdict(q) for q in reconstructed.ownership_conflicts],
        "reconstructed_counts": {
            "suppliers": len(reconstructed.dataset.suppliers),
            "facilities": len(reconstructed.dataset.facilities),
            "items": len(reconstructed.dataset.items),
            "orders": len(reconstructed.dataset.orders),
            "incidents": len(reconstructed.dataset.incidents),
            "produces": len(reconstructed.dataset.produces),
            "affects": len(reconstructed.dataset.incident_facilities),
        },
        "_reconstructed": reconstructed,  # internal, stripped before persistence
        "_bundle": bundle,
    }


def summarize_comparison(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for result in results:
        overall_er = next(
            m for m in result["entity_metrics"] if m["entity_type"] == "overall"
        )
        graph_overall = next(m for m in result["graph_metrics"] if m["scope"] == "overall")
        graph_er = next(
            (m for m in result["graph_metrics"] if m["scope"] == "er_dependent"),
            graph_overall,
        )
        downstream = result["downstream"]
        rows.append(
            {
                "method": result["method_key"],
                "er_precision": overall_er["accepted_precision"],
                "er_recall": overall_er["accepted_recall"],
                "er_f1": overall_er["accepted_f1"],
                "coverage": overall_er["acceptance_coverage"],
                "graph_f1": graph_overall["f1"],
                "graph_er_dependent_f1": graph_er["f1"],
                "order_f1": downstream["micro_order_f1"],
                "customer_f1": downstream["micro_customer_f1"],
                "evidence_f1": downstream["micro_evidence_f1"],
                "single_source_f1": downstream["single_source_f1"],
                "incident_availability": downstream["incident_availability"],
                "runtime_seconds": result["runtime_seconds"],
            }
        )
    return rows


def analyze_errors(results: list[dict[str, Any]], ground_truth: EvaluationGroundTruth) -> dict:
    """Collect representative error-propagation examples from actual results."""
    lookup = ground_truth.mapping_lookup()
    examples: list[dict] = []

    for result in results:
        if result["method_key"] == "E0":
            continue
        decisions = result["decisions"]
        # Wrong acceptance
        for d in decisions:
            key = (d["source_system"], d["entity_type"], d["source_record_id"])
            true_id = lookup.get(key)
            if (
                d["decision_status"] == "accepted"
                and true_id is not None
                and d["accepted_canonical_id"] != true_id
            ):
                examples.append(
                    {
                        "type": "wrong_accepted_match",
                        "method": result["method_key"],
                        "source_key": key,
                        "predicted": d["accepted_canonical_id"],
                        "true": true_id,
                        "reason": d["decision_reason"],
                    }
                )
                break
        # Missed match
        for d in decisions:
            key = (d["source_system"], d["entity_type"], d["source_record_id"])
            true_id = lookup.get(key)
            if true_id is not None and d["decision_status"] != "accepted":
                examples.append(
                    {
                        "type": "missed_match",
                        "method": result["method_key"],
                        "source_key": key,
                        "true": true_id,
                        "status": d["decision_status"],
                        "reason": d["decision_reason"],
                    }
                )
                break
        # No-match false accept
        for d in decisions:
            key = (d["source_system"], d["entity_type"], d["source_record_id"])
            true_id = lookup.get(key)
            if true_id is None and d["decision_status"] == "accepted":
                examples.append(
                    {
                        "type": "no_match_false_accept",
                        "method": result["method_key"],
                        "source_key": key,
                        "predicted": d["accepted_canonical_id"],
                    }
                )
                break

    # E3 vs E4 facility differences
    e3 = next((r for r in results if r["method_key"] == "E3"), None)
    e4 = next((r for r in results if r["method_key"] == "E4"), None)
    rel_context_cases: list[dict] = []
    if e3 and e4:
        e3_map = {
            (d["source_system"], d["entity_type"], d["source_record_id"]): d
            for d in e3["decisions"]
            if d["entity_type"] == "facility"
        }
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
            e3_ok = d3.get("accepted_canonical_id") == true_id
            e4_ok = d4.get("accepted_canonical_id") == true_id
            if e3_ok != e4_ok:
                rel_context_cases.append(
                    {
                        "source_key": key,
                        "true": true_id,
                        "e3_accepted": d3.get("accepted_canonical_id"),
                        "e4_accepted": d4.get("accepted_canonical_id"),
                        "e3_status": d3["decision_status"],
                        "e4_status": d4["decision_status"],
                        "effect": "helped" if e4_ok and not e3_ok else "hurt",
                    }
                )

    return {
        "representative_errors": examples[:20],
        "relationship_context_deltas": rel_context_cases[:20],
        "notes": (
            "Examples are selected from actual benchmark decisions. "
            "Relationship-aware matching can help or hurt depending on "
            "upstream supplier resolution quality."
        ),
    }


def persist_run(
    output_dir: Path,
    *,
    partition: str,
    results: list[dict[str, Any]],
    configurations: dict[str, MatchingConfiguration],
    metadata: dict[str, Any],
    ground_truth: EvaluationGroundTruth,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    comparison = summarize_comparison(results)
    error_analysis = analyze_errors(results, ground_truth)

    _write_json(output_dir / "run_metadata.json", metadata)
    _write_json(
        output_dir / "matching_configurations.json",
        {k: v.model_dump() for k, v in configurations.items()},
    )
    _write_csv(output_dir / "comparison_summary.csv", comparison)
    _write_json(output_dir / "comparison_summary.json", comparison)
    _write_json(output_dir / "error_analysis.json", error_analysis)

    all_decisions = []
    all_entity = []
    all_graph = []
    all_downstream = []
    all_quarantine = []
    for result in results:
        for d in result["decisions"]:
            all_decisions.append({"method": result["method_key"], **d})
        for m in result["entity_metrics"]:
            all_entity.append({"method": result["method_key"], **m})
        for m in result["graph_metrics"]:
            all_graph.append({"method": result["method_key"], **m})
        ds = result["downstream"]
        all_downstream.append(
            {
                "method": result["method_key"],
                "micro_order_f1": ds["micro_order_f1"],
                "micro_customer_f1": ds["micro_customer_f1"],
                "micro_evidence_f1": ds["micro_evidence_f1"],
                "single_source_f1": ds["single_source_f1"],
                "incident_availability": ds["incident_availability"],
            }
        )
        for q in result["quarantined"]:
            all_quarantine.append({"method": result["method_key"], **q})

    _write_csv(output_dir / "resolution_decisions.csv", all_decisions)
    unresolved = [d for d in all_decisions if d["decision_status"] != "accepted"]
    _write_csv(output_dir / "unresolved_records.csv", unresolved)
    _write_csv(output_dir / "quarantined_relationships.csv", all_quarantine)
    _write_csv(output_dir / "entity_metrics.csv", all_entity)
    _write_csv(output_dir / "graph_metrics.csv", all_graph)
    _write_csv(output_dir / "downstream_metrics.csv", all_downstream)
    _write_json(
        output_dir / "full_results.json",
        [
            {k: v for k, v in r.items() if not k.startswith("_")}
            for r in results
        ],
    )


def select_and_freeze_configs(
    sources: HeterogeneousSources,
    ground_truth: EvaluationGroundTruth,
) -> dict[str, MatchingConfiguration]:
    catalog = build_master_catalog(sources.erp)
    records = extract_matching_records(sources)
    bases = default_configurations()
    frozen: dict[str, MatchingConfiguration] = {
        "E1": bases["E1"],
    }
    for key in ["E2", "E3", "E4"]:
        selection = select_thresholds(records, catalog, ground_truth, bases[key])
        frozen[key] = selection.configuration
        _write_json(
            DEFAULT_OUTPUT / "dev_selection" / f"{key}_sweep.json",
            {
                "selected": selection.configuration.model_dump(),
                "precision": selection.precision,
                "recall": selection.recall,
                "f1": selection.f1,
                "met_precision_target": selection.met_precision_target,
                "sweep": selection.sweep,
            },
        )
    return frozen


def run_partition_benchmark(
    partition: str,
    sources: HeterogeneousSources,
    ground_truth: EvaluationGroundTruth,
    configurations: dict[str, MatchingConfiguration],
    output_dir: Path,
    *,
    metadata_extra: dict | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # E0 oracle
    results.append(
        run_method(
            "E0",
            sources,
            ground_truth,
            configurations.get(
                "E0",
                MatchingConfiguration(
                    configuration_id="E0_oracle_v1",
                    method=MatchingMethod.ORACLE,
                ),
            ),
            use_oracle=True,
        )
    )
    for key in ["E1", "E2", "E3", "E4"]:
        results.append(
            run_method(key, sources, ground_truth, configurations[key])
        )

    metadata = {
        "partition": partition,
        "methods": [r["method_key"] for r in results],
        **(metadata_extra or {}),
    }
    persist_run(
        output_dir,
        partition=partition,
        results=results,
        configurations=configurations,
        metadata=metadata,
        ground_truth=ground_truth,
    )
    return results


def run_live_neo4j_evaluation(
    results: list[dict[str, Any]],
    ground_truth: EvaluationGroundTruth,
    output_dir: Path,
) -> dict[str, Any]:
    """Sequentially load each reconstructed dataset into the isolated test Neo4j."""
    from supply_chain_kg.database import create_driver, ensure_constraints
    from supply_chain_kg.ingestion import ingest_dataset
    from supply_chain_kg import queries
    from supply_chain_kg.safety import (
        assert_approved_test_settings,
        assert_docker_test_identity,
        clear_test_graph,
    )
    from supply_chain_kg.evaluation.reference_graph import (
        customer_exposure,
        evidence_from_query_row,
        evidence_path_key,
        pending_order_exposure,
    )

    test_settings = Settings(
        NEO4J_URI="bolt://127.0.0.1:7688",
        NEO4J_USER="neo4j",
        NEO4J_PASSWORD="changeme-test-password",
        NEO4J_DATABASE="neo4j",
    )
    dev_settings = Settings()

    assert_approved_test_settings(test_settings)
    assert_docker_test_identity()

    pre_dev = fingerprint_graph(dev_settings)
    live_rows: list[dict[str, Any]] = []

    driver = create_driver(test_settings)
    try:
        for result in results:
            reconstructed = result["_reconstructed"]
            with driver.session(database=test_settings.neo4j_database) as session:
                clear_test_graph(session, test_settings, require_docker_identity=True)
                ensure_constraints(session)
                ingest_dataset(session, reconstructed.dataset)

                # Verify no stale leftovers by recounting against dataset
                counts = session.run(
                    "MATCH (n) RETURN count(n) AS nodes"
                ).single()
                rels = session.run(
                    "MATCH ()-[r]->() RETURN count(r) AS rels"
                ).single()
                expected_nodes = (
                    len(reconstructed.dataset.suppliers)
                    + len(reconstructed.dataset.facilities)
                    + len(reconstructed.dataset.items)
                    + len(reconstructed.dataset.customers)
                    + len(reconstructed.dataset.orders)
                    + len(reconstructed.dataset.incidents)
                )
                expected_rels = (
                    len(reconstructed.dataset.facilities)  # OPERATES
                    + len(reconstructed.dataset.produces)
                    + len(reconstructed.dataset.used_in)
                    + len(reconstructed.dataset.orders)  # PLACES
                    + len(reconstructed.dataset.order_items)
                    + len(reconstructed.dataset.incident_facilities)
                )
                # Spot-check Q4/Q5 against independent reference for available incidents
                incident_checks = []
                for incident in ground_truth.reference_dataset.incidents[:5]:
                    q4 = queries.order_exposure(session, incident.id)
                    ref_orders = set(
                        pending_order_exposure(reconstructed.dataset, incident.id)
                    )
                    pred_orders = {o["order_id"] for o in q4.get("orders", [])}
                    q5 = queries.customer_exposure(session, incident.id)
                    ref_customers, ref_paths = customer_exposure(
                        reconstructed.dataset, incident.id
                    )
                    pred_customers = set(q5.get("unique_customer_ids", []))
                    pred_paths = {
                        evidence_path_key(evidence_from_query_row(p))
                        for p in q5.get("evidence_paths", [])
                    }
                    ref_path_keys = {evidence_path_key(p) for p in ref_paths}
                    incident_checks.append(
                        {
                            "incident_id": incident.id,
                            "found_in_graph": q4.get("found"),
                            "orders_match_python_ref": pred_orders == ref_orders,
                            "customers_match_python_ref": pred_customers
                            == set(ref_customers),
                            "evidence_match_python_ref": pred_paths == ref_path_keys,
                        }
                    )

                live_rows.append(
                    {
                        "method": result["method_key"],
                        "graph_nodes": counts["nodes"] if counts else None,
                        "graph_relationships": rels["rels"] if rels else None,
                        "expected_nodes": expected_nodes,
                        "expected_relationships": expected_rels,
                        "nodes_match": counts and counts["nodes"] == expected_nodes,
                        "incident_checks": incident_checks,
                    }
                )
    finally:
        driver.close()

    post_dev = fingerprint_graph(dev_settings)
    report = {
        "pre_development_fingerprint": pre_dev,
        "post_development_fingerprint": post_dev,
        "development_unchanged": pre_dev == post_dev,
        "live_method_runs": live_rows,
    }
    _write_json(output_dir / "live_neo4j_evaluation.json", report)
    return report


def cmd_write_fixture(_: argparse.Namespace) -> int:
    path = write_m1_fixture()
    print(json.dumps({"fixture_root": str(path)}, indent=2))
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    out = Path(args.output) if args.output else REPO_ROOT / "data" / "generated"
    worlds = {
        "development": generate_world(DEV_CONFIG),
        "heldout_test": generate_world(TEST_CONFIG),
    }
    for name, world in worlds.items():
        write_generation_summary(world, out / name / "metadata.json")
        # Persist ground-truth mappings separately (evaluation-only)
        _write_json(
            out / name / "ground_truth_mappings.json",
            [m.model_dump() for m in world.ground_truth.identity_mappings],
        )
        _write_json(out / name / "metadata.json", world.metadata)
    print(
        json.dumps(
            {name: world.metadata["counts"] for name, world in worlds.items()},
            indent=2,
        )
    )
    return 0


def cmd_select(args: argparse.Namespace) -> int:
    world = generate_world(DEV_CONFIG)
    frozen = select_and_freeze_configs(world.sources, world.ground_truth)
    out = Path(args.output) if args.output else DEFAULT_OUTPUT / "frozen_configurations.json"
    _write_json(out, {k: v.model_dump() for k, v in frozen.items()})
    print(json.dumps({k: v.configuration_id for k, v in frozen.items()}, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    output_dir = Path(args.output) if args.output else DEFAULT_OUTPUT / args.partition

    if args.partition == "m1_fixture":
        if args.from_files:
            sources = load_heterogeneous_sources(FIXTURE_ROOT)
        else:
            sources = build_m1_heterogeneous_sources()
            write_m1_fixture(FIXTURE_ROOT)
        ground_truth = build_m1_ground_truth()
        metadata_extra = {"fixture": "m1_derived"}
        # Use defaults / optional frozen file; fixture is for correctness not tuning
        configurations = default_configurations()
    else:
        config = DEV_CONFIG if args.partition == "development" else TEST_CONFIG
        world = generate_world(config)
        sources = world.sources
        ground_truth = world.ground_truth
        metadata_extra = world.metadata
        if args.frozen_config:
            raw = json.loads(Path(args.frozen_config).read_text(encoding="utf-8"))
            configurations = {
                k: MatchingConfiguration.model_validate(v) for k, v in raw.items()
            }
        elif args.partition == "development":
            configurations = select_and_freeze_configs(sources, ground_truth)
            _write_json(
                DEFAULT_OUTPUT / "frozen_configurations.json",
                {k: v.model_dump() for k, v in configurations.items()},
            )
        else:
            frozen_path = Path(args.frozen_config) if args.frozen_config else (
                DEFAULT_OUTPUT / "frozen_configurations.json"
            )
            if not frozen_path.exists():
                raise SystemExit(
                    f"Frozen configurations required for held-out run: {frozen_path}. "
                    "Run: supply-chain-kg benchmark select"
                )
            raw = json.loads(frozen_path.read_text(encoding="utf-8"))
            configurations = {
                k: MatchingConfiguration.model_validate(v) for k, v in raw.items()
            }

    results = run_partition_benchmark(
        args.partition,
        sources,
        ground_truth,
        configurations,
        output_dir,
        metadata_extra=metadata_extra,
    )
    comparison = summarize_comparison(results)
    print(json.dumps(comparison, indent=2))

    if args.live_neo4j:
        report = run_live_neo4j_evaluation(results, ground_truth, output_dir)
        print(
            json.dumps(
                {
                    "development_unchanged": report["development_unchanged"],
                    "methods_evaluated": len(report["live_method_runs"]),
                },
                indent=2,
            )
        )
    return 0


def build_benchmark_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="supply-chain-kg-benchmark",
        description="M2 entity resolution and graph reconstruction benchmark",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("write-fixture", help="Materialize M1-derived heterogeneous CSVs")
    g = sub.add_parser("generate", help="Generate development and held-out worlds")
    g.add_argument("--output", default=None)

    s = sub.add_parser("select", help="Select matching thresholds on development data")
    s.add_argument("--output", default=None)

    r = sub.add_parser("run", help="Run benchmark for a partition")
    r.add_argument(
        "--partition",
        choices=["m1_fixture", "development", "heldout_test"],
        required=True,
    )
    r.add_argument("--output", default=None)
    r.add_argument("--frozen-config", default=None)
    r.add_argument("--from-files", action="store_true")
    r.add_argument(
        "--live-neo4j",
        action="store_true",
        help="Sequentially evaluate reconstructed graphs on isolated Neo4j test DB",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_benchmark_parser()
    args = parser.parse_args(argv)
    if args.command == "write-fixture":
        return cmd_write_fixture(args)
    if args.command == "generate":
        return cmd_generate(args)
    if args.command == "select":
        return cmd_select(args)
    if args.command == "run":
        return cmd_run(args)
    parser.error(f"Unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
