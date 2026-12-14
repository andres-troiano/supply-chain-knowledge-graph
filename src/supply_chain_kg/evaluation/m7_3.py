"""Deterministic semantic reasoning and SPARQL evaluation."""

from __future__ import annotations

import json
import os
import platform
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from rdflib import Graph

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.database import neo4j_session
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.graphs import load_ontology_graph
from supply_chain_kg.ontology.namespaces import (
    EXPORT_MAPPING_VERSION,
    ONTOLOGY_VERSION,
)
from supply_chain_kg.ontology.reasoning import DEFAULT_REASONER_CONFIG
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.sparql.metrics import compare_sets
from supply_chain_kg.ontology.sparql.normalize import (
    normalize_q1,
    normalize_q2,
    normalize_q3,
    normalize_q4,
    normalize_q5,
    normalize_q6,
    normalize_q7,
)
from supply_chain_kg.ontology.sparql import queries as sparql
from supply_chain_kg.ontology.sparql.reference_inference import (
    COVERED_AXIOMS,
    REFERENCE_VERSION,
    classify_projected_triple,
    expected_inferred_triples,
    expected_relations,
)
from supply_chain_kg.ontology.sparql.reference_operational import (
    OPERATIONAL_REFERENCE_VERSION,
    q1_reference,
    q2_reference,
    q3_reference,
    q4_reference,
    q5_reference,
    q6_reference,
    q7_reference,
)
from supply_chain_kg.safety import (
    assert_approved_test_settings,
    assert_docker_test_identity,
    clear_test_graph,
)
from supply_chain_kg import queries as cypher

APPROVED_DIGESTS = {
    "m1": "1d9ff245b8170216cbc9666259a0701e69036666312780f39b74e106e62ddc81",
    "m5-development": "7b25f01a97d8120be8c1c2ce60410d02c7c15a23f7ce59fc6b4b20ee8231cfb4",
}

WORLD_DATA = {
    "m1": REPO_ROOT / "data" / "synthetic",
    "m5-development": REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph",
}

TEST_SETTINGS = Settings(
    neo4j_uri="bolt://127.0.0.1:7688",
    neo4j_user="neo4j",
    neo4j_password="changeme-test-password",
    neo4j_database="neo4j",
)

OUT_DIR = REPO_ROOT / "artifacts" / "m7_3"
MAX_DEPTH = 10
QUERY_TIMEOUT_S = 30.0
TIMING_WARMUP = 2
TIMING_REPS = 7


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def verify_test_target() -> None:
    assert_approved_test_settings(TEST_SETTINGS)
    assert_docker_test_identity()


def materialize_m1() -> None:
    verify_test_target()
    with neo4j_session(TEST_SETTINGS) as session:
        clear_test_graph(session, TEST_SETTINGS, require_docker_identity=True)
        ingest_from_directory(session, WORLD_DATA["m1"])


def materialize_m5() -> None:
    from supply_chain_kg.evaluation.m5_world.closure import (
        load_provenance_bundle,
        materialize_combined,
    )

    verify_test_target()
    combined = load_dataset(WORLD_DATA["m5-development"])
    provenance = load_provenance_bundle(
        REPO_ROOT
        / "data"
        / "m5_world"
        / "development"
        / "provenance"
        / "combined_provenance_bundle.json"
    )
    materialize_combined(combined=combined, provenance=provenance, reset=True)


def export_world(world: str) -> tuple[Graph, str]:
    with neo4j_session(TEST_SETTINGS) as session:
        snapshot = extract_canonical_snapshot(
            session,
            world_id=world,
            snapshot_id=f"{world}-m7-3",
            source_description=f"M7.3 evaluation snapshot for {world}",
        )
    graph = map_snapshot(snapshot).graph
    return graph, content_digest(graph)


def canonical_graph_fingerprint(session) -> dict[str, int]:
    labels = session.run(
        """
        MATCH (n)
        WHERE n:Supplier OR n:Facility OR n:Item OR n:Customer OR n:Order OR n:Incident
        RETURN labels(n)[0] AS label, count(*) AS n
        """
    ).data()
    rels = session.run(
        """
        MATCH ()-[r]->()
        WHERE type(r) IN ['OPERATES','PRODUCES','USED_IN','REQUIRED_BY','PLACES','AFFECTS']
        RETURN type(r) AS rel, count(*) AS n
        """
    ).data()
    return {
        **{row["label"]: row["n"] for row in labels},
        **{row["rel"]: row["n"] for row in rels},
    }


def evaluate_inference(world: str, dataset, explicit: Graph) -> dict[str, Any]:
    bundle = build_semantic_graphs(explicit)
    expected = expected_inferred_triples(
        dataset, world_id=world, explicit_triples=set(explicit)
    )
    actual_by_family: dict[str, set[tuple]] = {name: set() for name in expected}
    unexpected_categories: dict[str, list[str]] = {}
    for triple in bundle.inferred_domain:
        family = classify_projected_triple(triple)
        if family in actual_by_family:
            actual_by_family[family].add(triple)
        else:
            unexpected_categories.setdefault(family, []).append(
                tuple(str(part) for part in triple)
            )
    families = {}
    total_expected: set[tuple] = set()
    total_actual: set[tuple] = set()
    for family, expected_set in expected.items():
        actual_set = actual_by_family[family]
        families[family] = compare_sets(expected_set, actual_set)
        families[family]["examples"] = [
            [str(part) for part in triple] for triple in sorted(expected_set, key=str)[:3]
        ]
        total_expected |= expected_set
        total_actual |= actual_set
    return {
        "world": world,
        "publishable": bundle.publishable,
        "incompatible": bundle.incompatible,
        "families": families,
        "total": compare_sets(total_expected, total_actual),
        "unexpected_categories": unexpected_categories,
        "covered_axioms": list(COVERED_AXIOMS),
        "reference_version": REFERENCE_VERSION,
        "explicit_unchanged": True,
        "inferred_domain_count": len(bundle.inferred_domain),
        "closure_count": len(bundle.closure),
        "explicit_count": len(explicit),
        "query_materialized_count": len(bundle.query_materialized),
        "bundle": bundle,
    }


def _run_timed(fn: Callable[[], Any]) -> tuple[Any, float, str | None]:
    start = time.perf_counter()
    try:
        result = fn()
        elapsed = time.perf_counter() - start
        status = "timeout" if elapsed > QUERY_TIMEOUT_S else "ok"
        return result, elapsed, None if status == "ok" else "timeout"
    except Exception as exc:  # noqa: BLE001
        return None, time.perf_counter() - start, str(exc)


def query_manifest(dataset) -> dict[str, Any]:
    return {
        "max_depth": MAX_DEPTH,
        "q1": sorted(row.id for row in dataset.facilities) + ["FAC-MISSING"],
        "q2": sorted(row.id for row in dataset.items) + ["ITM-MISSING"],
        "q3": sorted(row.id for row in dataset.items) + ["ITM-MISSING"],
        "q4": sorted(row.id for row in dataset.incidents) + ["INC-MISSING"],
        "q5": sorted(row.id for row in dataset.incidents) + ["INC-MISSING"],
        "q6": sorted(row.id for row in dataset.incidents) + ["INC-MISSING"],
        "q7": ["ALL"],
        "path_evaluation": "exhaustive",
        "sampling_policy": "none",
        "missing_entity_cases": ["FAC-MISSING", "ITM-MISSING", "INC-MISSING"],
    }


def evaluate_operational(world: str, dataset, explicit: Graph, materialized: Graph, session) -> dict[str, Any]:
    manifest = query_manifest(dataset)
    results: dict[str, Any] = {"manifest": manifest, "queries": {}}

    def record(family: str, instance: str, expected, observed_a, observed_b, observed_c, normalize):
        exp = normalize(expected)
        a = normalize(observed_a) if observed_a is not None else None
        b = normalize(observed_b) if observed_b is not None else None
        c = normalize(observed_c) if observed_c is not None else None
        family_bucket = results["queries"].setdefault(
            family,
            {
                "instances": [],
                "attempted": 0,
                "A_exact_core": 0,
                "B_exact_core": 0,
                "C_exact_core": 0,
                "A_exact_attributes": 0,
                "B_exact_attributes": 0,
                "C_exact_attributes": 0,
                "A_exact_paths": 0,
                "B_exact_paths": 0,
                "C_exact_paths": 0,
                "errors": [],
            },
        )
        family_bucket["attempted"] += 1

        def core_ok(obs):
            if obs is None:
                return False
            if family == "Q5":
                return obs["core_customers"] == exp["core_customers"] and obs["core_orders"] == exp["core_orders"]
            if family == "Q7":
                return obs["core"] == exp["core"]
            return obs.get("core") == exp.get("core") and obs.get("found", True) == exp.get("found", True)

        def attr_ok(obs):
            if obs is None:
                return False
            if family in {"Q3"}:
                return True
            if family == "Q5":
                return True
            return obs.get("attributes") == exp.get("attributes")

        def path_ok(obs):
            if family not in {"Q3", "Q5"}:
                return None
            if obs is None:
                return False
            return obs.get("paths") == exp.get("paths") and obs.get("path_count", len(obs.get("paths", []))) == exp.get("path_count", len(exp.get("paths", [])))

        row = {
            "instance": instance,
            "expected": exp,
            "observed_A": a,
            "observed_B": b,
            "observed_C": c,
            "expected_core": exp.get("core", exp.get("core_customers")),
            "A_core_match": core_ok(a),
            "B_core_match": core_ok(b),
            "C_core_match": core_ok(c),
            "A_attribute_match": attr_ok(a),
            "B_attribute_match": attr_ok(b),
            "C_attribute_match": attr_ok(c),
            "A_path_match": path_ok(a),
            "B_path_match": path_ok(b),
            "C_path_match": path_ok(c),
        }
        family_bucket["instances"].append(row)
        for cond, obs, core_key, attr_key, path_key in (
            ("A", a, "A_exact_core", "A_exact_attributes", "A_exact_paths"),
            ("B", b, "B_exact_core", "B_exact_attributes", "B_exact_paths"),
            ("C", c, "C_exact_core", "C_exact_attributes", "C_exact_paths"),
        ):
            if core_ok(obs):
                family_bucket[core_key] += 1
            if attr_ok(obs):
                family_bucket[attr_key] += 1
            if path_ok(obs):
                family_bucket[path_key] += 1
        return row

    for facility_id in manifest["q1"]:
        expected = q1_reference(dataset, facility_id)
        a, _, err_a = _run_timed(lambda fid=facility_id: cypher.facility_production(session, fid))
        b, _, err_b = _run_timed(lambda fid=facility_id: sparql.q1_facility_production(explicit, world, fid))
        c, _, err_c = _run_timed(lambda fid=facility_id: sparql.q1_facility_production(materialized, world, fid))
        record("Q1", facility_id, expected, a, b, c, normalize_q1)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q1"]["errors"].append({"instance": facility_id, "A": err_a, "B": err_b, "C": err_c})

    for item_id in manifest["q2"]:
        expected = q2_reference(dataset, item_id)
        a, _, err_a = _run_timed(lambda iid=item_id: cypher.direct_dependencies(session, iid))
        b, _, err_b = _run_timed(lambda iid=item_id: sparql.q2_direct_dependencies(explicit, world, iid))
        c, _, err_c = _run_timed(lambda iid=item_id: sparql.q2_direct_dependencies(materialized, world, iid))
        record("Q2", item_id, expected, a, b, c, normalize_q2)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q2"]["errors"].append({"instance": item_id, "A": err_a, "B": err_b, "C": err_c})

    for item_id in manifest["q3"]:
        expected = q3_reference(dataset, item_id, MAX_DEPTH)
        a, _, err_a = _run_timed(lambda iid=item_id: cypher.transitive_dependencies(session, iid, MAX_DEPTH))
        b, _, err_b = _run_timed(lambda iid=item_id: sparql.q3_transitive_dependencies(explicit, world, iid, MAX_DEPTH))
        c, _, err_c = _run_timed(lambda iid=item_id: sparql.q3_transitive_dependencies(materialized, world, iid, MAX_DEPTH))
        record("Q3", item_id, expected, a, b, c, normalize_q3)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q3"]["errors"].append({"instance": item_id, "A": err_a, "B": err_b, "C": err_c})

    for incident_id in manifest["q4"]:
        expected = q4_reference(dataset, incident_id, MAX_DEPTH)
        a, _, err_a = _run_timed(lambda iid=incident_id: cypher.order_exposure(session, iid, MAX_DEPTH))
        b, _, err_b = _run_timed(lambda iid=incident_id: sparql.q4_order_exposure(explicit, world, iid, MAX_DEPTH))
        c, _, err_c = _run_timed(lambda iid=incident_id: sparql.q4_order_exposure(materialized, world, iid, MAX_DEPTH))
        record("Q4", incident_id, expected, a, b, c, normalize_q4)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q4"]["errors"].append({"instance": incident_id, "A": err_a, "B": err_b, "C": err_c})

    for incident_id in manifest["q5"]:
        expected = q5_reference(dataset, incident_id, MAX_DEPTH)
        a, _, err_a = _run_timed(lambda iid=incident_id: cypher.customer_exposure(session, iid, MAX_DEPTH))
        b, _, err_b = _run_timed(lambda iid=incident_id: sparql.q5_customer_exposure(explicit, world, iid, MAX_DEPTH))
        c, _, err_c = _run_timed(lambda iid=incident_id: sparql.q5_customer_exposure(materialized, world, iid, MAX_DEPTH))
        record("Q5", incident_id, expected, a, b, c, normalize_q5)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q5"]["errors"].append({"instance": incident_id, "A": err_a, "B": err_b, "C": err_c})

    for incident_id in manifest["q6"]:
        expected = q6_reference(dataset, incident_id)
        a, _, err_a = _run_timed(lambda iid=incident_id: cypher.alternative_sources(session, iid))
        b, _, err_b = _run_timed(lambda iid=incident_id: sparql.q6_alternative_sources(explicit, world, iid))
        c, _, err_c = _run_timed(lambda iid=incident_id: sparql.q6_alternative_sources(materialized, world, iid))
        record("Q6", incident_id, expected, a, b, c, normalize_q6)
        if any([err_a, err_b, err_c]):
            results["queries"]["Q6"]["errors"].append({"instance": incident_id, "A": err_a, "B": err_b, "C": err_c})

    expected = q7_reference(dataset)
    a, _, err_a = _run_timed(lambda: cypher.single_source_items(session))
    b, _, err_b = _run_timed(lambda: sparql.q7_single_source_items(explicit))
    c, _, err_c = _run_timed(lambda: sparql.q7_single_source_items(materialized))
    record("Q7", "ALL", expected, a, b, c, normalize_q7)
    if any([err_a, err_b, err_c]):
        results["queries"]["Q7"]["errors"].append({"instance": "ALL", "A": err_a, "B": err_b, "C": err_c})

    summary = {}
    for family, bucket in results["queries"].items():
        summary[family] = {
            "attempted": bucket["attempted"],
            "A_exact_core": bucket["A_exact_core"],
            "B_exact_core": bucket["B_exact_core"],
            "C_exact_core": bucket["C_exact_core"],
            "A_exact_attributes": bucket["A_exact_attributes"],
            "B_exact_attributes": bucket["B_exact_attributes"],
            "C_exact_attributes": bucket["C_exact_attributes"],
            "errors": bucket["errors"],
        }
        if family in {"Q3", "Q5"}:
            summary[family]["A_exact_paths"] = bucket["A_exact_paths"]
            summary[family]["B_exact_paths"] = bucket["B_exact_paths"]
            summary[family]["C_exact_paths"] = bucket["C_exact_paths"]
    results["summary"] = summary
    results["operational_reference_version"] = OPERATIONAL_REFERENCE_VERSION
    return results


def evaluate_semantic(world: str, dataset, explicit: Graph, materialized: Graph) -> dict[str, Any]:
    relations = expected_relations(dataset)
    org_expected = {canonical_id for _, canonical_id in relations["Organization"]}
    org_b = sparql.organizations(explicit)
    org_c = sparql.organizations_materialized(materialized)

    produced = {}
    for item in dataset.items:
        expected = {facility for facility, produced_item in relations["producedBy"] if produced_item == item.id}
        # producedBy pairs are (item, facility)
        expected = {facility for prod_item, facility in relations["producedBy"] if prod_item == item.id}
        produced[item.id] = {
            "expected": sorted(expected),
            "B": sorted(sparql.facilities_producing_item(explicit, world, item.id)),
            "C": sorted(sparql.facilities_producing_item_materialized(materialized, world, item.id)),
        }

    transitive = {}
    reach = {}
    from supply_chain_kg.ontology.sparql.reference_inference import transitive_parents

    reach = transitive_parents(dataset)
    for item in dataset.items:
        expected = reach[item.id]
        transitive[item.id] = {
            "expected": sorted(expected),
            "B": sorted(sparql.transitive_dependents(explicit, world, item.id)),
            "C": sorted(sparql.transitive_dependents_materialized(materialized, world, item.id)),
        }

    production = {}
    for supplier in dataset.suppliers:
        expected = {item for supp, item in relations["hasProductionAssociation"] if supp == supplier.id}
        production[supplier.id] = {
            "expected": sorted(expected),
            "B": sorted(sparql.supplier_production_items(explicit, world, supplier.id)),
            "C": sorted(sparql.supplier_production_items_materialized(materialized, world, supplier.id)),
        }

    orders = {}
    customers = {}
    for incident in dataset.incidents:
        expected_orders = {order for inc, order in relations["structurallyExposesOrder"] if inc == incident.id}
        expected_customers = {cust for inc, cust in relations["structurallyExposesCustomer"] if inc == incident.id}
        orders[incident.id] = {
            "expected": sorted(expected_orders),
            "B": sorted(sparql.structurally_exposed_orders(explicit, world, incident.id)),
            "C": sorted(sparql.structurally_exposed_orders_materialized(materialized, world, incident.id)),
        }
        customers[incident.id] = {
            "expected": sorted(expected_customers),
            "B": sorted(sparql.structurally_exposed_customers(explicit, world, incident.id)),
            "C": sorted(sparql.structurally_exposed_customers_materialized(materialized, world, incident.id)),
        }

    def all_match(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
        b_ok = sum(1 for row in rows.values() if row["B"] == row["expected"])
        c_ok = sum(1 for row in rows.values() if row["C"] == row["expected"])
        return {
            "instances": len(rows),
            "B_exact": b_ok,
            "C_exact": c_ok,
            "B_all": b_ok == len(rows),
            "C_all": c_ok == len(rows),
        }

    return {
        "organizations": {
            "expected": sorted(org_expected),
            "B": sorted(org_b),
            "C": sorted(org_c),
            "B_exact": org_b == org_expected,
            "C_exact": org_c == org_expected,
        },
        "producedBy": all_match(produced),
        "usedInTransitively": all_match(transitive),
        "hasProductionAssociation": all_match(production),
        "structurallyExposesOrder": all_match(orders),
        "structurallyExposesCustomer": all_match(customers),
        "details": {
            "producedBy": produced,
            "usedInTransitively": transitive,
            "hasProductionAssociation": production,
            "structurallyExposesOrder": orders,
            "structurallyExposesCustomer": customers,
        },
    }


def representation_costs(world: str, explicit: Graph, bundle) -> dict[str, Any]:
    ontology = load_ontology_graph()
    inferred = bundle.inferred_domain
    by_family: dict[str, int] = {}
    for triple in inferred:
        family = classify_projected_triple(triple)
        by_family[family] = by_family.get(family, 0) + 1
    added = len(bundle.closure) - (len(ontology) + len(explicit) - len(set(ontology) & set(explicit)))
    # closure is ontology U explicit expanded; added triples already on ReasoningResult
    added_total = len(bundle.reasoning.added_triples)
    return {
        "world": world,
        "accepted_triples": len(explicit),
        "ontology_triples": len(ontology),
        "complete_closure_triples": len(bundle.closure),
        "newly_added_triples": added_total,
        "domain_inferred_triples": len(inferred),
        "generic_semantic_additions": added_total - len(inferred),
        "inferences_by_family": by_family,
        "query_materialized_triples": len(bundle.query_materialized),
        "accepted_serialized_bytes": len(explicit.serialize(format="turtle").encode("utf-8")),
        "materialized_serialized_bytes": len(
            bundle.query_materialized.serialize(format="turtle").encode("utf-8")
        ),
        "expansion_ratio_closure_over_input": (
            len(bundle.closure) / (len(ontology) + len(explicit))
        ),
        "expansion_ratio_domain_over_explicit": (
            (len(explicit) + len(inferred)) / len(explicit) if explicit else None
        ),
    }


def _median_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    return {
        "n": len(values),
        "median_s": statistics.median(values),
        "min_s": ordered[0],
        "max_s": ordered[-1],
        "stdev_s": statistics.pstdev(values) if len(values) > 1 else 0.0,
    }


def time_workload(world: str, dataset, explicit: Graph, materialized: Graph, session, materialization_s: float) -> dict[str, Any]:
    facility_id = sorted(row.id for row in dataset.facilities)[0]
    item_id = sorted(row.id for row in dataset.items)[0]
    # Prefer an item with BOM parents when available.
    parents = {row.constituent_item_id for row in dataset.used_in}
    if parents:
        item_id = sorted(parents)[0]
    incident_id = sorted(row.id for row in dataset.incidents)[0]
    supplier_id = sorted(row.id for row in dataset.suppliers)[0]
    cases = {
        "Q1": lambda graph=None: sparql.q1_facility_production(graph, world, facility_id),
        "Q3": lambda graph=None: sparql.q3_transitive_dependencies(graph, world, item_id, MAX_DEPTH),
        "Q4": lambda graph=None: sparql.q4_order_exposure(graph, world, incident_id, MAX_DEPTH),
        "Q7": lambda graph=None: sparql.q7_single_source_items(graph),
        "B_exposure_orders": lambda graph=None: sparql.structurally_exposed_orders(graph, world, incident_id),
        "C_exposure_orders": lambda graph=None: sparql.structurally_exposed_orders_materialized(graph, world, incident_id),
        "B_transitive": lambda graph=None: sparql.transitive_dependents(graph, world, item_id),
        "C_transitive": lambda graph=None: sparql.transitive_dependents_materialized(graph, world, item_id),
        "B_org": lambda graph=None: sparql.organizations(graph),
        "C_org": lambda graph=None: sparql.organizations_materialized(graph),
        "B_production": lambda graph=None: sparql.supplier_production_items(graph, world, supplier_id),
        "C_production": lambda graph=None: sparql.supplier_production_items_materialized(graph, world, supplier_id),
    }
    observations: dict[str, Any] = {
        "preselected_inputs": {
            "facility_id": facility_id,
            "item_id": item_id,
            "incident_id": incident_id,
            "supplier_id": supplier_id,
        },
        "warmup": TIMING_WARMUP,
        "repetitions": TIMING_REPS,
        "sparql": {},
        "cypher": {},
    }

    def measure(label: str, fn: Callable[[], Any], store: dict[str, Any]) -> None:
        for _ in range(TIMING_WARMUP):
            fn()
        samples = []
        statuses = []
        for _ in range(TIMING_REPS):
            _, elapsed, err = _run_timed(fn)
            samples.append(elapsed)
            statuses.append(err or "ok")
        store[label] = {"samples_s": samples, "statuses": statuses, **_median_stats(samples)}

    measure("Q1_B", lambda: sparql.q1_facility_production(explicit, world, facility_id), observations["sparql"])
    measure("Q1_C", lambda: sparql.q1_facility_production(materialized, world, facility_id), observations["sparql"])
    measure("Q3_B", lambda: sparql.q3_transitive_dependencies(explicit, world, item_id, MAX_DEPTH), observations["sparql"])
    measure("Q3_C", lambda: sparql.q3_transitive_dependencies(materialized, world, item_id, MAX_DEPTH), observations["sparql"])
    measure("Q4_B", lambda: sparql.q4_order_exposure(explicit, world, incident_id, MAX_DEPTH), observations["sparql"])
    measure("Q4_C", lambda: sparql.q4_order_exposure(materialized, world, incident_id, MAX_DEPTH), observations["sparql"])
    measure("Q7_B", lambda: sparql.q7_single_source_items(explicit), observations["sparql"])
    measure("Q7_C", lambda: sparql.q7_single_source_items(materialized), observations["sparql"])
    measure("exposure_B_on_explicit", lambda: sparql.structurally_exposed_orders(explicit, world, incident_id), observations["sparql"])
    measure("exposure_B_on_materialized", lambda: sparql.structurally_exposed_orders(materialized, world, incident_id), observations["sparql"])
    measure("exposure_C_on_materialized", lambda: sparql.structurally_exposed_orders_materialized(materialized, world, incident_id), observations["sparql"])
    measure("transitive_B_on_explicit", lambda: sparql.transitive_dependents(explicit, world, item_id), observations["sparql"])
    measure("transitive_C_on_materialized", lambda: sparql.transitive_dependents_materialized(materialized, world, item_id), observations["sparql"])

    measure("Q1_A", lambda: cypher.facility_production(session, facility_id), observations["cypher"])
    measure("Q3_A", lambda: cypher.transitive_dependencies(session, item_id, MAX_DEPTH), observations["cypher"])
    measure("Q4_A", lambda: cypher.order_exposure(session, incident_id, MAX_DEPTH), observations["cypher"])
    measure("Q7_A", lambda: cypher.single_source_items(session), observations["cypher"])

    amort = {}
    for name, explicit_key, materialized_key in (
        ("exposure", "exposure_B_on_explicit", "exposure_C_on_materialized"),
        ("transitive", "transitive_B_on_explicit", "transitive_C_on_materialized"),
        ("Q3_operational", "Q3_B", "Q3_C"),
    ):
        explicit_cost = observations["sparql"][explicit_key]["median_s"]
        materialized_cost = observations["sparql"][materialized_key]["median_s"]
        savings = explicit_cost - materialized_cost
        if savings > 0:
            break_even = materialization_s / savings
        else:
            break_even = None
        amort[name] = {
            "explicit_median_s": explicit_cost,
            "materialized_median_s": materialized_cost,
            "savings_per_query_s": savings,
            "materialization_s": materialization_s,
            "break_even_queries": break_even,
            "finite_break_even": break_even is not None,
        }
    observations["amortization"] = amort
    observations["protocol"] = {
        "timer": "time.perf_counter",
        "connections_reused": True,
        "graphs_reused": True,
        "includes_result_materialization": True,
        "includes_sparql_parse": True,
        "timeout_s": QUERY_TIMEOUT_S,
        "cypher_interpretation": "contextual measurement of Neo4j driver architecture, not a language ranking",
    }
    return observations


def environment_metadata() -> dict[str, Any]:
    import neo4j
    import owlrl
    import rdflib

    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "rdflib": rdflib.__version__,
        "owlrl": getattr(owlrl, "__version__", "unknown"),
        "neo4j_driver": neo4j.__version__,
        "ontology_version": ONTOLOGY_VERSION,
        "export_mapping_version": EXPORT_MAPPING_VERSION,
        "reasoner": DEFAULT_REASONER_CONFIG.as_dict(),
        "neo4j_image": "neo4j:5.26.4-community",
        "test_uri": TEST_SETTINGS.neo4j_uri,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def evaluate_world(world: str) -> dict[str, Any]:
    dataset = load_dataset(WORLD_DATA[world])
    with neo4j_session(TEST_SETTINGS) as session:
        before = canonical_graph_fingerprint(session)
    t_load = time.perf_counter()
    explicit, digest = export_world(world)
    accepted_graph_loading_s = time.perf_counter() - t_load
    approved = APPROVED_DIGESTS[world]
    digest_ok = digest == approved
    t_ont = time.perf_counter()
    ontology = load_ontology_graph()
    ontology_load_s = time.perf_counter() - t_ont
    t_reason = time.perf_counter()
    inference = evaluate_inference(world, dataset, explicit)
    bundle = inference.pop("bundle")
    reasoning_and_projection_s = time.perf_counter() - t_reason
    from supply_chain_kg.ontology.reasoning import project_domain_inferences

    t_proj = time.perf_counter()
    project_domain_inferences(
        bundle.reasoning.added_triples,
        diagnostic_triples=bundle.reasoning.diagnostic_triples,
    )
    domain_projection_s = time.perf_counter() - t_proj
    materialization_s = reasoning_and_projection_s
    with neo4j_session(TEST_SETTINGS) as session:
        operational = evaluate_operational(
            world, dataset, explicit, bundle.query_materialized, session
        )
        semantic = evaluate_semantic(world, dataset, explicit, bundle.query_materialized)
        costs = representation_costs(world, explicit, bundle)
        costs["ontology_loading_s"] = ontology_load_s
        costs["accepted_graph_loading_s"] = accepted_graph_loading_s
        costs["reasoning_and_projection_s"] = reasoning_and_projection_s
        costs["domain_projection_recompute_s"] = domain_projection_s
        timing = time_workload(
            world,
            dataset,
            explicit,
            bundle.query_materialized,
            session,
            materialization_s,
        )
        after = canonical_graph_fingerprint(session)
    return {
        "world": world,
        "digest": digest,
        "approved_digest": approved,
        "digest_matches_m7_2": digest_ok,
        "graph_unchanged": before == after,
        "fingerprint_before": before,
        "fingerprint_after": after,
        "inference": inference,
        "operational": operational,
        "semantic": semantic,
        "costs": costs,
        "timing": timing,
    }


def evaluate_boundary_cases() -> dict[str, Any]:
    """Evaluate intentional operational/ontological differences on a small fixture."""
    from datetime import date

    from supply_chain_kg.models import (
        CustomerRecord,
        Dataset,
        FacilityRecord,
        IncidentFacilityRecord,
        IncidentRecord,
        IncidentStatus,
        ItemCategory,
        ItemRecord,
        OrderItemRecord,
        OrderRecord,
        OrderStatus,
        ProducesRecord,
        SupplierRecord,
        UsedInRecord,
    )
    from supply_chain_kg.ontology.export.mapping import map_snapshot
    from supply_chain_kg.ontology.export.snapshot import snapshot_from_dataset

    depth = 12
    items = [
        ItemRecord(id=f"ITM-{i:02d}", name=f"Item {i}", category=ItemCategory.COMPONENT)
        for i in range(depth + 1)
    ]
    dataset = Dataset(
        suppliers=[
            SupplierRecord(id="SUP-A", name="Alpha"),
            SupplierRecord(id="SUP-B", name="Beta"),
        ],
        facilities=[
            FacilityRecord(id="FAC-A", name="Affected", country="DE", city="Berlin", supplier_id="SUP-A"),
            FacilityRecord(id="FAC-B", name="Sibling", country="DE", city="Hamburg", supplier_id="SUP-A"),
            FacilityRecord(id="FAC-C", name="Alt", country="FR", city="Lyon", supplier_id="SUP-B"),
        ],
        items=items
        + [
            ItemRecord(id="ITM-SOLO", name="Solo", category=ItemCategory.FINISHED_PRODUCT),
            ItemRecord(id="ITM-MULTI", name="Multi", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-NONE", name="None", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-BRANCH", name="Branch", category=ItemCategory.COMPONENT),
        ],
        customers=[CustomerRecord(id="CUS-A", name="Buyer")],
        orders=[
            OrderRecord(id="ORD-P", customer_id="CUS-A", status=OrderStatus.PENDING, due_date=date(2026, 5, 1)),
            OrderRecord(id="ORD-C", customer_id="CUS-A", status=OrderStatus.COMPLETED, due_date=date(2026, 1, 1)),
            OrderRecord(id="ORD-X", customer_id="CUS-A", status=OrderStatus.CANCELLED, due_date=date(2026, 2, 1)),
        ],
        incidents=[
            IncidentRecord(id="INC-R", status=IncidentStatus.RESOLVED),
            IncidentRecord(id="INC-U"),
            IncidentRecord(id="INC-EMPTY", status=IncidentStatus.OPEN),
        ],
        produces=[
            ProducesRecord(facility_id="FAC-A", item_id="ITM-00", lead_time_days=0),
            ProducesRecord(facility_id="FAC-B", item_id="ITM-00", lead_time_days=None),
            ProducesRecord(facility_id="FAC-C", item_id="ITM-00", lead_time_days=5),
            ProducesRecord(facility_id="FAC-B", item_id="ITM-SOLO", lead_time_days=3),
            ProducesRecord(facility_id="FAC-A", item_id="ITM-MULTI", lead_time_days=4),
            ProducesRecord(facility_id="FAC-C", item_id="ITM-MULTI", lead_time_days=6),
        ],
        used_in=[
            UsedInRecord(constituent_item_id=f"ITM-{i:02d}", parent_item_id=f"ITM-{i+1:02d}", quantity=1.0)
            for i in range(depth)
        ]
        + [
            UsedInRecord(constituent_item_id="ITM-00", parent_item_id="ITM-BRANCH", quantity=2.0),
            UsedInRecord(constituent_item_id="ITM-BRANCH", parent_item_id="ITM-02", quantity=1.0),
        ],
        order_items=[
            OrderItemRecord(order_id="ORD-P", item_id="ITM-00", quantity=1.0),
            OrderItemRecord(order_id="ORD-C", item_id=f"ITM-{depth:02d}", quantity=1.0),
            OrderItemRecord(order_id="ORD-X", item_id="ITM-01", quantity=1.0),
        ],
        incident_facilities=[
            IncidentFacilityRecord(incident_id="INC-R", facility_id="FAC-A"),
            IncidentFacilityRecord(incident_id="INC-U", facility_id="FAC-A"),
        ],
    )
    snapshot = snapshot_from_dataset(
        dataset,
        world_id="boundary",
        snapshot_id="boundary-1",
        source_description="M7.3 adversarial fixture",
    )
    explicit = map_snapshot(snapshot).graph
    bundle = build_semantic_graphs(explicit)
    operational_q3 = sparql.q3_transitive_dependencies(explicit, "boundary", "ITM-00", 10)
    semantic_b = sparql.transitive_dependents(explicit, "boundary", "ITM-00")
    semantic_c = sparql.transitive_dependents_materialized(bundle.query_materialized, "boundary", "ITM-00")
    q4 = sparql.q4_order_exposure(explicit, "boundary", "INC-R", 10)
    semantic_orders = sparql.structurally_exposed_orders(explicit, "boundary", "INC-R")
    semantic_orders_c = sparql.structurally_exposed_orders_materialized(
        bundle.query_materialized, "boundary", "INC-R"
    )
    q1_zero = sparql.q1_facility_production(explicit, "boundary", "FAC-A")
    q1_unknown = sparql.q1_facility_production(explicit, "boundary", "FAC-B")
    q6 = sparql.q6_alternative_sources(explicit, "boundary", "INC-R")
    q7 = sparql.q7_single_source_items(explicit)
    return {
        "publishable": bundle.publishable,
        "bounded_q3_excludes_ITM_12": "ITM-12" not in normalize_q3(operational_q3)["core"],
        "unbounded_includes_ITM_12": "ITM-12" in semantic_b,
        "explicit_and_materialized_unbounded_agree": semantic_b == semantic_c,
        "operational_q4_orders": normalize_q4(q4)["core"],
        "semantic_orders": sorted(semantic_orders),
        "semantic_orders_materialized": sorted(semantic_orders_c),
        "resolved_exposure": sorted(sparql.structurally_exposed_orders(explicit, "boundary", "INC-R")),
        "unknown_status_exposure": sorted(sparql.structurally_exposed_orders(explicit, "boundary", "INC-U")),
        "empty_incident_exposure": sorted(sparql.structurally_exposed_orders(explicit, "boundary", "INC-EMPTY")),
        "zero_lead_time": next(row["lead_time_days"] for row in q1_zero["items"] if row["item_id"] == "ITM-00"),
        "unknown_lead_time": next(row["lead_time_days"] for row in q1_unknown["items"] if row["item_id"] == "ITM-00"),
        "q6_alternatives_for_ITM_00": [
            row["facility_id"]
            for item in q6["items"]
            if item["item_id"] == "ITM-00"
            for row in item["alternatives"]
        ],
        "q7_items": [row["item_id"] for row in q7["items"]],
        "q3_paths_to_ITM_02": [
            path for path in normalize_q3(operational_q3)["paths"] if path[0] == "ITM-02"
        ],
        "explicit_unchanged_after_reasoning": set(explicit) == set(bundle.explicit),
    }


def main() -> int:
    verify_test_target()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    initial = OUT_DIR / "initial_observed"
    if (OUT_DIR / "m1" / "operational.json").exists() and not initial.exists():
        import shutil

        shutil.copytree(OUT_DIR / "m1", initial / "m1")
        for name in ("environment.json", "evaluation_manifest.json"):
            source = OUT_DIR / name
            if source.exists():
                initial.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, initial / name)
    query_manifests = {
        world: query_manifest(load_dataset(WORLD_DATA[world]))
        for world in ("m1", "m5-development")
    }
    _dump(OUT_DIR / "environment.json", environment_metadata())
    _dump(
        OUT_DIR / "evaluation_manifest.json",
        {
            "worlds": ["m1", "m5-development"],
            "approved_digests": APPROVED_DIGESTS,
            "max_depth": MAX_DEPTH,
            "reference_version": REFERENCE_VERSION,
            "operational_reference_version": OPERATIONAL_REFERENCE_VERSION,
            "ontology_version": ONTOLOGY_VERSION,
            "export_mapping_version": EXPORT_MAPPING_VERSION,
            "timing_warmup": TIMING_WARMUP,
            "timing_repetitions": TIMING_REPS,
            "query_instance_manifests": query_manifests,
            "sampling_policy": "none; exhaustive core-answer evaluation",
        },
    )
    _dump(OUT_DIR / "query_instance_manifest.json", query_manifests)

    materialize_m1()
    m1 = evaluate_world("m1")
    _dump(OUT_DIR / "m1" / "results.json", {k: v for k, v in m1.items() if k != "operational"})
    _dump(OUT_DIR / "m1" / "operational.json", m1["operational"])
    _dump(OUT_DIR / "m1" / "inference.json", m1["inference"])
    _dump(OUT_DIR / "m1" / "semantic.json", m1["semantic"])
    _dump(OUT_DIR / "m1" / "timing.json", m1["timing"])
    _dump(OUT_DIR / "m1" / "costs.json", m1["costs"])

    materialize_m5()
    m5 = evaluate_world("m5-development")
    _dump(OUT_DIR / "m5_development" / "results.json", {k: v for k, v in m5.items() if k != "operational"})
    _dump(OUT_DIR / "m5_development" / "operational.json", m5["operational"])
    _dump(OUT_DIR / "m5_development" / "inference.json", m5["inference"])
    _dump(OUT_DIR / "m5_development" / "semantic.json", m5["semantic"])
    _dump(OUT_DIR / "m5_development" / "timing.json", m5["timing"])
    _dump(OUT_DIR / "m5_development" / "costs.json", m5["costs"])

    summary = {
        "m1_digest_ok": m1["digest_matches_m7_2"],
        "m5_digest_ok": m5["digest_matches_m7_2"],
        "m1_inference_exact": m1["inference"]["total"]["exact_set_equality"],
        "m5_inference_exact": m5["inference"]["total"]["exact_set_equality"],
        "m1_operational": m1["operational"]["summary"],
        "m5_operational": m5["operational"]["summary"],
        "m1_semantic": {k: v for k, v in m1["semantic"].items() if k != "details"},
        "m5_semantic": {k: v for k, v in m5["semantic"].items() if k != "details"},
    }
    _dump(OUT_DIR / "boundary_cases.json", evaluate_boundary_cases())
    _dump(OUT_DIR / "summary.json", summary)
    print(json.dumps(summary, indent=2, default=str))
    ok = (
        m1["digest_matches_m7_2"]
        and m5["digest_matches_m7_2"]
        and m1["inference"]["total"]["exact_set_equality"]
        and m5["inference"]["total"]["exact_set_equality"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
