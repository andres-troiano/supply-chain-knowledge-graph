"""Deterministic semantic provenance evaluation."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import statistics
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from rdflib import Graph

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.database import neo4j_session
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.m5_world.closure import load_provenance_bundle
from supply_chain_kg.evaluation.m7_3 import (
    MAX_DEPTH,
    evaluate_operational,
    export_world,
    materialize_m1,
    materialize_m5,
    query_manifest,
    verify_test_target,
)
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.knowledge_extraction.models import Document, DocumentType
from supply_chain_kg.models import (
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    SupplierRecord,
)
from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.graphs import (
    PARTITION_GRAPH_IRIS,
    SemanticGraphPartition,
    load_assertion_provenance_ontology,
    load_ontology_graph,
)
from supply_chain_kg.ontology.namespaces import (
    AP_ONTOLOGY_VERSION,
    EXPORT_MAPPING_VERSION,
    ONTOLOGY_VERSION,
    PROVENANCE_MAPPING_VERSION,
)
from supply_chain_kg.ontology.provenance.bundle import snapshot_from_bundle
from supply_chain_kg.ontology.provenance.dataset import (
    dataset_digest,
    default_graph_empty,
    partition_digests,
    partition_graph,
)
from supply_chain_kg.ontology.provenance.diagnostics import diagnose_provenance_graphs
from supply_chain_kg.ontology.provenance.extract import extract_accepted_and_provenance
from supply_chain_kg.ontology.provenance.pipeline import (
    export_provenance_dataset,
    reload_equivalent,
    serialize_trig,
)
from supply_chain_kg.ontology.provenance.queries import (
    p1_supporting_sources,
    p2_p5_attribute_evidence,
    p3_withheld_assertions,
    p4_negative_claims_for_accepted,
    p6_unaccepted_propositions,
    p7_decision_policy,
    p8_authorized_update,
)
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.sparql.metrics import compare_sets
from supply_chain_kg.ontology.sparql.normalize import normalize_q4, normalize_q5
from supply_chain_kg.ontology.sparql.reference_operational import q4_reference, q5_reference
from supply_chain_kg.ontology.validation import ValidationProfile, validate_graph
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_non_accepted_assertions,
    get_relationship_provenance,
)
from supply_chain_kg.provenance.update import (
    StatusUpdateEvidence,
    UpdateAuthorization,
    update_incident_status,
)
from supply_chain_kg.safety import clear_test_graph
from supply_chain_kg import queries as cypher

OUT_DIR = REPO_ROOT / "artifacts" / "m7_5"
APPROVED_DIGESTS = {
    "m1": "1d9ff245b8170216cbc9666259a0701e69036666312780f39b74e106e62ddc81",
    "m5-development": "7b25f01a97d8120be8c1c2ce60410d02c7c15a23f7ce59fc6b4b20ee8231cfb4",
}
TEST_SETTINGS = Settings(
    neo4j_uri="bolt://127.0.0.1:7688",
    neo4j_user="neo4j",
    neo4j_password="changeme-test-password",
    neo4j_database="neo4j",
)
M5_BUNDLE = (
    REPO_ROOT / "data" / "m5_world" / "development" / "provenance" / "combined_provenance_bundle.json"
)


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def environment_metadata() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cwd": str(REPO_ROOT),
        "neo4j_uri": TEST_SETTINGS.neo4j_uri,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "pid": os.getpid(),
    }


def overlay_identity_sets(overlay) -> dict[str, set[str]]:
    return {label: overlay.identities(label) for label in overlay.nodes_by_label()}


def compare_overlay_to_bundle(overlay, bundle_snapshot) -> dict[str, Any]:
    results = {}
    exact = True
    for label in overlay.nodes_by_label():
        comparison = compare_sets(bundle_snapshot.identities(label), overlay.identities(label))
        results[label] = comparison
        exact = exact and comparison["exact_set_equality"]
    rel_expected = {(r.rel_type, r.start_id, r.end_id) for r in bundle_snapshot.relationships}
    rel_observed = {(r.rel_type, r.start_id, r.end_id) for r in overlay.relationships}
    rel = compare_sets(rel_expected, rel_observed)
    return {"resources": results, "relationships": rel, "exact_set_equality": exact and rel["exact_set_equality"]}


def expected_p1(overlay, fact_id: str) -> dict[str, Any]:
    supporting_decisions = [
        rel.start_id
        for rel in overlay.relationships
        if rel.rel_type == "PROV_SUPPORTS_FACT" and rel.end_id == fact_id and rel.start_label == "ProvDecision"
    ]
    supporting_records = [
        rel.start_id
        for rel in overlay.relationships
        if rel.rel_type == "PROV_SUPPORTS_FACT" and rel.end_id == fact_id and rel.start_label == "ProvSourceRecord"
    ]
    decisions = {node.identity: node for node in overlay.decisions}
    assertions = {node.identity: node for node in overlay.assertions}
    supporting_assertions = []
    for decision_id in supporting_decisions:
        decision = decisions[decision_id]
        assertion = assertions.get(decision.properties.get("assertion_uid"))
        supporting_assertions.append(
            {
                "decision_uid": decision_id,
                "assertion_uid": decision.properties.get("assertion_uid"),
                "document_id": None if assertion is None else assertion.properties.get("document_id"),
                "evidence_role": "supports",
            }
        )
    return {
        "supporting_decision_uids": sorted(supporting_decisions),
        "supporting_record_uids": sorted(supporting_records),
        "supporting_assertions": sorted(supporting_assertions, key=lambda item: item["decision_uid"]),
        "negative_decision_uids": sorted(
            rel.start_id
            for rel in overlay.relationships
            if rel.rel_type == "PROV_NEGATES_FACT" and rel.end_id == fact_id
        ),
        "related_decision_uids": sorted(
            rel.start_id
            for rel in overlay.relationships
            if rel.rel_type == "PROV_RELATES_TO_FACT" and rel.end_id == fact_id
        ),
    }


def select_query_instances(overlay, canonical) -> dict[str, Any]:
    documentary_supported = sorted(
        {
            rel.end_id
            for rel in overlay.relationships
            if rel.rel_type == "PROV_SUPPORTS_FACT" and rel.start_label == "ProvDecision"
        }
    )
    negative = sorted(
        {rel.end_id for rel in overlay.relationships if rel.rel_type == "PROV_NEGATES_FACT"}
    )
    unaccepted = sorted(
        fact.identity
        for fact in overlay.facts
        if fact.identity not in {rel.fact_id for rel in canonical.relationships if rel.fact_id}
    )
    structured_only = sorted(
        {
            rel.end_id
            for rel in overlay.relationships
            if rel.rel_type == "PROV_SUPPORTS_FACT" and rel.start_label == "ProvSourceRecord"
        }
        - set(documentary_supported)
    )[:25]
    p1 = sorted(set(documentary_supported) | set(negative) | set(unaccepted) | set(structured_only))
    attr_slots = []
    seen = set()
    for attr in overlay.attribute_facts:
        key = (attr.properties.get("owner_kind"), attr.properties.get("owner_id"), attr.properties.get("attribute_name"))
        if key in seen:
            continue
        seen.add(key)
        if attr.properties.get("attribute_name") in {"lead_time_days", "status"}:
            attr_slots.append(
                {
                    "owner_kind": key[0],
                    "owner_id": key[1],
                    "attribute_name": key[2],
                }
            )
    attr_slots = sorted(attr_slots, key=lambda item: (item["owner_kind"], item["owner_id"], item["attribute_name"]))
    return {
        "selection_policy": "predeclared deterministic coverage",
        "p1_fact_ids": p1,
        "p3_fact_ids": sorted(set(negative) | {rel.end_id for rel in overlay.relationships if rel.rel_type == "PROV_RELATES_TO_FACT"}),
        "p4_fact_ids": negative,
        "p6": "exhaustive",
        "p7_decision_uids": sorted(node.identity for node in overlay.decisions),
        "attribute_slots": attr_slots,
        "structured_only_sample": structured_only,
    }


def evaluate_queries(world: str, overlay, canonical, dataset, session) -> dict[str, Any]:
    instances = select_query_instances(overlay, canonical)
    results: dict[str, Any] = {"instances": instances, "families": {}}

    p1_rows = []
    for fact_id in instances["p1_fact_ids"]:
        expected = expected_p1(overlay, fact_id)
        sparql = p1_supporting_sources(dataset, world, fact_id)
        neo = get_relationship_provenance(session, fact_id=fact_id)
        sparql_decisions = sorted(item["decision_uid"] for item in sparql["supporting_assertions"])
        sparql_records = sorted(item["record_uid"] for item in sparql["structured_records"])
        neo_decisions = sorted(item["decision_uid"] for item in neo.get("supporting_assertions", []))
        neo_records = sorted(item["record_uid"] for item in neo.get("structured_records", []))
        p1_rows.append(
            {
                "fact_id": fact_id,
                "expected_support_decisions": expected["supporting_decision_uids"],
                "sparql_support_decisions": sparql_decisions,
                "neo4j_support_decisions": neo_decisions,
                "expected_support_records": expected["supporting_record_uids"],
                "sparql_support_records": sparql_records,
                "neo4j_support_records": neo_records,
                "sparql_negative": sorted(item["decision_uid"] for item in sparql["negative_claims"]),
                "expected_negative": expected["negative_decision_uids"],
                "support_exact": sparql_decisions == expected["supporting_decision_uids"]
                and sparql_records == expected["supporting_record_uids"],
                "roles_distinct": not set(sparql_decisions) & set(expected["negative_decision_uids"]),
                "neo4j_support_agreement": sparql_decisions == neo_decisions and sparql_records == neo_records,
            }
        )
    results["families"]["P1"] = {
        "attempted": len(p1_rows),
        "exact_support": sum(1 for row in p1_rows if row["support_exact"]),
        "neo4j_agreement": sum(1 for row in p1_rows if row["neo4j_support_agreement"]),
        "rows": p1_rows,
    }

    attr_rows = []
    for slot in instances["attribute_slots"]:
        sparql = p2_p5_attribute_evidence(dataset, canonical, **slot)
        neo = get_attribute_provenance(session, **slot)
        attr_rows.append(
            {
                **slot,
                "sparql_canonical_value": sparql["canonical_value"],
                "neo4j_canonical_value": neo["canonical_value"],
                "sparql_status": sparql["status"],
                "neo4j_status": neo["status"],
                "canonical_support_ids": sorted(item["attr_fact_id"] for item in sparql["canonical_support"]),
                "alternate_ids": sorted(item["attr_fact_id"] for item in sparql["alternate_claims"]),
                "neo4j_canonical_support_ids": sorted(item["attr_fact_id"] for item in neo.get("canonical_support", [])),
                "neo4j_alternate_ids": sorted(item["attr_fact_id"] for item in neo.get("alternate_claims", [])),
                "value_match": str(sparql["canonical_value"]) == str(neo["canonical_value"])
                or (sparql["canonical_value"] is None and neo["canonical_value"] is None),
                "support_match": sorted(item["attr_fact_id"] for item in sparql["canonical_support"])
                == sorted(item["attr_fact_id"] for item in neo.get("canonical_support", [])),
                "alternate_match": sorted(item["attr_fact_id"] for item in sparql["alternate_claims"])
                == sorted(item["attr_fact_id"] for item in neo.get("alternate_claims", [])),
            }
        )
    results["families"]["P2_P5"] = {
        "attempted": len(attr_rows),
        "value_match": sum(1 for row in attr_rows if row["value_match"]),
        "support_match": sum(1 for row in attr_rows if row["support_match"]),
        "alternate_match": sum(1 for row in attr_rows if row["alternate_match"]),
        "rows": attr_rows,
    }

    p3_rows = []
    for fact_id in instances["p3_fact_ids"]:
        sparql = p3_withheld_assertions(dataset, fact_id=fact_id)
        neo = get_non_accepted_assertions(session, fact_id=fact_id)
        sparql_ids = sorted(item["decision_uid"] for item in sparql["assertions"])
        neo_ids = sorted(item["decision_uid"] for item in neo["assertions"])
        p3_rows.append(
            {
                "fact_id": fact_id,
                "sparql": sparql_ids,
                "neo4j": neo_ids,
                "exact": sparql_ids == neo_ids,
            }
        )
    results["families"]["P3"] = {
        "attempted": len(p3_rows),
        "exact": sum(1 for row in p3_rows if row["exact"]),
        "rows": p3_rows,
    }

    p4_rows = []
    accepted_facts = {rel.fact_id for rel in canonical.relationships if rel.fact_id}
    for fact_id in instances["p4_fact_ids"]:
        sparql = p4_negative_claims_for_accepted(dataset, world, fact_id)
        expected_accepted = fact_id in accepted_facts
        p4_rows.append(
            {
                "fact_id": fact_id,
                "accepted_in_snapshot": sparql["accepted_in_snapshot"],
                "expected_accepted": expected_accepted,
                "negative_count": len(sparql["negative_claims"]),
                "exact": sparql["accepted_in_snapshot"] == expected_accepted
                and (
                    (expected_accepted and len(sparql["negative_claims"]) > 0)
                    or (not expected_accepted)
                ),
            }
        )
    results["families"]["P4"] = {
        "attempted": len(p4_rows),
        "exact": sum(1 for row in p4_rows if row["exact"]),
        "rows": p4_rows,
    }

    p6 = p6_unaccepted_propositions(dataset)
    expected_unaccepted = sorted(
        fact.identity
        for fact in overlay.facts
        if fact.identity not in accepted_facts
    )
    observed_unaccepted = sorted(item["fact_id"] for item in p6)
    results["families"]["P6"] = compare_sets(set(expected_unaccepted), set(observed_unaccepted))

    p7_rows = []
    decisions = {node.identity: node for node in overlay.decisions}
    for decision_uid in instances["p7_decision_uids"]:
        sparql = p7_decision_policy(dataset, world, decision_uid)
        node = decisions[decision_uid]
        expected_reasons = json.loads(node.properties.get("reason_codes_json") or "[]")
        p7_rows.append(
            {
                "decision_uid": decision_uid,
                "disposition_match": sparql.get("disposition") == node.properties.get("disposition"),
                "policy_match": sparql.get("policy_version") == node.properties.get("policy_version"),
                "reason_match": sparql.get("reason_codes") == sorted(expected_reasons),
            }
        )
    results["families"]["P7"] = {
        "attempted": len(p7_rows),
        "exact": sum(
            1
            for row in p7_rows
            if row["disposition_match"] and row["policy_match"] and row["reason_match"]
        ),
        "rows": p7_rows,
    }
    return results


def sparql_regression(world: str, dataset_obj, explicit: Graph, session) -> dict[str, Any]:
    bundle = build_semantic_graphs(explicit)
    manifest = query_manifest(dataset_obj)
    summary = {"Q4": {"attempted": 0, "exact": 0, "errors": []}, "Q5": {"attempted": 0, "exact": 0, "errors": []}}
    for incident_id in manifest["q4"]:
        expected = normalize_q4(q4_reference(dataset_obj, incident_id, MAX_DEPTH))
        try:
            from supply_chain_kg.ontology.sparql import queries as sparql

            observed = normalize_q4(
                sparql.q4_order_exposure(bundle.query_materialized, world, incident_id, MAX_DEPTH)
            )
            operational = normalize_q4(cypher.order_exposure(session, incident_id, MAX_DEPTH))
            summary["Q4"]["attempted"] += 1
            if observed["core"] == expected["core"] and operational["found"] == expected["found"]:
                if observed.get("core") == expected.get("core"):
                    summary["Q4"]["exact"] += 1
        except Exception as exc:  # noqa: BLE001
            summary["Q4"]["errors"].append({"instance": incident_id, "error": str(exc)})
    for incident_id in manifest["q5"]:
        expected = normalize_q5(q5_reference(dataset_obj, incident_id, MAX_DEPTH))
        try:
            from supply_chain_kg.ontology.sparql import queries as sparql

            observed = normalize_q5(sparql.q5_customer_exposure(bundle.query_materialized, world, incident_id, MAX_DEPTH))
            summary["Q5"]["attempted"] += 1
            if observed["core_customers"] == expected["core_customers"] and observed["core_orders"] == expected["core_orders"]:
                summary["Q5"]["exact"] += 1
        except Exception as exc:  # noqa: BLE001
            summary["Q5"]["errors"].append({"instance": incident_id, "error": str(exc)})
    return summary


def isolation_panel(canonical, overlay, export) -> dict[str, Any]:
    accepted_before = map_snapshot(canonical).graph
    digest_before = content_digest(accepted_before)
    digest_after = content_digest(export.accepted_graph)
    before = build_semantic_graphs(accepted_before)
    after = build_semantic_graphs(export.accepted_graph)
    inferred_equal = before.inferred_domain == after.inferred_domain
    assertion_produces = any(
        triple[1].endswith("produces") for triple in export.assertion_graph
    )
    return {
        "accepted_digest_before": digest_before,
        "accepted_digest_after": digest_after,
        "accepted_digest_unchanged": digest_before == digest_after == APPROVED_DIGESTS.get(canonical.world_id, digest_before),
        "accepted_set_equality": set(accepted_before) == set(export.accepted_graph),
        "inferred_set_equality": inferred_equal,
        "inferred_count_before": len(before.inferred_domain),
        "inferred_count_after": len(after.inferred_domain),
        "assertion_graph_contains_domain_produces": assertion_produces,
        "default_graph_empty": default_graph_empty(export.dataset),
        "reload_equivalent": reload_equivalent(export.dataset),
    }


def authorized_update_fixture() -> dict[str, Any]:
    verify_test_target()
    dataset = Dataset(
        suppliers=[SupplierRecord(id="SUP-UPD", name="Update Supplier")],
        facilities=[
            FacilityRecord(
                id="FAC-UPD",
                name="Update Plant",
                supplier_id="SUP-UPD",
                country="DE",
                city="Berlin",
            )
        ],
        items=[ItemRecord(id="ITM-UPD", name="Update Item", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        order_items=[],
        produces=[],
        used_in=[],
        incidents=[
            IncidentRecord(
                id="INC-UPD",
                type=IncidentType.OUTAGE,
                status=IncidentStatus.OPEN,
                start_date=date(2024, 1, 1),
                description="update fixture",
            )
        ],
        incident_facilities=[IncidentFacilityRecord(incident_id="INC-UPD", facility_id="FAC-UPD")],
    )
    text = "Incident INC-UPD is resolved."
    document = Document(
        document_id="DOCUPD1",
        document_type=DocumentType.INCIDENT_REPORT,
        title="Status bulletin",
        publication_date=date(2024, 6, 1),
        source_name="ops",
        text=text,
    )
    with neo4j_session(TEST_SETTINGS) as session:
        clear_test_graph(session, TEST_SETTINGS, require_docker_identity=True)
        ingest_dataset(session, dataset)
        result = update_incident_status(
            session,
            incident_id="INC-UPD",
            expected_status=IncidentStatus.OPEN,
            new_status=IncidentStatus.RESOLVED,
            evidence=StatusUpdateEvidence(
                document=document,
                local_assertion_id="U1",
                incident_id="INC-UPD",
                asserted_status=IncidentStatus.RESOLVED,
                evidence_spans=[{"quote": text, "start": 0, "end": len(text)}],
            ),
            authorization=UpdateAuthorization(
                authorization_id="AUTH-UPD-1",
                authorized_by="ops-controller",
                reason="controller confirmed",
            ),
        )
        canonical, overlay = extract_accepted_and_provenance(
            session,
            world_id="m43-update",
            snapshot_id="m43-update-1",
            source_description="authorized incident-status update fixture",
        )
    export = export_provenance_dataset(canonical, overlay)
    query = p8_authorized_update(export.dataset, "m43-update", result.decision_uid)
    return {
        "decision_uid": result.decision_uid,
        "applied": result.applied,
        "export_success": export.success,
        "query": query,
        "resource_counts": export.manifest["resource_counts"],
        "fidelity_exact": export.fidelity["exact_set_equality"],
    }


def adversarial_fixture_results() -> dict[str, Any]:
    from tests.unit.ontology.provenance_fixtures import overlay_with_update_document, tiny_accepted

    export = export_provenance_dataset(tiny_accepted(), overlay_with_update_document())
    diagnostics = diagnose_provenance_graphs(export.assertion_graph, export.provenance_graph)
    invalid = Graph()
    invalid_outcome = validate_graph(invalid, profile=ValidationProfile.PROVENANCE)
    valid_outcome = validate_graph(
        partition_graph(export.dataset, SemanticGraphPartition.ASSERTION)
        + partition_graph(export.dataset, SemanticGraphPartition.PROVENANCE),
        profile=ValidationProfile.PROVENANCE,
    )
    return {
        "export_success": export.success,
        "fidelity": export.fidelity,
        "diagnostics": diagnostics,
        "valid_overlay_conforms": valid_outcome.conforms,
        "empty_graph_provenance_profile_conforms": invalid_outcome.conforms,
        "p1": p1_supporting_sources(export.dataset, "fixture-prov", "FACT-FAC-A-ITM-A-PRODUCES"),
        "p8": p8_authorized_update(
            export.dataset, "fixture-prov", "DEC-UPD-INC-A-status-open-resolved-DOC-6:U1-AUTH-1"
        ),
    }


def run() -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    verify_test_target()
    env = environment_metadata()
    _dump(OUT_DIR / "environment.json", env)

    preflight = {
        "m7_3_immutability_method": "canonical node and relationship counts",
        "m7_4_supplementary_digest_scope": (
            "The M7.4 digest verification establishes unchanged accepted content during that later verification run. "
            "It does not retrospectively prove that M7.3 execution itself performed content-digest comparison."
        ),
        "initial_m7_4_semantic_profile_observations": {
            "available": False,
            "reason": (
                "artifacts/m7_4 contains the corrected evaluation artifacts only. "
                "No initial_observed directory or pre-correction semantic-profile reports were preserved. "
                "Historical observations were not reconstructed from the corrected implementation."
            ),
        },
        "approved_accepted_digests": APPROVED_DIGESTS,
    }

    timings: dict[str, Any] = {}
    worlds: dict[str, Any] = {}

    materialize_m1()
    with neo4j_session(TEST_SETTINGS) as session:
        t0 = time.perf_counter()
        canonical, overlay = extract_accepted_and_provenance(
            session,
            world_id="m1",
            snapshot_id="m1-m7-5",
            source_description="M1 accepted snapshot with unavailable provenance overlay",
        )
        timings["m1_extraction_s"] = time.perf_counter() - t0
        t1 = time.perf_counter()
        export = export_provenance_dataset(canonical, overlay)
        timings["m1_mapping_and_assembly_s"] = time.perf_counter() - t1
        dataset_obj = load_dataset(REPO_ROOT / "data" / "synthetic")
        regression = sparql_regression("m1", dataset_obj, export.accepted_graph, session)
        isolation = isolation_panel(canonical, overlay, export)
        canonical_validation = validate_graph(export.accepted_graph, profile=ValidationProfile.CANONICAL_EXPORT)
        worlds["m1"] = {
            "accepted_digest": export.manifest["accepted_digest"],
            "approved_digest_match": export.manifest["accepted_digest"] == APPROVED_DIGESTS["m1"],
            "provenance_present": overlay.provenance_present(),
            "resource_counts": export.manifest["resource_counts"],
            "fidelity": export.fidelity,
            "isolation": isolation,
            "canonical_validation_conforms": canonical_validation.conforms,
            "p1_missing": p1_supporting_sources(export.dataset, "m1", "FACT-MISSING"),
            "p6": p6_unaccepted_propositions(export.dataset),
            "sparql_regression": regression,
            "reload_equivalent": reload_equivalent(export.dataset),
            "partition_digests": partition_digests(export.dataset),
            "dataset_digest": dataset_digest(export.dataset),
        }
        _dump(OUT_DIR / "m1" / "manifest.json", export.manifest)
        _dump(OUT_DIR / "m1" / "fidelity.json", export.fidelity)
        _dump(OUT_DIR / "m1" / "isolation.json", isolation)

    materialize_m5()
    with neo4j_session(TEST_SETTINGS) as session:
        t0 = time.perf_counter()
        canonical, overlay = extract_accepted_and_provenance(
            session,
            world_id="m5-development",
            snapshot_id="m5-development-m7-5",
            source_description="M5 development accepted snapshot and provenance overlay",
        )
        timings["m5_extraction_s"] = time.perf_counter() - t0
        bundle = load_provenance_bundle(M5_BUNDLE)
        bundle_snapshot = snapshot_from_bundle(
            bundle,
            world_id="m5-development",
            snapshot_id="m5-development-m7-5",
            source_description="captured M5 provenance bundle reference",
        )
        bundle_comparison = compare_overlay_to_bundle(overlay, bundle_snapshot)
        t1 = time.perf_counter()
        export = export_provenance_dataset(canonical, overlay)
        timings["m5_mapping_and_assembly_s"] = time.perf_counter() - t1
        t2 = time.perf_counter()
        trig = serialize_trig(export.dataset)
        timings["m5_serialization_s"] = time.perf_counter() - t2
        dataset_obj = load_dataset(REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph")
        regression = sparql_regression("m5-development", dataset_obj, export.accepted_graph, session)
        isolation = isolation_panel(canonical, overlay, export)
        queries = evaluate_queries("m5-development", overlay, canonical, export.dataset, session)
        canonical_validation = validate_graph(export.accepted_graph, profile=ValidationProfile.CANONICAL_EXPORT)
        overlay_validation = validate_graph(
            partition_graph(export.dataset, SemanticGraphPartition.ASSERTION)
            + partition_graph(export.dataset, SemanticGraphPartition.PROVENANCE),
            profile=ValidationProfile.PROVENANCE,
        )
        diagnostics = diagnose_provenance_graphs(export.assertion_graph, export.provenance_graph)
        t3 = time.perf_counter()
        p1_supporting_sources(export.dataset, "m5-development", overlay.facts[0].identity)
        timings["m5_representative_p1_s"] = time.perf_counter() - t3
        t4 = time.perf_counter()
        validate_graph(
            partition_graph(export.dataset, SemanticGraphPartition.ASSERTION)
            + partition_graph(export.dataset, SemanticGraphPartition.PROVENANCE),
            profile=ValidationProfile.PROVENANCE,
        )
        timings["m5_provenance_validation_s"] = time.perf_counter() - t4
        worlds["m5-development"] = {
            "accepted_digest": export.manifest["accepted_digest"],
            "approved_digest_match": export.manifest["accepted_digest"] == APPROVED_DIGESTS["m5-development"],
            "prior_counts": {
                "canonical_entities": len(canonical.entities),
                "accepted_edges": len(canonical.relationships),
                "canonical_facts": len(overlay.facts),
                "unaccepted_facts": len(export.manifest and export.fidelity["linkage"]["unaccepted_propositions"]),
                "accepted_fact_ids": sum(1 for rel in canonical.relationships if rel.fact_id),
                "negative_links": sum(1 for rel in overlay.relationships if rel.rel_type == "PROV_NEGATES_FACT"),
            },
            "bundle_comparison": bundle_comparison,
            "fidelity_exact": export.fidelity["exact_set_equality"],
            "fidelity": {
                "resource_fidelity": export.fidelity["resource_fidelity"],
                "relationship_fidelity": export.fidelity["relationship_fidelity"],
                "attribute_discrepancy_count": len(export.fidelity["attribute_discrepancies"]),
                "attribute_discrepancies": export.fidelity["attribute_discrepancies"][:50],
            },
            "isolation": isolation,
            "queries": {
                family: {k: v for k, v in payload.items() if k != "rows"}
                if isinstance(payload, dict)
                else payload
                for family, payload in queries["families"].items()
            },
            "canonical_validation_conforms": canonical_validation.conforms,
            "provenance_validation_conforms": overlay_validation.conforms,
            "diagnostics": {"conforms": diagnostics["conforms"], "issue_count": diagnostics["issue_count"]},
            "sparql_regression": regression,
            "reload_equivalent": reload_equivalent(export.dataset),
            "serialized_trig_bytes": len(trig.encode("utf-8")),
            "partition_triple_counts": {
                partition.value: len(export.dataset.graph(PARTITION_GRAPH_IRIS[partition]))
                for partition in (
                    SemanticGraphPartition.ONTOLOGY,
                    SemanticGraphPartition.ASSERTION_PROVENANCE_ONTOLOGY,
                    SemanticGraphPartition.ACCEPTED,
                    SemanticGraphPartition.ASSERTION,
                    SemanticGraphPartition.PROVENANCE,
                )
            },
        }
        _dump(OUT_DIR / "m5_development" / "manifest.json", export.manifest)
        _dump(OUT_DIR / "m5_development" / "fidelity.json", export.fidelity)
        _dump(OUT_DIR / "m5_development" / "isolation.json", isolation)
        _dump(OUT_DIR / "m5_development" / "queries.json", queries)
        _dump(OUT_DIR / "m5_development" / "bundle_comparison.json", bundle_comparison)
        (OUT_DIR / "m5_development").mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "m5_development" / "dataset.trig").write_text(trig, encoding="utf-8")

    adversarial = adversarial_fixture_results()
    update = authorized_update_fixture()
    preflight["sparql_regression"] = {
        "m1": worlds["m1"]["sparql_regression"],
        "m5-development": worlds["m5-development"]["sparql_regression"],
    }
    _dump(OUT_DIR / "preflight.json", preflight)
    _dump(OUT_DIR / "adversarial_fixtures.json", adversarial)
    _dump(OUT_DIR / "authorized_update.json", update)
    _dump(OUT_DIR / "timing.json", timings)
    _dump(
        OUT_DIR / "ontology_versions.json",
        {
            "domain_ontology_version": ONTOLOGY_VERSION,
            "domain_ontology_digest": content_digest(load_ontology_graph()),
            "assertion_provenance_ontology_version": AP_ONTOLOGY_VERSION,
            "assertion_provenance_ontology_digest": content_digest(load_assertion_provenance_ontology()),
            "accepted_mapping_version": EXPORT_MAPPING_VERSION,
            "provenance_mapping_version": PROVENANCE_MAPPING_VERSION,
        },
    )

    summary = {
        "worlds": {
            world: {
                key: value
                for key, value in payload.items()
                if key not in {"fidelity"}
            }
            for world, payload in worlds.items()
        },
        "adversarial_export_success": adversarial["export_success"],
        "authorized_update": {
            "export_success": update["export_success"],
            "query_found": update["query"].get("found"),
            "accepted_current_value": update["query"].get("accepted_current_value"),
        },
        "preflight": preflight,
        "timings": timings,
    }
    _dump(OUT_DIR / "evaluation_manifest.json", {
        "milestone": "M7.5",
        "worlds": ["m1", "m5-development", "adversarial-fixture", "authorized-update-fixture"],
        "m6_used": False,
        "paid_calls": False,
        "artifacts_preserved": ["artifacts/m7_2", "artifacts/m7_3", "artifacts/m7_4"],
    })
    _dump(OUT_DIR / "summary.json", summary)
    return summary


def main() -> None:
    summary = run()
    print(json.dumps({k: summary[k] for k in ("adversarial_export_success", "authorized_update", "timings")}, indent=2, default=str))


if __name__ == "__main__":
    main()
