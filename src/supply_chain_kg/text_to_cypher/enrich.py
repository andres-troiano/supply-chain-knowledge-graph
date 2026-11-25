"""Optional evidence enrichment for Text-to-Cypher results (M5.2)."""

from __future__ import annotations

from typing import Any

from neo4j import Session

from supply_chain_kg.retrieval.evidence import enrich_facts, ensure_fact_ref
from supply_chain_kg.retrieval.models import ContextLimits, RetrievedContext
from supply_chain_kg.text_to_cypher.models import ExecutionReport


def enrich_execution_context(
    session: Session,
    execution: ExecutionReport,
    *,
    context_limits: ContextLimits | None = None,
) -> tuple[RetrievedContext, dict[str, Any]]:
    """Enrich recoverable canonical identities without changing the answer rows."""
    limits = context_limits or ContextLimits()
    context = RetrievedContext()
    summary: dict[str, Any] = {
        "supporting_fact_coverage": "not_established",
        "n_fact_ids": 0,
        "provenance_calls": 0,
    }
    if not limits.include_provenance:
        summary["supporting_fact_coverage"] = "not_applicable"
        return context, summary

    fact_ids: list[str] = []
    for row in execution.rows:
        for value in row.values():
            fact_ids.extend(_extract_fact_ids(value))
            _maybe_register_entities(context, value)

    # Dedup before provenance
    unique = sorted({fid for fid in fact_ids if fid})
    summary["n_fact_ids"] = len(unique)
    if not unique:
        # Aggregation / scalar results often have no recoverable fact IDs
        summary["supporting_fact_coverage"] = "not_established"
        summary["note"] = (
            "No canonical fact identities recovered from result rows; "
            "computational trace remains in the executed query."
        )
        return context, summary

    # Verify facts exist; collect refs
    for fid in unique[: max(0, (limits.max_explained_entities or 10) * 5)]:
        # Prefer lookup by stored fact_id when present on edges — ensure_fact_ref needs endpoints.
        # For free-form results we only enrich when we also have predicate endpoints, else skip.
        row = session.run(
            """
            MATCH (f:CanonicalFact {fact_id: $fid})
            RETURN f.predicate AS predicate, f.subject_id AS subject_id, f.object_id AS object_id
            """,
            fid=fid,
        ).single()
        if row is None:
            continue
        ensure_fact_ref(
            session,
            context,
            predicate=row["predicate"],
            subject_id=row["subject_id"],
            object_id=row["object_id"],
            fact_id=fid,
        )

    if context.facts and limits.include_provenance:
        e = enrich_facts(
            session,
            context,
            list(context.facts.keys()),
            include_non_accepted=limits.include_non_accepted,
            include_attribute="lead_time_days",
        )
        summary["provenance_calls"] = e.get("provenance_calls", 0)
        summary["provenance_availability"] = e.get("provenance_availability")
        summary["supporting_fact_coverage"] = "partial"
    return context, summary


def _extract_fact_ids(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, dict):
        fid = value.get("fact_id")
        if isinstance(fid, str) and fid:
            out.append(fid)
        for v in value.values():
            out.extend(_extract_fact_ids(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(_extract_fact_ids(v))
    elif isinstance(value, str) and value.startswith("FACT-"):
        out.append(value)
    return out


def _maybe_register_entities(context: RetrievedContext, value: Any) -> None:
    from supply_chain_kg.retrieval.models import RetrievedEntity

    if isinstance(value, dict):
        if value.get("entity_id") and value.get("entity_type"):
            eid = value["entity_id"]
            if eid not in context.entities:
                context.entities[eid] = RetrievedEntity(
                    entity_id=eid,
                    entity_type=value["entity_type"],
                    attributes=dict(value.get("attributes") or {}),
                )
        for v in value.values():
            _maybe_register_entities(context, v)
    elif isinstance(value, list):
        for v in value:
            _maybe_register_entities(context, v)
