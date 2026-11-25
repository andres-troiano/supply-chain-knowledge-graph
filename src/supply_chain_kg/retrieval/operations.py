"""Q1–Q7 structured retrieval adapters (answer + optional context)."""

from __future__ import annotations

import time
from typing import Any

from neo4j import Session

from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.queries import (
    alternative_sources,
    customer_exposure,
    direct_dependencies,
    facility_production,
    order_exposure,
    single_source_items,
    transitive_dependencies,
)
from supply_chain_kg.retrieval.evidence import enrich_facts, ensure_fact_ref
from supply_chain_kg.retrieval.models import (
    ContextLimits,
    OperationAnswer,
    RetrievedContext,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)
from supply_chain_kg.retrieval.paths import select_dependency_paths, select_exposure_paths_for_orders

DEFAULT_BOM_DEPTH = 10


def _limits(request: RetrievalRequest) -> ContextLimits:
    return request.context or ContextLimits()


def _select_explained(ids: list[str], max_n: int | None) -> list[str]:
    ordered = sorted(ids)
    if max_n is None:
        return ordered
    return ordered[: max(0, max_n)]


def retrieve_facility_production(
    session: Session,
    facility_id: str,
    *,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.FACILITY_PRODUCTION,
        facility_id=facility_id,
        context=limits,
    )
    t0 = time.perf_counter()
    raw = facility_production(session, facility_id)
    answer_ms = (time.perf_counter() - t0) * 1000
    answer = OperationAnswer(
        operation=RetrievalOperation.FACILITY_PRODUCTION,
        found=bool(raw.get("found")),
        payload={
            "facility_id": facility_id,
            "items": raw.get("items") or [],
            "item_ids": [i["item_id"] for i in raw.get("items") or []],
            "diagnostics_ms_answer": round(answer_ms, 3),
        },
        qualifications=[
            "Null lead_time_days means unknown, not zero.",
        ],
    )
    context = RetrievedContext()
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True,
        answer_entities_total=len(answer.payload["item_ids"]),
        provenance_requested=limits.include_provenance,
        knowledge_scope_qualification="Known PRODUCES relationships in the current graph.",
    )
    if not answer.found or not limits.include_provenance:
        coverage.provenance_availability = "not_requested" if not limits.include_provenance else "not_applicable"
        return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)

    fact_ids = []
    for item in raw.get("items") or []:
        ref = ensure_fact_ref(
            session,
            context,
            predicate="PRODUCES",
            subject_id=facility_id,
            object_id=item["item_id"],
        )
        fact_ids.append(ref.fact_id)
    summary = enrich_facts(session, context, fact_ids, include_attribute="lead_time_days")
    coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
    coverage.notes.append(f"provenance_calls={summary['provenance_calls']}")
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_direct_dependencies(
    session: Session,
    item_id: str,
    *,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.DIRECT_DEPENDENCIES,
        item_id=item_id,
        context=limits,
    )
    raw = direct_dependencies(session, item_id)
    parents = raw.get("parents") or []
    answer = OperationAnswer(
        operation=RetrievalOperation.DIRECT_DEPENDENCIES,
        found=bool(raw.get("found")),
        payload={
            "item_id": item_id,
            "parents": parents,
            "parent_ids": [p["item_id"] for p in parents],
        },
        qualifications=["USED_IN direction is component → parent assembly."],
    )
    context = RetrievedContext()
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True,
        answer_entities_total=len(parents),
        provenance_requested=limits.include_provenance,
    )
    if answer.found and limits.include_provenance:
        fact_ids = []
        for p in parents:
            ref = ensure_fact_ref(
                session,
                context,
                predicate="USED_IN",
                subject_id=item_id,
                object_id=p["item_id"],
            )
            # attach quantity onto fact attributes if present
            ref.relationship_attributes.setdefault("quantity", p.get("quantity"))
            fact_ids.append(ref.fact_id)
        summary = enrich_facts(session, context, fact_ids, include_attribute="quantity")
        coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_transitive_dependencies(
    session: Session,
    item_id: str,
    *,
    max_bom_depth: int = DEFAULT_BOM_DEPTH,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.TRANSITIVE_DEPENDENCIES,
        item_id=item_id,
        max_bom_depth=max_bom_depth,
        effective_max_bom_depth=max_bom_depth,
        context=limits,
    )
    t0 = time.perf_counter()
    raw = transitive_dependencies(session, item_id, max_depth=max_bom_depth)
    answer_ms = (time.perf_counter() - t0) * 1000
    dependents = raw.get("dependents") or []
    dependent_ids = [d["item_id"] for d in dependents]
    # Answer: distinct dependents + min depth; do not require all paths
    answer_deps = [
        {
            "item_id": d["item_id"],
            "item_name": d.get("item_name"),
            "category": d.get("category"),
            "min_depth": min((p["depth"] for p in d.get("paths") or []), default=None),
            "n_paths_known_to_query": len(d.get("paths") or []),
        }
        for d in dependents
    ]
    answer = OperationAnswer(
        operation=RetrievalOperation.TRANSITIVE_DEPENDENCIES,
        found=bool(raw.get("found")),
        payload={
            "item_id": item_id,
            "max_bom_depth": max_bom_depth,
            "dependent_ids": dependent_ids,
            "dependents": answer_deps,
            "distinct_dependent_count": len(dependent_ids),
            "diagnostics_ms_answer": round(answer_ms, 3),
        },
        qualifications=[
            "Results exhaustive within max_bom_depth only.",
            "Absence beyond the bound is not proof of no deeper dependency.",
            "Answer lists distinct dependents; path lists may be truncated in context.",
        ],
    )
    context = RetrievedContext()
    explained = _select_explained(dependent_ids, limits.max_explained_entities) if limits.include_paths else []
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True if answer.found else None,
        answer_entities_total=len(dependent_ids),
        answer_entities_with_paths=0,
        max_bom_depth=max_bom_depth,
        reachability_beyond_bound_assessed=False,
        provenance_requested=limits.include_provenance,
        path_selection_policy="shortest_bfs_bounded",
        supporting_paths_exhaustive=False,
        context_truncated=bool(limits.include_paths and limits.max_explained_entities is not None and len(dependent_ids) > (limits.max_explained_entities or 0)),
        notes=[
            "Historical transitive_dependencies enumerates paths in Cypher for the answer payload's min_depth; "
            "explanatory context uses bounded BFS and does not claim all alternate paths."
        ],
    )
    if answer.found and limits.include_paths and explained:
        t1 = time.perf_counter()
        paths = select_dependency_paths(
            session,
            item_id=item_id,
            dependent_ids=explained,
            max_bom_depth=max_bom_depth,
            max_paths_per_entity=limits.max_paths_per_entity,
            context=context,
        )
        path_ms = (time.perf_counter() - t1) * 1000
        context.paths = paths
        context.explained_entity_ids = explained
        coverage.answer_entities_with_paths = len(explained)
        coverage.supporting_paths_returned = len(paths)
        coverage.notes.append(f"diagnostics_ms_paths={path_ms:.3f}")
        if limits.include_provenance:
            fact_ids = [h.fact_id for p in paths for h in p.hops if h.fact_id]
            summary = enrich_facts(session, context, fact_ids, include_attribute="quantity")
            coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
            coverage.notes.append(f"provenance_calls={summary['provenance_calls']}")
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_exposed_orders(
    session: Session,
    incident_id: str,
    *,
    max_bom_depth: int = DEFAULT_BOM_DEPTH,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.EXPOSED_ORDERS,
        incident_id=incident_id,
        max_bom_depth=max_bom_depth,
        effective_max_bom_depth=max_bom_depth,
        context=limits,
    )
    t0 = time.perf_counter()
    raw = order_exposure(session, incident_id, max_depth=max_bom_depth)
    answer_ms = (time.perf_counter() - t0) * 1000
    orders = raw.get("orders") or []
    order_ids = [o["order_id"] for o in orders]
    answer = OperationAnswer(
        operation=RetrievalOperation.EXPOSED_ORDERS,
        found=bool(raw.get("found")),
        payload={
            "incident_id": incident_id,
            "max_bom_depth": max_bom_depth,
            "distinct_order_count": len(order_ids),
            "order_ids": order_ids,
            "orders": orders,
            "diagnostics_ms_answer": round(answer_ms, 3),
        },
        qualifications=[
            "Structural exposure only; not proof of operational disruption.",
            "Incident status is not an automatic filter.",
            "Computed order set is independent of explanatory path limits.",
        ],
    )
    context = RetrievedContext()
    explained = _select_explained(order_ids, limits.max_explained_entities) if limits.include_paths else []
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True if answer.found else None,
        answer_entities_total=len(order_ids),
        answer_entities_with_paths=0,
        max_bom_depth=max_bom_depth,
        reachability_beyond_bound_assessed=False,
        provenance_requested=limits.include_provenance,
        path_selection_policy="multi_source_bfs_shortest_then_stable",
        supporting_paths_exhaustive=False,
        structural_exposure_only=True,
        context_truncated=bool(
            limits.include_paths
            and limits.max_explained_entities is not None
            and len(order_ids) > (limits.max_explained_entities or 0)
        ),
        notes=["Path enumeration is bounded; not all supporting paths are returned."],
    )
    if answer.found and limits.include_paths and explained:
        t1 = time.perf_counter()
        paths = select_exposure_paths_for_orders(
            session,
            incident_id=incident_id,
            order_ids=explained,
            max_bom_depth=max_bom_depth,
            max_paths_per_order=limits.max_paths_per_entity,
            include_customers=False,
            context=context,
        )
        path_ms = (time.perf_counter() - t1) * 1000
        context.paths = paths
        context.explained_entity_ids = explained
        coverage.answer_entities_with_paths = len({p.explained_entity_id for p in paths})
        coverage.supporting_paths_returned = len(paths)
        coverage.notes.append(f"diagnostics_ms_paths={path_ms:.3f}")
        if limits.include_provenance:
            t2 = time.perf_counter()
            fact_ids = [h.fact_id for p in paths for h in p.hops if h.fact_id]
            summary = enrich_facts(
                session,
                context,
                fact_ids,
                include_non_accepted=limits.include_non_accepted,
                include_attribute="lead_time_days",
            )
            cov_ms = (time.perf_counter() - t2) * 1000
            coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
            coverage.notes.append(
                f"diagnostics_ms_evidence={cov_ms:.3f}; provenance_calls={summary['provenance_calls']}"
            )
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_exposed_customers(
    session: Session,
    incident_id: str,
    *,
    max_bom_depth: int = DEFAULT_BOM_DEPTH,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.EXPOSED_CUSTOMERS,
        incident_id=incident_id,
        max_bom_depth=max_bom_depth,
        effective_max_bom_depth=max_bom_depth,
        context=limits,
    )
    t0 = time.perf_counter()
    raw = customer_exposure(session, incident_id, max_depth=max_bom_depth)
    answer_ms = (time.perf_counter() - t0) * 1000
    customer_ids = list(raw.get("unique_customer_ids") or [])
    order_ids = list(raw.get("unique_order_ids") or [])
    # Consistency with Q4 for equivalent scope
    q4 = order_exposure(session, incident_id, max_depth=max_bom_depth)
    q4_ids = [o["order_id"] for o in q4.get("orders") or []]
    answer = OperationAnswer(
        operation=RetrievalOperation.EXPOSED_CUSTOMERS,
        found=bool(raw.get("found")),
        payload={
            "incident_id": incident_id,
            "max_bom_depth": max_bom_depth,
            "unique_customer_ids": customer_ids,
            "unique_order_ids": order_ids,
            "distinct_customer_count": len(customer_ids),
            "distinct_order_count": len(order_ids),
            "q4_order_ids_match": sorted(order_ids) == sorted(q4_ids),
            "path_count_from_domain_query": raw.get("path_count", 0),
            "diagnostics_ms_answer": round(answer_ms, 3),
        },
        qualifications=[
            "Structural exposure only.",
            "Unique customers/orders are deduplicated despite converging paths.",
            "Domain query may enumerate many evidence_paths; retrieval context uses bounded selection.",
        ],
    )
    context = RetrievedContext()
    explained_orders = _select_explained(order_ids, limits.max_explained_entities) if limits.include_paths else []
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True if answer.found else None,
        answer_entities_total=len(customer_ids),
        answer_entities_with_paths=0,
        max_bom_depth=max_bom_depth,
        supporting_paths_exhaustive=False,
        path_selection_policy="multi_source_bfs_shortest_then_stable",
        structural_exposure_only=True,
        provenance_requested=limits.include_provenance,
        context_truncated=bool(
            limits.include_paths
            and limits.max_explained_entities is not None
            and len(order_ids) > (limits.max_explained_entities or 0)
        ),
    )
    if answer.found and limits.include_paths and explained_orders:
        paths = select_exposure_paths_for_orders(
            session,
            incident_id=incident_id,
            order_ids=explained_orders,
            max_bom_depth=max_bom_depth,
            max_paths_per_order=limits.max_paths_per_entity,
            include_customers=True,
            context=context,
        )
        context.paths = paths
        context.explained_entity_ids = explained_orders
        coverage.answer_entities_with_paths = len(explained_orders)
        coverage.supporting_paths_returned = len(paths)
        if limits.include_provenance:
            fact_ids = [h.fact_id for p in paths for h in p.hops if h.fact_id]
            summary = enrich_facts(session, context, fact_ids, include_attribute="lead_time_days")
            coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_alternative_sources(
    session: Session,
    incident_id: str,
    *,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.ALTERNATIVE_SOURCES,
        incident_id=incident_id,
        context=limits,
    )
    raw = alternative_sources(session, incident_id)
    items = raw.get("items") or []
    answer = OperationAnswer(
        operation=RetrievalOperation.ALTERNATIVE_SOURCES,
        found=bool(raw.get("found")),
        payload={"incident_id": incident_id, "items": items},
        qualifications=[
            "no_known_unaffected_alternative is absence of known alternatives, not proof none exist.",
            "Does not establish available production capacity.",
            "Unknown lead times are not ranked as zero.",
        ],
    )
    context = RetrievedContext()
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True if answer.found else None,
        answer_entities_total=len(items),
        provenance_requested=limits.include_provenance,
        knowledge_scope_qualification="Alternatives within the represented graph only.",
    )
    if answer.found and limits.include_provenance:
        fact_ids = []
        for item in items:
            for alt in item.get("alternatives") or []:
                fid = alt.get("facility_id")
                if not fid:
                    continue
                ref = ensure_fact_ref(
                    session,
                    context,
                    predicate="PRODUCES",
                    subject_id=fid,
                    object_id=item["item_id"],
                )
                fact_ids.append(ref.fact_id)
        summary = enrich_facts(session, context, fact_ids, include_attribute="lead_time_days")
        coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def retrieve_single_sourced_items(
    session: Session,
    *,
    context_limits: ContextLimits | None = None,
) -> RetrievalResult:
    limits = context_limits or ContextLimits()
    request = RetrievalRequest(
        operation=RetrievalOperation.SINGLE_SOURCED_ITEMS,
        context=limits,
    )
    raw = single_source_items(session)
    items = raw.get("items") or []
    # Optional context truncation for explained entities only
    explained = _select_explained([i["item_id"] for i in items], limits.max_explained_entities)
    answer = OperationAnswer(
        operation=RetrievalOperation.SINGLE_SOURCED_ITEMS,
        found=True,
        payload={
            "items": items,
            "item_ids": [i["item_id"] for i in items],
            "distinct_item_count": len(items),
        },
        qualifications=[
            "Single-sourcing within the represented knowledge only.",
            "Does not claim complete real-world supplier coverage.",
            "Items with zero PRODUCES edges are excluded.",
        ],
    )
    context = RetrievedContext()
    coverage = RetrievalCoverage(
        answer_complete_within_scope=True,
        answer_entities_total=len(items),
        provenance_requested=limits.include_provenance,
        context_truncated=bool(
            limits.max_explained_entities is not None and len(items) > (limits.max_explained_entities or 0)
        ),
        knowledge_scope_qualification="Exactly one known producer in the current graph.",
    )
    if limits.include_provenance:
        fact_ids = []
        for item in items:
            if item["item_id"] not in explained and limits.max_explained_entities is not None:
                continue
            ref = ensure_fact_ref(
                session,
                context,
                predicate="PRODUCES",
                subject_id=item["facility_id"],
                object_id=item["item_id"],
            )
            fact_ids.append(ref.fact_id)
        context.explained_entity_ids = explained
        summary = enrich_facts(session, context, fact_ids, include_attribute="lead_time_days")
        coverage.provenance_availability = summary["provenance_availability"]  # type: ignore[assignment]
        coverage.answer_entities_with_paths = len(explained)
    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)
