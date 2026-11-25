#!/usr/bin/env python3
"""Representative M5.1 retrieval demos against the materialized M5.0 test graph.

Requires neo4j-test on bolt://127.0.0.1:7688 with the offline-materialized
M5.0 combined graph. Does not call paid APIs. Read-only.

Usage:
  uv run --locked python scripts/m5_1_retrieval_demo.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Ensure local package import without requiring OPENAI
os.environ.setdefault("OPENAI_API_KEY", "")

from dotenv import load_dotenv

load_dotenv()

from neo4j import GraphDatabase

from supply_chain_kg.retrieval import (
    ContextLimits,
    retrieve_alternative_sources,
    retrieve_entity,
    retrieve_exposed_orders,
    retrieve_facility_production,
    retrieve_fact_evidence,
    retrieve_single_sourced_items,
)
from supply_chain_kg.retrieval.serialize import to_jsonable

URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
USER = os.environ.get("NEO4J_TEST_USER", "neo4j")
PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")
OUT = Path("benchmark_output") / "m5_1_retrieval_demos.json"


def _summary(result) -> dict:
    d = result.to_dict() if hasattr(result, "to_dict") else result
    ctx = d.get("context") or {}
    cov = d.get("coverage") or {}
    ans = d.get("answer") or {}
    return {
        "operation": (d.get("query") or {}).get("operation"),
        "answer_found": ans.get("found"),
        "answer_keys": sorted((ans.get("payload") or {}).keys()),
        "n_facts": len(ctx.get("facts") or {}),
        "n_paths": len(ctx.get("paths") or []),
        "n_evidence": len(ctx.get("evidence") or {}),
        "n_alternate": len(ctx.get("alternate_claims") or []),
        "coverage": {
            k: cov.get(k)
            for k in (
                "answer_complete_within_scope",
                "answer_entities_total",
                "answer_entities_with_paths",
                "supporting_paths_returned",
                "supporting_paths_exhaustive",
                "max_bom_depth",
                "context_truncated",
                "provenance_availability",
                "structural_exposure_only",
                "knowledge_scope_qualification",
            )
        },
        "notes": cov.get("notes"),
        "qualifications": ans.get("qualifications"),
    }


def main() -> int:
    driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
    demos: dict = {"uri": URI, "examples": {}}
    with driver.session() as session:
        # Inventory
        n_inc = session.run("MATCH (i:Incident) RETURN count(i) AS c").single()["c"]
        n_facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        if n_facts < 1000:
            print(
                f"WARN: CanonicalFact count={n_facts}; expected M5.0 materialization (~1620). "
                "Run offline materialization if demos look empty.",
                file=sys.stderr,
            )
        demos["inventory"] = {"incidents": n_inc, "canonical_facts": n_facts}

        # Pick a documentary incident if present
        doc_inc = session.run(
            """
            MATCH (i:Incident)
            WHERE i.id STARTS WITH 'DOCINC'
            RETURN i.id AS id, i.description AS description, i.status AS status
            ORDER BY id LIMIT 5
            """
        ).data()
        demos["sample_doc_incidents"] = doc_inc
        incident_id = doc_inc[0]["id"] if doc_inc else None

        # 1. Entity lookup
        if incident_id:
            ent = retrieve_entity(session, entity_type="Incident", entity_id=incident_id)
            demos["examples"]["1_entity_documentary_incident"] = {
                **_summary(ent),
                "payload": ent.answer.payload,
            }

        # Find a facility with production
        fac_row = session.run(
            "MATCH (f:Facility)-[:PRODUCES]->(:Item) RETURN f.id AS id ORDER BY id LIMIT 1"
        ).single()
        fac_id = fac_row["id"] if fac_row else None

        # 2. Facility production + provenance
        if fac_id:
            prod = retrieve_facility_production(
                session, fac_id, context_limits=ContextLimits(include_provenance=True)
            )
            demos["examples"]["2_facility_production"] = {
                **_summary(prod),
                "facility_id": fac_id,
                "item_ids": prod.answer.payload.get("item_ids"),
                "sample_evidence_ids": list(prod.context.evidence.keys())[:5],
            }

        # Find shallow vs deep exposure
        # Prefer an incident with many pending exposed orders
        candidates = session.run(
            """
            MATCH (inc:Incident)-[:AFFECTS]->(:Facility)-[:PRODUCES]->(:Item)
            RETURN inc.id AS id ORDER BY id
            """
        ).data()
        best = None
        best_count = -1
        for row in candidates[:40]:
            iid = row["id"]
            r = retrieve_exposed_orders(
                session,
                iid,
                max_bom_depth=17,
                context_limits=ContextLimits(include_paths=False, include_provenance=False),
            )
            n = r.answer.payload.get("distinct_order_count") or 0
            if n > best_count:
                best_count = n
                best = iid
        demos["selected_exposure_incident"] = {"incident_id": best, "order_count_depth_17": best_count}

        if best:
            # 3. Shallow
            shallow = retrieve_exposed_orders(
                session,
                best,
                max_bom_depth=0,
                context_limits=ContextLimits(
                    include_paths=True, max_explained_entities=3, max_paths_per_entity=1, include_provenance=False
                ),
            )
            demos["examples"]["3_shallow_exposure"] = {
                **_summary(shallow),
                "distinct_order_count": shallow.answer.payload["distinct_order_count"],
                "order_ids_sample": shallow.answer.payload["order_ids"][:10],
            }

            # 4. Deep + diagnostics
            t0 = time.perf_counter()
            deep = retrieve_exposed_orders(
                session,
                best,
                max_bom_depth=17,
                context_limits=ContextLimits(
                    include_paths=True,
                    max_explained_entities=5,
                    max_paths_per_entity=2,
                    include_provenance=True,
                ),
            )
            total_ms = (time.perf_counter() - t0) * 1000
            serialized = json.dumps(deep.to_dict(), default=str)
            demos["examples"]["4_deep_exposure"] = {
                **_summary(deep),
                "distinct_order_count": deep.answer.payload["distinct_order_count"],
                "explained_ids": deep.context.explained_entity_ids,
                "diagnostics_ms_total": round(total_ms, 3),
                "diagnostics_ms_answer": deep.answer.payload.get("diagnostics_ms_answer"),
                "serialized_bytes": len(serialized.encode("utf-8")),
                "unique_source_records": sum(
                    1 for e in deep.context.evidence.values() if e.kind == "structured_source"
                ),
                "unique_documentary_assertions": sum(
                    1 for e in deep.context.evidence.values() if e.kind == "documentary_assertion"
                ),
                "sample_path_node_ids": deep.context.paths[0].node_ids if deep.context.paths else [],
            }

            # 5. Converging: check if any explained order has 2 paths
            multi = retrieve_exposed_orders(
                session,
                best,
                max_bom_depth=17,
                context_limits=ContextLimits(
                    include_paths=True,
                    max_explained_entities=10,
                    max_paths_per_entity=2,
                    include_provenance=False,
                ),
            )
            from collections import Counter

            counts = Counter(p.explained_entity_id for p in multi.context.paths)
            converging = [oid for oid, n in counts.items() if n > 1]
            demos["examples"]["5_converging_paths"] = {
                **_summary(multi),
                "orders_with_multiple_selected_paths": converging[:5],
                "distinct_order_count": multi.answer.payload["distinct_order_count"],
                "n_unique_facts": len(multi.context.facts),
            }

        # 6. Combined provenance: structured source + documentary decision support
        dual = session.run(
            """
            MATCH (f:CanonicalFact)<-[:PROV_SUPPORTS_FACT]-(s:ProvSourceRecord)
            MATCH (d:ProvDecision)-[:PROV_SUPPORTS_FACT]->(f)
            RETURN f.fact_id AS fact_id, f.predicate AS predicate,
                   f.subject_id AS subject_id, f.object_id AS object_id,
                   s.record_uid AS source_record_uid, d.decision_uid AS decision_uid
            LIMIT 1
            """
        ).single()
        if dual:
            evid = retrieve_fact_evidence(session, fact_id=dual["fact_id"], include_non_accepted=True)
            demos["examples"]["6_combined_provenance"] = {
                "fact": {k: dual[k] for k in dual.keys()},
                "n_evidence": evid["answer"]["payload"]["n_evidence"],
                "n_alternate": evid["answer"]["payload"]["n_alternate_claims"],
                "n_non_accepted": evid["answer"]["payload"]["n_non_accepted"],
                "evidence_kinds": sorted(
                    {e["kind"] for e in (evid["context"]["evidence"] or {}).values()}
                ),
            }

        # 7. Alternate attribute claim (attribute_conflict; prefer claimed ≠ canonical)
        conflict_ids = [
            r["fact_id"]
            for r in session.run(
                """
                MATCH (d:ProvDecision {disposition: 'attribute_conflict'})-[:PROV_RELATES_TO_FACT]->(f:CanonicalFact)
                RETURN DISTINCT f.fact_id AS fact_id ORDER BY fact_id
                """
            )
        ]
        best_conflict = None
        best_alts: list = []
        best_payload: dict | None = None
        for fid in conflict_ids:
            attr_evid = retrieve_fact_evidence(
                session,
                fact_id=fid,
                include_non_accepted=True,
                attribute_name="lead_time_days",
            )
            alts = attr_evid["context"].get("alternate_claims") or []
            differing = [
                c
                for c in alts
                if (c.get("payload") or {}).get("claimed_value")
                != (c.get("payload") or {}).get("canonical_value")
            ]
            if differing:
                best_conflict = fid
                best_alts = differing
                best_payload = attr_evid["answer"]["payload"]
                break
            if best_conflict is None and alts:
                best_conflict = fid
                best_alts = alts
                best_payload = attr_evid["answer"]["payload"]
        if best_conflict and best_payload is not None:
            demos["examples"]["7_alternate_attribute_claim"] = {
                "fact_id": best_conflict,
                "n_alternate_claims": best_payload["n_alternate_claims"],
                "n_non_accepted": best_payload["n_non_accepted"],
                "alternate_sample": [
                    {
                        "evidence_id": c["evidence_id"],
                        "supports_canonical_attribute": c.get("supports_canonical_attribute"),
                        "claimed_value": (c.get("payload") or {}).get("claimed_value"),
                        "canonical_value": (c.get("payload") or {}).get("canonical_value"),
                        "disposition": (c.get("payload") or {}).get("disposition"),
                        "document_id": (c.get("payload") or {}).get("document_id"),
                    }
                    for c in best_alts[:3]
                ],
            }

        # 8. Alternatives / single-sourced
        if best:
            alts = retrieve_alternative_sources(
                session, best, context_limits=ContextLimits(include_provenance=True)
            )
            demos["examples"]["8a_alternatives"] = {
                **_summary(alts),
                "n_items": len(alts.answer.payload.get("items") or []),
                "sample": (alts.answer.payload.get("items") or [])[:3],
            }
        single = retrieve_single_sourced_items(
            session, context_limits=ContextLimits(include_provenance=True, max_explained_entities=5)
        )
        demos["examples"]["8b_single_sourced"] = {
            **_summary(single),
            "distinct_item_count": single.answer.payload.get("distinct_item_count"),
            "sample_ids": (single.answer.payload.get("item_ids") or [])[:5],
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(to_jsonable(demos), indent=2), encoding="utf-8")
    print(json.dumps(to_jsonable(demos), indent=2))
    print(f"\nWrote {OUT}", file=sys.stderr)
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
