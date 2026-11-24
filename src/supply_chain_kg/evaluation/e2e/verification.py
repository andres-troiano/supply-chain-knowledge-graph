"""Isolated test-Neo4j parity checks for canonical experimental graphs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from supply_chain_kg.config import Settings, get_settings
from supply_chain_kg.database import neo4j_session
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.fingerprint import fingerprint_session
from supply_chain_kg.evaluation.reference_graph import (
    alternative_sources,
    customer_exposure,
    pending_order_exposure,
    single_source_items,
)
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.queries import (
    alternative_sources as cypher_alts,
    customer_exposure as cypher_customers,
    order_exposure,
    single_source_items as cypher_single_source,
)
from supply_chain_kg.safety import assert_approved_test_settings, clear_test_graph
from supply_chain_kg.validation import validate_dataset


def _test_settings() -> Settings:
    settings = get_settings().model_copy(
        update={
            "neo4j_uri": "bolt://127.0.0.1:7688",
            "neo4j_password": "changeme-test-password",
            "neo4j_database": "neo4j",
        }
    )
    assert_approved_test_settings(settings)
    return settings


def verify_dataset_parity(
    dataset_dir: Path,
    *,
    reset: bool = True,
    max_depth: int = 10,
) -> dict[str, Any]:
    dataset = load_dataset(dataset_dir)
    val = validate_dataset(dataset)
    if val.errors:
        return {
            "ok": False,
            "validation_errors": [f"{e.code}: {e.message}" for e in val.errors],
        }

    settings = _test_settings()
    report: dict[str, Any] = {
        "dataset": str(dataset_dir),
        "uri": settings.neo4j_uri,
        "validation_ok": True,
    }

    with neo4j_session(settings) as session:
        if reset:
            clear_test_graph(session, settings)
            report["cleared"] = True
        ingest_dataset(session, dataset)
        ingest_dataset(session, dataset)  # idempotent re-ingest
        fp = fingerprint_session(session)
        report["fingerprint"] = {
            "digest": fp["digest"],
            "node_count": fp["node_count"],
            "relationship_count": fp["relationship_count"],
        }

        per_incident = []
        for inc in dataset.incidents:
            iid = inc.id
            py_orders = set(pending_order_exposure(dataset, iid, max_depth=max_depth))
            cy_q4 = order_exposure(session, iid, max_depth=max_depth)
            cy_orders = {r["order_id"] for r in cy_q4.get("orders", [])}

            py_cust, _py_paths = customer_exposure(dataset, iid, max_depth=max_depth)
            cy_q5 = cypher_customers(session, iid, max_depth=max_depth)
            cy_cust = set(cy_q5.get("unique_customer_ids") or [])

            py_alts = alternative_sources(dataset, iid)
            cy_q6 = cypher_alts(session, iid)
            # Normalize cypher alternative structure
            cy_alts: dict[str, list[str]] = {}
            for row in cy_q6.get("items") or []:
                if not isinstance(row, dict):
                    continue
                item_id = row.get("item_id")
                alts = row.get("alternatives") or []
                facs = []
                for a in alts:
                    if isinstance(a, dict) and a.get("facility_id"):
                        facs.append(a["facility_id"])
                    elif isinstance(a, str):
                        facs.append(a)
                if item_id:
                    cy_alts[item_id] = sorted(facs)

            q4_ok = py_orders == cy_orders
            q5_ok = set(py_cust) == cy_cust
            q6_ok = all(sorted(cy_alts.get(i, [])) == facs for i, facs in py_alts.items()) and set(
                cy_alts
            ) == set(py_alts)
            per_incident.append(
                {
                    "incident_id": iid,
                    "q4_ok": q4_ok,
                    "q5_customers_ok": q5_ok,
                    "q6_ok": q6_ok,
                    "cypher_incident_found": cy_q4.get("found"),
                }
            )

        py_ss = set(single_source_items(dataset))
        cy_q7 = cypher_single_source(session)
        cy_ss = {
            r["item_id"] if isinstance(r, dict) else r
            for r in (cy_q7.get("items") or cy_q7.get("item_ids") or [])
        }
        q7_ok = py_ss == cy_ss
        report.update(
            {
                "q4_ok": all(r["q4_ok"] for r in per_incident),
                "q5_ok": all(r["q5_customers_ok"] for r in per_incident),
                "q6_ok": all(r["q6_ok"] for r in per_incident),
                "q7_ok": q7_ok,
                "per_incident_count": len(per_incident),
                "mismatches": [r for r in per_incident if not (r["q4_ok"] and r["q5_customers_ok"] and r["q6_ok"])],
                "ok": all(r["q4_ok"] and r["q5_customers_ok"] and r["q6_ok"] for r in per_incident)
                and q7_ok,
            }
        )
    return report


def verify_primary_graphs(
    partition: str,
    *,
    out_root: Path,
    methods: list[str] | None = None,
) -> dict[str, Any]:
    methods = methods or ["B0", "X0", "X2"]
    key = {
        "B0": "base",
        "X0": "x0",
        "X1": "x1",
        "X2": "x2",
        "X3": "x3",
        "X4": "x4",
    }
    reports = {}
    for m in methods:
        path = out_root / "graphs" / key[m] / partition / "reconstructed_dataset"
        if not path.exists():
            reports[m] = {"ok": False, "error": f"missing {path}"}
            continue
        reports[m] = verify_dataset_parity(path, reset=True)
    path_a = out_root / "graphs" / "reference_a" / partition / "reconstructed_dataset"
    if path_a.exists():
        reports["ReferenceA"] = verify_dataset_parity(path_a, reset=True)
    return {"partition": partition, "reports": reports}
