"""Versioned Text-to-Cypher prompt construction (M5.2)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from supply_chain_kg.text_to_cypher.config import PROMPT_CONFIGURATION_ID
from supply_chain_kg.text_to_cypher.models import EntityCandidate, KnownEntity
from supply_chain_kg.text_to_cypher.schema import SCHEMA_VERSION, schema_prompt_text
from supply_chain_kg.text_to_cypher.semantics import DOMAIN_SEMANTICS_VERSION, domain_semantics_prompt_text
from supply_chain_kg.text_to_cypher.validate import SUPPORTED_SUBSET_VERSION

EXAMPLES = [
    {
        "question": "What is the name of facility FAC-001?",
        "status": "query_generated",
        "cypher": "MATCH (f:Facility {id: $facility_id}) RETURN f.id AS facility_id, f.name AS name",
        "parameters": {"facility_id": "FAC-001"},
    },
    {
        "question": "Which items does facility FAC-001 produce?",
        "status": "query_generated",
        "cypher": (
            "MATCH (f:Facility {id: $facility_id})-[r:PRODUCES]->(i:Item) "
            "RETURN i.id AS item_id, i.name AS item_name, r.lead_time_days AS lead_time_days "
            "ORDER BY item_id"
        ),
        "parameters": {"facility_id": "FAC-001"},
    },
    {
        "question": "How many distinct pending orders are exposed to incident INC-001 within 10 BOM hops?",
        "status": "query_generated",
        "cypher": (
            "MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(:Facility)"
            "-[:PRODUCES]->(affected:Item)-[:USED_IN*0..10]->(ordered:Item)"
            "-[:REQUIRED_BY]->(o:Order {status: 'pending'}) "
            "RETURN count(DISTINCT o.id) AS distinct_order_count"
        ),
        "parameters": {"incident_id": "INC-001"},
        "notes": ["Use DISTINCT orders, not path counts.", "Pending filter required."],
    },
    {
        "question": "Which suppliers operate facilities that produce items with known lead times under 10 days?",
        "status": "query_generated",
        "cypher": (
            "MATCH (s:Supplier)-[:OPERATES]->(f:Facility)-[p:PRODUCES]->(i:Item) "
            "WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < $max_lead "
            "RETURN DISTINCT s.id AS supplier_id, s.name AS supplier_name "
            "ORDER BY supplier_id"
        ),
        "parameters": {"max_lead": 10},
    },
    {
        "question": "Will order ORD-001 actually be delayed by this outage?",
        "status": "unsupported",
        "abstention_reason": "Operational delay prediction is outside graph structural knowledge.",
    },
    {
        "question": "What is produced at the Manchester plant?",
        "status": "ambiguous",
        "unresolved_mentions": ["Manchester plant"],
        "notes": ["Multiple facilities may match; do not silently pick one."],
    },
]


def prompt_material_hash(prompt_configuration_id: str = PROMPT_CONFIGURATION_ID) -> str:
    material = {
        "prompt_configuration_id": prompt_configuration_id,
        "schema_version": SCHEMA_VERSION,
        "semantics_version": DOMAIN_SEMANTICS_VERSION,
        "subset_version": SUPPORTED_SUBSET_VERSION,
        "examples": EXAMPLES,
        "restrictions": _restrictions_text(),
    }
    blob = json.dumps(material, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _restrictions_text() -> str:
    return """
Query-generation restrictions:
- Output structured fields only; never free-form Cypher commentary outside the schema.
- READ-ONLY Cypher subset: MATCH, OPTIONAL MATCH, WHERE, WITH, RETURN, DISTINCT,
  aggregations, ORDER BY, LIMIT, SKIP, UNWIND, CASE, bounded variable-length paths.
- Forbidden: CREATE, MERGE, SET, REMOVE, DELETE, DETACH, FOREACH, LOAD CSV, CALL,
  subqueries, UNION, USE/database switching, PROFILE/EXPLAIN, indexes/constraints,
  administrative commands, dynamic labels/properties, unbounded [*], unlabeled nodes,
  untyped relationships, provenance labels.
- Parameterize all question-derived values with $param names; do not interpolate raw text.
- Every node pattern must include an allowed label; every relationship must be typed.
- Variable-length paths must have an explicit numeric upper bound.
- Prefer count(DISTINCT entity.id) for entity counts.
- Abstain with status unsupported/ambiguous/unresolved_entity when appropriate.
- Do not claim capacity, delay prediction, or real-world exclusivity.
""".strip()


def build_generation_messages(
    *,
    question: str,
    known_entities: list[KnownEntity] | None = None,
    candidates: list[EntityCandidate] | None = None,
    repair_feedback: str | None = None,
    max_variable_length_depth: int = 17,
) -> list[dict[str, str]]:
    known = known_entities or []
    cands = candidates or []
    system = (
        "You translate supply-chain questions into parameterized read-only Cypher "
        "for a Neo4j property graph. Follow the schema and semantics exactly. "
        "Abstain when the question cannot be answered from the graph."
    )
    user_parts = [
        schema_prompt_text(),
        "",
        domain_semantics_prompt_text(),
        "",
        _restrictions_text(),
        "",
        f"Maximum variable-length depth bound: {max_variable_length_depth}",
        "",
        "Representative examples (illustrative IDs):",
        json.dumps(EXAMPLES, indent=2),
        "",
        "Known entities (verified when provided):",
        json.dumps([k.__dict__ for k in known], indent=2),
        "",
        "Entity candidates (possible referents, not resolved facts):",
        json.dumps([c.__dict__ for c in cands], indent=2),
        "",
        f"Question: {question}",
    ]
    if repair_feedback:
        user_parts.extend(
            [
                "",
                "Previous generation failed validation. Produce a repaired query.",
                f"Diagnostic: {repair_feedback}",
            ]
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(user_parts)},
    ]


def build_prompt_bundle(
    question: str,
    *,
    known_entities: list[KnownEntity] | None = None,
    candidates: list[EntityCandidate] | None = None,
    repair_feedback: str | None = None,
    max_variable_length_depth: int = 17,
) -> dict[str, Any]:
    messages = build_generation_messages(
        question=question,
        known_entities=known_entities,
        candidates=candidates,
        repair_feedback=repair_feedback,
        max_variable_length_depth=max_variable_length_depth,
    )
    return {
        "prompt_configuration_id": PROMPT_CONFIGURATION_ID,
        "prompt_hash": prompt_material_hash(),
        "schema_version": SCHEMA_VERSION,
        "semantics_version": DOMAIN_SEMANTICS_VERSION,
        "subset_version": SUPPORTED_SUBSET_VERSION,
        "messages": messages,
    }
