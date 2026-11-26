"""Multi-seed orchestration over M5.1 structured retrieval operations."""

from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any

from neo4j import Session

from supply_chain_kg.retrieval.evidence import enrich_facts, retrieve_fact_evidence
from supply_chain_kg.retrieval.models import (
    ContextLimits,
    OperationAnswer,
    RetrievedContext,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalResult,
)
from supply_chain_kg.retrieval.operations import (
    DEFAULT_BOM_DEPTH,
    retrieve_alternative_sources,
    retrieve_direct_dependencies,
    retrieve_exposed_customers,
    retrieve_exposed_orders,
    retrieve_facility_production,
    retrieve_transitive_dependencies,
)
from supply_chain_kg.retrieval.entities import retrieve_entity
from supply_chain_kg.semantic.models import CanonicalSeed, StructuralOperation


def _answer_only_limits() -> ContextLimits:
    return ContextLimits(
        include_paths=False,
        include_provenance=False,
        include_non_accepted=False,
        max_explained_entities=0,
        max_paths_per_entity=1,
    )


def _run_single_seed(
    session: Session,
    operation: StructuralOperation,
    seed: CanonicalSeed,
    *,
    max_bom_depth: int,
    context_limits: ContextLimits,
) -> RetrievalResult:
    if operation is StructuralOperation.FACILITY_PRODUCTION:
        return retrieve_facility_production(
            session, seed.entity_id, context_limits=context_limits
        )
    if operation is StructuralOperation.DIRECT_DEPENDENCIES:
        return retrieve_direct_dependencies(
            session, seed.entity_id, context_limits=context_limits
        )
    if operation is StructuralOperation.TRANSITIVE_DEPENDENCIES:
        return retrieve_transitive_dependencies(
            session,
            seed.entity_id,
            max_bom_depth=max_bom_depth,
            context_limits=context_limits,
        )
    if operation is StructuralOperation.EXPOSED_ORDERS:
        return retrieve_exposed_orders(
            session,
            seed.entity_id,
            max_bom_depth=max_bom_depth,
            context_limits=context_limits,
        )
    if operation is StructuralOperation.EXPOSED_CUSTOMERS:
        return retrieve_exposed_customers(
            session,
            seed.entity_id,
            max_bom_depth=max_bom_depth,
            context_limits=context_limits,
        )
    if operation is StructuralOperation.ALTERNATIVE_SOURCES:
        # Q6: seeded by incident_id
        return retrieve_alternative_sources(
            session, seed.entity_id, context_limits=context_limits
        )
    if operation is StructuralOperation.SEMANTIC_ENTITY_DISCOVERY:
        return retrieve_entity(
            session, entity_type=seed.entity_type, entity_id=seed.entity_id
        )
    if operation is StructuralOperation.FACT_EVIDENCE:
        from supply_chain_kg.retrieval.models import RetrievalRequest

        payloads = []
        for fid in seed.matched_fact_ids:
            payloads.append(
                retrieve_fact_evidence(session, fact_id=fid, include_non_accepted=True)
            )
        return RetrievalResult(
            query=RetrievalRequest(
                operation=RetrievalOperation.FACT_EVIDENCE,
                fact_id=seed.matched_fact_ids[0] if seed.matched_fact_ids else None,
                entity_type=seed.entity_type,
                entity_id=seed.entity_id,
            ),
            answer=OperationAnswer(
                operation=RetrievalOperation.FACT_EVIDENCE,
                found=bool(payloads) or bool(seed.entity_id),
                payload={"fact_evidence": payloads, "seed": asdict(seed)},
            ),
            coverage=RetrievalCoverage(
                answer_complete_within_scope=True,
                provenance_requested=True,
                provenance_availability="partial" if payloads else "none",
            ),
        )
    raise ValueError(f"unsupported expansion operation: {operation}")


def _union_id_list(*lists: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for lst in lists:
        for x in lst:
            if x not in seen:
                seen.add(x)
                out.append(x)
    return sorted(out)


def aggregate_seed_answers(
    per_seed: list[dict[str, Any]],
    operation: StructuralOperation,
) -> dict[str, Any]:
    """Operation-specific aggregation by canonical identities (not summed counts)."""
    if operation is StructuralOperation.EXPOSED_ORDERS:
        all_orders: list[str] = []
        for row in per_seed:
            payload = (row.get("answer") or {}).get("payload") or {}
            all_orders.extend(payload.get("order_ids") or [])
        uniq = _union_id_list(all_orders)
        return {
            "operation": operation.value,
            "distinct_order_ids": uniq,
            "distinct_order_count": len(uniq),
            "per_seed": per_seed,
        }
    if operation is StructuralOperation.EXPOSED_CUSTOMERS:
        all_cust: list[str] = []
        for row in per_seed:
            payload = (row.get("answer") or {}).get("payload") or {}
            all_cust.extend(payload.get("customer_ids") or [])
        uniq = _union_id_list(all_cust)
        return {
            "operation": operation.value,
            "distinct_customer_ids": uniq,
            "distinct_customer_count": len(uniq),
            "per_seed": per_seed,
        }
    if operation is StructuralOperation.FACILITY_PRODUCTION:
        items: list[str] = []
        for row in per_seed:
            payload = (row.get("answer") or {}).get("payload") or {}
            items.extend(payload.get("item_ids") or [])
        return {
            "operation": operation.value,
            "distinct_item_ids": _union_id_list(items),
            "per_seed": per_seed,
        }
    if operation in (
        StructuralOperation.DIRECT_DEPENDENCIES,
        StructuralOperation.TRANSITIVE_DEPENDENCIES,
    ):
        deps: list[str] = []
        for row in per_seed:
            payload = (row.get("answer") or {}).get("payload") or {}
            deps.extend(payload.get("dependent_ids") or payload.get("item_ids") or [])
        return {
            "operation": operation.value,
            "distinct_dependent_ids": _union_id_list(deps),
            "per_seed": per_seed,
        }
    if operation is StructuralOperation.ALTERNATIVE_SOURCES:
        # Preserve per-incident item alternative payloads; union item ids when present
        item_ids: list[str] = []
        for row in per_seed:
            payload = (row.get("answer") or {}).get("payload") or {}
            for it in payload.get("items") or []:
                if isinstance(it, dict) and it.get("item_id"):
                    item_ids.append(it["item_id"])
                elif isinstance(it, str):
                    item_ids.append(it)
        return {
            "operation": operation.value,
            "distinct_item_ids": _union_id_list(item_ids),
            "per_seed": per_seed,
        }
    if operation is StructuralOperation.SEMANTIC_ENTITY_DISCOVERY:
        return {
            "operation": operation.value,
            "entities": [
                {
                    "entity_type": r["seed"]["entity_type"],
                    "entity_id": r["seed"]["entity_id"],
                    "found": (r.get("answer") or {}).get("found"),
                }
                for r in per_seed
            ],
            "per_seed": per_seed,
        }
    return {"operation": operation.value, "per_seed": per_seed}


def expand_seeds(
    session: Session,
    seeds: list[CanonicalSeed],
    operation: StructuralOperation,
    *,
    max_bom_depth: int | None = None,
    include_paths: bool = True,
    include_provenance: bool = True,
    include_non_accepted: bool = True,
    max_explained_entities: int | None = 10,
    max_paths_per_entity: int = 1,
) -> dict[str, Any]:
    """Two-pass expansion: answer-only for all seeds, then bounded global context."""
    depth = DEFAULT_BOM_DEPTH if max_bom_depth is None else max_bom_depth
    diagnostics: dict[str, Any] = {}

    if operation is StructuralOperation.CLAIM_RETRIEVAL:
        return {
            "aggregated_answer": {
                "operation": operation.value,
                "claim_retrieval_only": True,
                "note": "No positive structural expansion requested.",
            },
            "per_seed_results": [],
            "context": RetrievedContext(),
            "coverage": RetrievalCoverage(
                answer_complete_within_scope=True,
                provenance_requested=False,
                notes=["claim_retrieval_without_expansion"],
            ),
            "diagnostics": {"answer_ms": 0.0, "context_ms": 0.0},
        }

    # Pass 1: answers only
    t0 = time.perf_counter()
    per_seed: list[dict[str, Any]] = []
    answer_results: list[RetrievalResult] = []
    for seed in seeds:
        result = _run_single_seed(
            session,
            operation,
            seed,
            max_bom_depth=depth,
            context_limits=_answer_only_limits(),
        )
        answer_results.append(result)
        per_seed.append(
            {
                "seed": asdict(seed),
                "answer": asdict(result.answer),
                "found": result.answer.found,
            }
        )
    diagnostics["answer_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    aggregated = aggregate_seed_answers(per_seed, operation)

    # Pass 2: global context for a bounded subset of seeds/results
    context = RetrievedContext()
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True,
        answer_entities_total=None,
        provenance_requested=include_provenance,
        context_truncated=False,
        notes=[
            "Structural answers computed independently of explanatory context limits.",
            "Semantic seed recall is unknown; structural completeness is conditional on selected seeds.",
        ],
    )
    t1 = time.perf_counter()
    if include_paths or include_provenance:
        # Select seeds for explanation (stable order)
        explain_seeds = list(seeds)
        if max_explained_entities is not None:
            explain_seeds = explain_seeds[: max(0, max_explained_entities)]
            if len(seeds) > len(explain_seeds):
                coverage.context_truncated = True
        ctx_limits = ContextLimits(
            include_paths=include_paths,
            include_provenance=include_provenance,
            include_non_accepted=include_non_accepted,
            max_explained_entities=max_explained_entities,
            max_paths_per_entity=max_paths_per_entity,
        )
        for seed in explain_seeds:
            detailed = _run_single_seed(
                session,
                operation,
                seed,
                max_bom_depth=depth,
                context_limits=ctx_limits,
            )
            # Merge context with dedupe
            for eid, ent in detailed.context.entities.items():
                context.entities.setdefault(eid, ent)
            for fid, fact in detailed.context.facts.items():
                context.facts.setdefault(fid, fact)
            context.paths.extend(detailed.context.paths)
            for evid_id, evid in detailed.context.evidence.items():
                context.evidence.setdefault(evid_id, evid)
            context.alternate_claims.extend(detailed.context.alternate_claims)
            context.non_accepted_claims.extend(detailed.context.non_accepted_claims)
            for eid in detailed.context.explained_entity_ids:
                if eid not in context.explained_entity_ids:
                    context.explained_entity_ids.append(eid)
            if detailed.coverage.provenance_availability not in (None, "not_requested"):
                coverage.provenance_availability = detailed.coverage.provenance_availability
        # Deduplicate alternate/non-accepted by evidence_id
        context.alternate_claims = _dedupe_evidence(context.alternate_claims)
        context.non_accepted_claims = _dedupe_evidence(context.non_accepted_claims)
        coverage.supporting_paths_returned = len(context.paths)
        coverage.answer_entities_with_paths = len(
            {p.explained_entity_id for p in context.paths if p.explained_entity_id}
        )
    diagnostics["context_ms"] = round((time.perf_counter() - t1) * 1000, 3)

    # Optional: enrich matched fact ids across seeds once
    if include_provenance:
        fact_ids: list[str] = []
        for seed in seeds:
            fact_ids.extend(seed.matched_fact_ids)
        fact_ids = sorted(set(fact_ids))
        if fact_ids:
            t2 = time.perf_counter()
            summary = enrich_facts(
                session,
                context,
                fact_ids,
                include_non_accepted=include_non_accepted,
            )
            diagnostics["evidence_ms"] = round((time.perf_counter() - t2) * 1000, 3)
            coverage.provenance_availability = summary.get(  # type: ignore[assignment]
                "provenance_availability", coverage.provenance_availability
            )
            coverage.notes.append(f"provenance_calls={summary.get('provenance_calls')}")

    return {
        "aggregated_answer": aggregated,
        "per_seed_results": per_seed,
        "context": context,
        "coverage": coverage,
        "diagnostics": diagnostics,
    }


def _dedupe_evidence(records: list[Any]) -> list[Any]:
    seen: set[str] = set()
    out: list[Any] = []
    for r in records:
        eid = getattr(r, "evidence_id", None) or (r.get("evidence_id") if isinstance(r, dict) else None)
        key = str(eid) if eid is not None else repr(r)
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out
