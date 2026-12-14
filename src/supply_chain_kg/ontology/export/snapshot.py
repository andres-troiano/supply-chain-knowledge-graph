"""Explicit canonical snapshot representation, independent of RDF mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from supply_chain_kg.models import Dataset

ENTITY_LABELS: tuple[str, ...] = (
    "Supplier",
    "Facility",
    "Item",
    "Customer",
    "Order",
    "Incident",
)

ENTITY_TYPE_TOKENS: dict[str, str] = {
    "Supplier": "supplier",
    "Facility": "facility",
    "Item": "item",
    "Customer": "customer",
    "Order": "order",
    "Incident": "incident",
}

RELATION_TYPES: tuple[str, ...] = (
    "OPERATES",
    "PRODUCES",
    "USED_IN",
    "REQUIRED_BY",
    "PLACES",
    "AFFECTS",
)

RELATION_ENDPOINTS: dict[str, tuple[str, str]] = {
    "OPERATES": ("Supplier", "Facility"),
    "PRODUCES": ("Facility", "Item"),
    "USED_IN": ("Item", "Item"),
    "REQUIRED_BY": ("Item", "Order"),
    "PLACES": ("Customer", "Order"),
    "AFFECTS": ("Incident", "Facility"),
}

NODE_PROPERTIES: dict[str, frozenset[str]] = {
    "Supplier": frozenset({"id", "name"}),
    "Facility": frozenset({"id", "name", "country", "city"}),
    "Item": frozenset({"id", "name", "category"}),
    "Customer": frozenset({"id", "name"}),
    "Order": frozenset({"id", "status", "due_date"}),
    "Incident": frozenset({"id", "type", "status", "start_date", "description"}),
}

RELATION_PROPERTIES: dict[str, frozenset[str]] = {
    "OPERATES": frozenset({"fact_id"}),
    "PRODUCES": frozenset({"fact_id", "lead_time_days"}),
    "USED_IN": frozenset({"fact_id", "quantity"}),
    "REQUIRED_BY": frozenset({"fact_id", "quantity"}),
    "PLACES": frozenset({"fact_id"}),
    "AFFECTS": frozenset({"fact_id"}),
}

REQUIRED_NODE_PROPERTIES: dict[str, frozenset[str]] = {
    "Supplier": frozenset({"id", "name"}),
    "Facility": frozenset({"id", "name", "country", "city"}),
    "Item": frozenset({"id", "name", "category"}),
    "Customer": frozenset({"id", "name"}),
    "Order": frozenset({"id", "status", "due_date"}),
    "Incident": frozenset({"id"}),
}

OPTIONAL_NODE_PROPERTIES: dict[str, frozenset[str]] = {
    "Supplier": frozenset(),
    "Facility": frozenset(),
    "Item": frozenset(),
    "Customer": frozenset(),
    "Order": frozenset(),
    "Incident": frozenset({"type", "status", "start_date", "description"}),
}

PROVENANCE_LABELS: frozenset[str] = frozenset(
    {
        "CanonicalFact",
        "AttributeFact",
        "ProvDocument",
        "ProvAssertion",
        "ProvDecision",
        "ProvSourceRecord",
    }
)


@dataclass(frozen=True)
class CanonicalEntity:
    label: str
    canonical_id: str
    attributes: dict[str, Any]


@dataclass(frozen=True)
class CanonicalRelationship:
    predicate: str
    subject_label: str
    subject_id: str
    object_label: str
    object_id: str
    attributes: dict[str, Any]
    fact_id: str | None = None


@dataclass
class CanonicalSnapshot:
    world_id: str
    snapshot_id: str
    source_description: str
    entities: list[CanonicalEntity] = field(default_factory=list)
    relationships: list[CanonicalRelationship] = field(default_factory=list)
    provenance_present: bool = False
    construction_policy_version: str | None = None
    extraction_assumptions: tuple[str, ...] = ()
    warnings: list[str] = field(default_factory=list)

    def entities_by_label(self) -> dict[str, list[CanonicalEntity]]:
        grouped: dict[str, list[CanonicalEntity]] = {label: [] for label in ENTITY_LABELS}
        for entity in self.entities:
            grouped[entity.label].append(entity)
        return grouped

    def relationships_by_predicate(self) -> dict[str, list[CanonicalRelationship]]:
        grouped: dict[str, list[CanonicalRelationship]] = {
            pred: [] for pred in RELATION_TYPES
        }
        for rel in self.relationships:
            grouped[rel.predicate].append(rel)
        return grouped


def snapshot_from_dataset(
    dataset: Dataset,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
    fact_ids: dict[tuple[str, str, str], str] | None = None,
) -> CanonicalSnapshot:
    """Build a snapshot from a validated Dataset.

    This is an independent structured representation. It is not a Neo4j
    extraction and must not be reported as verification of the live
    extraction boundary.
    """
    entities: list[CanonicalEntity] = []
    for row in dataset.suppliers:
        entities.append(
            CanonicalEntity("Supplier", row.id, {"id": row.id, "name": row.name})
        )
    for row in dataset.facilities:
        entities.append(
            CanonicalEntity(
                "Facility",
                row.id,
                {
                    "id": row.id,
                    "name": row.name,
                    "country": row.country,
                    "city": row.city,
                },
            )
        )
    for row in dataset.items:
        entities.append(
            CanonicalEntity(
                "Item",
                row.id,
                {"id": row.id, "name": row.name, "category": row.category.value},
            )
        )
    for row in dataset.customers:
        entities.append(
            CanonicalEntity("Customer", row.id, {"id": row.id, "name": row.name})
        )
    for row in dataset.orders:
        entities.append(
            CanonicalEntity(
                "Order",
                row.id,
                {
                    "id": row.id,
                    "status": row.status.value,
                    "due_date": row.due_date,
                },
            )
        )
    for row in dataset.incidents:
        attrs: dict[str, Any] = {"id": row.id}
        if row.type is not None:
            attrs["type"] = row.type.value
        if row.status is not None:
            attrs["status"] = row.status.value
        if row.start_date is not None:
            attrs["start_date"] = row.start_date
        if row.description is not None:
            attrs["description"] = row.description
        entities.append(CanonicalEntity("Incident", row.id, attrs))

    relationships: list[CanonicalRelationship] = []
    ids = fact_ids or {}

    def _fact(pred: str, subj: str, obj: str) -> str | None:
        return ids.get((pred, subj, obj))

    for row in dataset.facilities:
        relationships.append(
            CanonicalRelationship(
                "OPERATES",
                "Supplier",
                row.supplier_id,
                "Facility",
                row.id,
                {},
                _fact("OPERATES", row.supplier_id, row.id),
            )
        )
    for row in dataset.produces:
        attrs = {}
        if row.lead_time_days is not None:
            attrs["lead_time_days"] = row.lead_time_days
        relationships.append(
            CanonicalRelationship(
                "PRODUCES",
                "Facility",
                row.facility_id,
                "Item",
                row.item_id,
                attrs,
                _fact("PRODUCES", row.facility_id, row.item_id),
            )
        )
    for row in dataset.used_in:
        relationships.append(
            CanonicalRelationship(
                "USED_IN",
                "Item",
                row.constituent_item_id,
                "Item",
                row.parent_item_id,
                {"quantity": float(row.quantity)},
                _fact("USED_IN", row.constituent_item_id, row.parent_item_id),
            )
        )
    for row in dataset.order_items:
        relationships.append(
            CanonicalRelationship(
                "REQUIRED_BY",
                "Item",
                row.item_id,
                "Order",
                row.order_id,
                {"quantity": float(row.quantity)},
                _fact("REQUIRED_BY", row.item_id, row.order_id),
            )
        )
    for row in dataset.orders:
        relationships.append(
            CanonicalRelationship(
                "PLACES",
                "Customer",
                row.customer_id,
                "Order",
                row.id,
                {},
                _fact("PLACES", row.customer_id, row.id),
            )
        )
    for row in dataset.incident_facilities:
        relationships.append(
            CanonicalRelationship(
                "AFFECTS",
                "Incident",
                row.incident_id,
                "Facility",
                row.facility_id,
                {},
                _fact("AFFECTS", row.incident_id, row.facility_id),
            )
        )

    return CanonicalSnapshot(
        world_id=world_id,
        snapshot_id=snapshot_id,
        source_description=source_description,
        entities=entities,
        relationships=relationships,
        provenance_present=bool(ids),
        extraction_assumptions=(
            "Structured Dataset snapshot. Not a live Neo4j extraction.",
        ),
    )


def date_to_iso(value: date) -> str:
    return value.isoformat()
