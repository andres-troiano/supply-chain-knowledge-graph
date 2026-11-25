"""Canonical entity retrieval by known ID (M5.1)."""

from __future__ import annotations

from typing import Any

from neo4j import Session

from supply_chain_kg.provenance.retrieve import get_attribute_provenance
from supply_chain_kg.queries import entity_exists
from supply_chain_kg.retrieval.models import (
    ENTITY_LABELS,
    ContextLimits,
    OperationAnswer,
    RetrievedEntity,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
    RetrievedContext,
)

# Attributes commonly present; null means unknown (not defaulted).
_ATTRS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "Supplier": ("name", "country"),
    "Facility": ("name", "country", "city", "supplier_id"),
    "Item": ("name", "category"),
    "Order": ("status", "due_date", "customer_id"),
    "Customer": ("name", "country"),
    "Incident": ("type", "start_date", "status", "description"),
}


def retrieve_entity(
    session: Session,
    *,
    entity_type: str,
    entity_id: str,
    include_attribute_provenance: bool = False,
) -> RetrievalResult:
    if entity_type not in ENTITY_LABELS:
        raise ValueError(f"Unsupported entity_type: {entity_type}")

    request = RetrievalRequest(
        operation=RetrievalOperation.ENTITY,
        entity_type=entity_type,
        entity_id=entity_id,
        context=ContextLimits(include_paths=False, include_provenance=include_attribute_provenance),
    )
    if not entity_exists(session, entity_type, entity_id):
        answer = OperationAnswer(
            operation=RetrievalOperation.ENTITY,
            found=False,
            payload={"entity_type": entity_type, "entity_id": entity_id},
            qualifications=["entity_not_found"],
        )
        return RetrievalResult(
            query=request,
            answer=answer,
            coverage=RetrievalCoverage(
                answer_complete_within_scope=True,
                answer_entities_total=0,
                provenance_requested=include_attribute_provenance,
                provenance_availability="not_applicable",
                notes=["Entity identity not present in the graph."],
            ),
        )

    row = session.run(
        f"MATCH (n:{entity_type} {{id: $id}}) RETURN properties(n) AS props",
        id=entity_id,
    ).single()
    props = dict(row["props"]) if row else {}
    # Strip internal neo4j-only keys if any; keep domain properties only
    props.pop("id", None)
    expected = _ATTRS_BY_TYPE.get(entity_type, ())
    attributes: dict[str, Any] = {}
    unknown: list[str] = []
    for key in expected:
        if key in props:
            attributes[key] = props[key]
            if props[key] is None:
                unknown.append(key)
        else:
            attributes[key] = None
            unknown.append(key)
    # Include any additional non-id properties present
    for key, value in props.items():
        if key not in attributes:
            attributes[key] = value

    entity = RetrievedEntity(
        entity_id=entity_id,
        entity_type=entity_type,
        attributes=attributes,
        unknown_attributes=unknown,
        found=True,
    )
    context = RetrievedContext(entities={entity_id: entity})
    attr_prov: dict[str, Any] = {}
    availability = "not_requested"
    if include_attribute_provenance:
        availability = "none"
        for attr in expected:
            if attr in {"name", "country", "city", "category", "customer_id", "supplier_id"}:
                # Entity attribute provenance not generally covered by M4.2 AttributeFact owners
                attr_prov[attr] = {
                    "status": "unsupported_by_architecture",
                    "canonical_value": attributes.get(attr),
                }
                continue
            try:
                prov = get_attribute_provenance(
                    session,
                    owner_kind="entity",
                    owner_id=entity_id,
                    attribute_name=attr,
                )
                attr_prov[attr] = prov
                if prov.get("canonical_support") or prov.get("values"):
                    availability = "partial" if availability != "full" else "full"
            except Exception as exc:  # noqa: BLE001
                attr_prov[attr] = {"status": "error", "message": str(exc)}
        if attr_prov and availability == "none":
            # Distinguish unsupported vs empty
            if any(v.get("status") == "unsupported_by_architecture" for v in attr_prov.values()):
                availability = "partial"

    answer = OperationAnswer(
        operation=RetrievalOperation.ENTITY,
        found=True,
        payload={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "attributes": attributes,
            "unknown_attributes": unknown,
            "attribute_provenance": attr_prov or None,
        },
        qualifications=[
            "Missing attributes are unknown, not false or zero.",
            "Internal Neo4j element ids are not public identifiers.",
        ],
    )
    return RetrievalResult(
        query=request,
        answer=answer,
        context=context,
        coverage=RetrievalCoverage(
            answer_complete_within_scope=True,
            answer_entities_total=1,
            provenance_requested=include_attribute_provenance,
            provenance_availability=availability,  # type: ignore[arg-type]
        ),
    )
