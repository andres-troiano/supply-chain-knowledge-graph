#!/usr/bin/env python3
"""M5.2 offline demos: hand-authored/simulated Cypher against M5.0 test graph.

No paid LLM calls. Distinguishes controlled query inputs from real generation.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

os.environ.setdefault("OPENAI_API_KEY", "")

from neo4j import GraphDatabase

from supply_chain_kg.retrieval.models import ContextLimits
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.text_to_cypher import (
    ExecutionLimits,
    KnownEntity,
    retrieve_entity_candidates,
    retrieve_text_to_cypher,
)
from supply_chain_kg.text_to_cypher.readonly_safety import READONLY_COMPOSE_SNIPPET

URI = os.environ.get("NEO4J_TEST_URI", "bolt://127.0.0.1:7688")
USER = os.environ.get("NEO4J_TEST_USER", "neo4j")
PASSWORD = os.environ.get("NEO4J_TEST_PASSWORD", "changeme-test-password")
OUT = Path("benchmark_output") / "m5_2_text_to_cypher_demos.json"

LIMITS = ExecutionLimits(allow_live_generated_execution=False)


def _summarize(result) -> dict:
    d = result.to_dict()
    return {
        "question": d["query"].get("question"),
        "generation_status": d["query"].get("generation_status"),
        "cypher": d["query"].get("cypher"),
        "parameters": d["query"].get("parameters"),
        "validation_outcome": d["coverage"].get("validation_outcome"),
        "execution_outcome": d["coverage"].get("execution_outcome"),
        "semantic_correctness": d["coverage"].get("semantic_correctness"),
        "supporting_fact_coverage": d["coverage"].get("supporting_fact_coverage"),
        "result_truncated": d["coverage"].get("result_truncated"),
        "row_count": (d["answer"].get("payload") or {}).get("row_count"),
        "rows_sample": ((d["answer"].get("payload") or {}).get("rows") or [])[:5],
        "qualifications": d["answer"].get("qualifications"),
        "notes": d["coverage"].get("notes"),
        "input_kind": "hand_authored_or_simulated",
    }


def main() -> int:
    driver = GraphDatabase.driver(URI, auth=(USER, PASSWORD))
    demos: dict = {
        "uri": URI,
        "note": "Controlled/hand-authored Cypher inputs — not real LLM generation quality.",
        "readonly_guidance": READONLY_COMPOSE_SNIPPET,
        "examples": {},
    }
    with driver.session() as session:
        n_facts = session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        demos["inventory"] = {"canonical_facts": n_facts}
        # Do not CREATE-probe the shared materialized graph by default.
        demos["readonly_probe_skipped"] = (
            "Skipped CREATE probe on shared test DB; use disposable read-only instance."
        )

        # A. Domain-equivalent
        fac = session.run(
            "MATCH (f:Facility)-[:PRODUCES]->(:Item) RETURN f.id AS id ORDER BY id LIMIT 1"
        ).single()["id"]
        r = retrieve_text_to_cypher(
            session,
            f"Which items are produced by facility {fac}?",
            known_entities=[KnownEntity(entity_type="Facility", entity_id=fac)],
            fixed_generation={
                "status": "query_generated",
                "cypher": (
                    "MATCH (f:Facility {id: $facility_id})-[rel:PRODUCES]->(i:Item) "
                    "RETURN i.id AS item_id, i.name AS item_name, rel.lead_time_days AS lead_time_days, "
                    "rel.fact_id AS fact_id ORDER BY item_id"
                ),
                "parameters": {"facility_id": fac},
            },
            source_is_model_generated=False,
            execution_limits=LIMITS,
            context_limits=ContextLimits(include_provenance=True, max_explained_entities=5),
        )
        demos["examples"]["A1_facility_production"] = _summarize(r)

        inc = session.run(
            """
            MATCH (inc:Incident)-[:AFFECTS]->(:Facility)-[:PRODUCES]->(:Item)
            RETURN inc.id AS id ORDER BY id LIMIT 1
            """
        ).single()["id"]
        # Find a deeper incident with many orders
        best = None
        best_n = -1
        for row in session.run(
            "MATCH (inc:Incident)-[:AFFECTS]->(:Facility) RETURN inc.id AS id ORDER BY id LIMIT 30"
        ):
            q = retrieve_text_to_cypher(
                session,
                "count exposed",
                fixed_generation={
                    "status": "query_generated",
                    "cypher": (
                        "MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(:Facility)"
                        "-[:PRODUCES]->(a:Item)-[:USED_IN*0..17]->(oitem:Item)"
                        "-[:REQUIRED_BY]->(o:Order {status: 'pending'}) "
                        "RETURN count(DISTINCT o.id) AS n"
                    ),
                    "parameters": {"incident_id": row["id"]},
                },
                source_is_model_generated=False,
                execution_limits=LIMITS,
                context_limits=ContextLimits(include_provenance=False),
            )
            n = (q.answer.payload.get("rows") or [{}])[0].get("n") or 0
            if n > best_n:
                best_n = n
                best = row["id"]
        demos["examples"]["A2_exposed_order_count"] = {
            "incident_id": best,
            "distinct_pending_orders": best_n,
            "input_kind": "hand_authored",
        }

        single = retrieve_text_to_cypher(
            session,
            "Which items have only one known producer?",
            fixed_generation={
                "status": "query_generated",
                "cypher": (
                    "MATCH (f:Facility)-[:PRODUCES]->(i:Item) "
                    "WITH i, count(DISTINCT f) AS n "
                    "WHERE n = 1 "
                    "RETURN i.id AS item_id ORDER BY item_id"
                ),
                "parameters": {},
            },
            source_is_model_generated=False,
            execution_limits=LIMITS,
            context_limits=ContextLimits(include_provenance=False),
        )
        demos["examples"]["A3_single_sourced"] = _summarize(single)

        # B. Compositional
        t0 = time.perf_counter()
        b1 = retrieve_text_to_cypher(
            session,
            "Suppliers with known lead times under 15 days",
            fixed_generation={
                "status": "query_generated",
                "cypher": (
                    "MATCH (s:Supplier)-[:OPERATES]->(f:Facility)-[p:PRODUCES]->(i:Item) "
                    "WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < $max_lead "
                    "RETURN DISTINCT s.id AS supplier_id, s.name AS supplier_name "
                    "ORDER BY supplier_id"
                ),
                "parameters": {"max_lead": 15},
            },
            source_is_model_generated=False,
            execution_limits=LIMITS,
            context_limits=ContextLimits(include_provenance=False),
        )
        demos["examples"]["B1_suppliers_low_lead"] = {
            **_summarize(b1),
            "execution_ms": round((time.perf_counter() - t0) * 1000, 3),
        }

        country_row = session.run(
            "MATCH (f:Facility) RETURN f.country AS country, count(*) AS c ORDER BY c DESC LIMIT 1"
        ).single()
        country = country_row["country"]
        b2 = retrieve_text_to_cypher(
            session,
            f"Customers with pending orders depending on products from facilities in {country}",
            fixed_generation={
                "status": "query_generated",
                "cypher": (
                    "MATCH (f:Facility {country: $country})-[:PRODUCES]->(prod:Item)"
                    "-[:USED_IN*0..10]->(ordered:Item)-[:REQUIRED_BY]->(o:Order {status: 'pending'})"
                    "<-[:PLACES]-(c:Customer) "
                    "RETURN DISTINCT c.id AS customer_id, c.name AS customer_name "
                    "ORDER BY customer_id"
                ),
                "parameters": {"country": country},
            },
            source_is_model_generated=False,
            execution_limits=LIMITS,
            context_limits=ContextLimits(include_provenance=False),
        )
        demos["examples"]["B2_customers_by_facility_country"] = {
            **_summarize(b2),
            "country": country,
        }

        # Aggregation without recoverable fact IDs
        b3 = retrieve_text_to_cypher(
            session,
            "How many distinct produced items exist?",
            fixed_generation={
                "status": "query_generated",
                "cypher": (
                    "MATCH (:Facility)-[:PRODUCES]->(i:Item) "
                    "RETURN count(DISTINCT i.id) AS item_count"
                ),
                "parameters": {},
                "expected_result_type": "aggregation",
            },
            source_is_model_generated=False,
            execution_limits=LIMITS,
            context_limits=ContextLimits(include_provenance=True),
        )
        demos["examples"]["B3_aggregate_no_fact_ids"] = _summarize(b3)

        # C. Ambiguous / unsupported
        cands = retrieve_entity_candidates(session, "Manchester factory production")
        demos["examples"]["C1_ambiguous_candidates"] = {
            "question": "What does the Manchester factory produce?",
            "candidates": [c.__dict__ for c in cands[:8]],
            "abstention": retrieve_text_to_cypher(
                session,
                "What does the Manchester factory produce?",
                fixed_generation={
                    "status": "ambiguous",
                    "cypher": None,
                    "parameters": {},
                    "unresolved_mentions": ["Manchester factory"],
                    "abstention_reason": "Multiple facilities may match Manchester",
                },
                source_is_model_generated=False,
                execution_limits=LIMITS,
                context_limits=ContextLimits(include_provenance=False),
            ).to_dict()["answer"],
        }
        demos["examples"]["C2_unsupported_capacity"] = _summarize(
            retrieve_text_to_cypher(
                session,
                "What is tomorrow's available production capacity?",
                fixed_generation={
                    "status": "unsupported",
                    "cypher": None,
                    "parameters": {},
                    "abstention_reason": "Available capacity is not represented in the graph",
                },
                source_is_model_generated=False,
                execution_limits=LIMITS,
                context_limits=ContextLimits(include_provenance=False),
            )
        )
        demos["examples"]["C3_unsupported_delay"] = _summarize(
            retrieve_text_to_cypher(
                session,
                "Will an exposed order actually be delayed?",
                fixed_generation={
                    "status": "unsupported",
                    "cypher": None,
                    "parameters": {},
                    "abstention_reason": "Structural exposure is not operational delay",
                },
                source_is_model_generated=False,
                execution_limits=LIMITS,
                context_limits=ContextLimits(include_provenance=False),
            )
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(to_jsonable(demos), indent=2), encoding="utf-8")
    print(json.dumps(to_jsonable(demos), indent=2)[:4000])
    print(f"\nWrote {OUT}")
    driver.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
