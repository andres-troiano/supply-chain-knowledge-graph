"""Public M5.1 structured retrieval interface (read-only)."""

from __future__ import annotations

from neo4j import Session

from supply_chain_kg.retrieval.entities import retrieve_entity
from supply_chain_kg.retrieval.evidence import retrieve_fact_evidence
from supply_chain_kg.retrieval.models import ContextLimits, RetrievalOperation, RetrievalResult
from supply_chain_kg.retrieval.operations import (
    DEFAULT_BOM_DEPTH,
    retrieve_alternative_sources,
    retrieve_direct_dependencies,
    retrieve_exposed_customers,
    retrieve_exposed_orders,
    retrieve_facility_production,
    retrieve_single_sourced_items,
    retrieve_transitive_dependencies,
)


def retrieve(
    session: Session,
    operation: RetrievalOperation | str,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    facility_id: str | None = None,
    item_id: str | None = None,
    incident_id: str | None = None,
    fact_id: str | None = None,
    predicate: str | None = None,
    subject_id: str | None = None,
    object_id: str | None = None,
    max_bom_depth: int | None = None,
    include_paths: bool = True,
    include_provenance: bool = True,
    include_non_accepted: bool = False,
    max_explained_entities: int | None = 10,
    max_paths_per_entity: int = 1,
    include_attribute_provenance: bool = False,
) -> RetrievalResult | dict:
    """Dispatch a structured retrieval request.

    Returns ``RetrievalResult`` for domain operations and a JSON-ready dict for
    ``fact_evidence`` (already serialized for convenience).
    """
    op = RetrievalOperation(operation)
    limits = ContextLimits(
        include_paths=include_paths,
        include_provenance=include_provenance,
        include_non_accepted=include_non_accepted,
        max_explained_entities=max_explained_entities,
        max_paths_per_entity=max_paths_per_entity,
    )
    depth = DEFAULT_BOM_DEPTH if max_bom_depth is None else max_bom_depth

    if op is RetrievalOperation.ENTITY:
        if not entity_type or not entity_id:
            raise ValueError("entity retrieval requires entity_type and entity_id")
        return retrieve_entity(
            session,
            entity_type=entity_type,
            entity_id=entity_id,
            include_attribute_provenance=include_attribute_provenance,
        )
    if op is RetrievalOperation.FACILITY_PRODUCTION:
        if not facility_id:
            raise ValueError("facility_id required")
        return retrieve_facility_production(session, facility_id, context_limits=limits)
    if op is RetrievalOperation.DIRECT_DEPENDENCIES:
        if not item_id:
            raise ValueError("item_id required")
        return retrieve_direct_dependencies(session, item_id, context_limits=limits)
    if op is RetrievalOperation.TRANSITIVE_DEPENDENCIES:
        if not item_id:
            raise ValueError("item_id required")
        return retrieve_transitive_dependencies(
            session, item_id, max_bom_depth=depth, context_limits=limits
        )
    if op is RetrievalOperation.EXPOSED_ORDERS:
        if not incident_id:
            raise ValueError("incident_id required")
        return retrieve_exposed_orders(
            session, incident_id, max_bom_depth=depth, context_limits=limits
        )
    if op is RetrievalOperation.EXPOSED_CUSTOMERS:
        if not incident_id:
            raise ValueError("incident_id required")
        return retrieve_exposed_customers(
            session, incident_id, max_bom_depth=depth, context_limits=limits
        )
    if op is RetrievalOperation.ALTERNATIVE_SOURCES:
        if not incident_id:
            raise ValueError("incident_id required")
        return retrieve_alternative_sources(session, incident_id, context_limits=limits)
    if op is RetrievalOperation.SINGLE_SOURCED_ITEMS:
        return retrieve_single_sourced_items(session, context_limits=limits)
    if op is RetrievalOperation.FACT_EVIDENCE:
        return retrieve_fact_evidence(
            session,
            fact_id=fact_id,
            predicate=predicate,
            subject_id=subject_id,
            object_id=object_id,
            include_non_accepted=include_non_accepted,
        )
    raise ValueError(f"unsupported operation: {op}")


