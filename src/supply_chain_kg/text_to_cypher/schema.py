"""Versioned canonical domain schema for Text-to-Cypher (M5.2).

Derived from models.py + ingestion.py. Provenance / evaluation labels are
intentionally excluded from the freely queryable surface.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from supply_chain_kg.models import (
    IncidentStatus,
    IncidentType,
    ItemCategory,
    OrderStatus,
)

SCHEMA_VERSION = "m5.2-canonical-schema-1.0.0"

# Labels written by ingestion for the canonical graph
ENTITY_LABELS: frozenset[str] = frozenset(
    {"Supplier", "Facility", "Item", "Customer", "Order", "Incident"}
)

# Labels that must never appear in generated queries
DISALLOWED_LABELS: frozenset[str] = frozenset(
    {
        "ProvDocument",
        "ProvAssertion",
        "ProvDecision",
        "CanonicalFact",
        "AttributeFact",
        "ProvSourceRecord",
    }
)

DISALLOWED_RELATIONSHIP_TYPES: frozenset[str] = frozenset(
    {
        "PROV_HAS_ASSERTION",
        "PROV_HAS_DECISION",
        "PROV_HAS_ATTRIBUTE",
        "PROV_SUPPORTS_FACT",
        "PROV_RELATES_TO_FACT",
        "PROV_NEGATES_FACT",
        "PROV_SUPPORTS_ATTRIBUTE",
    }
)


@dataclass(frozen=True)
class PropertySpec:
    name: str
    value_type: str  # string | int | float | date | enum | boolean
    optional: bool = False
    enum_values: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class EntitySpec:
    label: str
    identity_property: str
    properties: tuple[PropertySpec, ...]


@dataclass(frozen=True)
class RelationshipSpec:
    type: str
    source_label: str
    target_label: str
    properties: tuple[PropertySpec, ...] = ()
    notes: str = ""


ENTITY_SPECS: tuple[EntitySpec, ...] = (
    EntitySpec(
        label="Supplier",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec("name", "string"),
        ),
    ),
    EntitySpec(
        label="Facility",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec("name", "string"),
            PropertySpec("country", "string"),
            PropertySpec("city", "string"),
        ),
    ),
    EntitySpec(
        label="Item",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec("name", "string"),
            PropertySpec(
                "category",
                "enum",
                enum_values=tuple(c.value for c in ItemCategory),
            ),
        ),
    ),
    EntitySpec(
        label="Customer",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec("name", "string"),
        ),
    ),
    EntitySpec(
        label="Order",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec(
                "status",
                "enum",
                enum_values=tuple(s.value for s in OrderStatus),
            ),
            PropertySpec("due_date", "date"),
        ),
    ),
    EntitySpec(
        label="Incident",
        identity_property="id",
        properties=(
            PropertySpec("id", "string"),
            PropertySpec(
                "type",
                "enum",
                optional=True,
                enum_values=tuple(t.value for t in IncidentType),
                notes="Optional (M4.1); null means unknown, not a default type.",
            ),
            PropertySpec(
                "start_date",
                "date",
                optional=True,
                notes="Optional; null means unknown.",
            ),
            PropertySpec(
                "status",
                "enum",
                optional=True,
                enum_values=tuple(s.value for s in IncidentStatus),
                notes="Optional; not an automatic filter for structural exposure.",
            ),
            PropertySpec(
                "description",
                "string",
                optional=True,
                notes="Original event description when available.",
            ),
        ),
    ),
)

RELATIONSHIP_SPECS: tuple[RelationshipSpec, ...] = (
    RelationshipSpec("OPERATES", "Supplier", "Facility"),
    RelationshipSpec(
        "PRODUCES",
        "Facility",
        "Item",
        properties=(
            PropertySpec(
                "lead_time_days",
                "int",
                optional=True,
                notes="Non-negative integer days when known; null means unknown, not zero.",
            ),
            PropertySpec(
                "fact_id",
                "string",
                optional=True,
                notes="May be present when provenance-materialized; not required for domain queries.",
            ),
        ),
    ),
    RelationshipSpec(
        "USED_IN",
        "Item",
        "Item",
        properties=(
            PropertySpec("quantity", "float"),
            PropertySpec("fact_id", "string", optional=True),
        ),
        notes="Direction: constituent/component → parent/downstream assembly.",
    ),
    RelationshipSpec(
        "REQUIRED_BY",
        "Item",
        "Order",
        properties=(
            PropertySpec("quantity", "float"),
            PropertySpec("fact_id", "string", optional=True),
        ),
    ),
    RelationshipSpec(
        "PLACES",
        "Customer",
        "Order",
        properties=(PropertySpec("fact_id", "string", optional=True),),
    ),
    RelationshipSpec(
        "AFFECTS",
        "Incident",
        "Facility",
        properties=(PropertySpec("fact_id", "string", optional=True),),
        notes="Historical AFFECTS retained even when incident is resolved.",
    ),
)

RELATIONSHIP_TYPES: frozenset[str] = frozenset(r.type for r in RELATIONSHIP_SPECS)

# Property names allowed in generated queries (union of entity + relationship props)
ALLOWED_PROPERTIES: frozenset[str] = frozenset(
    {p.name for e in ENTITY_SPECS for p in e.properties}
    | {p.name for r in RELATIONSHIP_SPECS for p in r.properties}
)

CONVENTIONS: dict[str, str] = {
    "dates": "ISO calendar dates on Order.due_date and Incident.start_date (Neo4j Date).",
    "lead_time_units": "PRODUCES.lead_time_days is an integer count of days when known.",
    "identity": "Stable public identifiers are the `id` string properties, never Neo4j element ids.",
    "order_status_pending": "Pending-order questions must filter Order.status = 'pending'.",
}


def entity_properties(label: str) -> frozenset[str]:
    for spec in ENTITY_SPECS:
        if spec.label == label:
            return frozenset(p.name for p in spec.properties)
    return frozenset()


def relationship_endpoints(rel_type: str) -> tuple[str, str] | None:
    for spec in RELATIONSHIP_SPECS:
        if spec.type == rel_type:
            return spec.source_label, spec.target_label
    return None


def schema_document() -> dict[str, Any]:
    """JSON-serializable schema for prompts and tests."""
    return {
        "schema_version": SCHEMA_VERSION,
        "entities": [
            {
                "label": e.label,
                "identity_property": e.identity_property,
                "properties": [asdict(p) for p in e.properties],
            }
            for e in ENTITY_SPECS
        ],
        "relationships": [
            {
                "type": r.type,
                "source_label": r.source_label,
                "target_label": r.target_label,
                "properties": [asdict(p) for p in r.properties],
                "notes": r.notes,
            }
            for r in RELATIONSHIP_SPECS
        ],
        "disallowed_labels": sorted(DISALLOWED_LABELS),
        "disallowed_relationship_types": sorted(DISALLOWED_RELATIONSHIP_TYPES),
        "conventions": CONVENTIONS,
    }


def schema_prompt_text() -> str:
    lines = [
        f"Canonical graph schema version: {SCHEMA_VERSION}",
        "Only the following labels and relationship types may appear in Cypher.",
        "",
        "Entities:",
    ]
    for e in ENTITY_SPECS:
        props = ", ".join(
            f"{p.name}:{p.value_type}{'?' if p.optional else ''}"
            + (f"{{{','.join(p.enum_values)}}}" if p.enum_values else "")
            for p in e.properties
        )
        lines.append(f"- (:{e.label} {{{props}}})")
    lines.append("")
    lines.append("Relationships (canonical direction):")
    for r in RELATIONSHIP_SPECS:
        props = ""
        if r.properties:
            props = " {" + ", ".join(
                f"{p.name}:{p.value_type}{'?' if p.optional else ''}" for p in r.properties
            ) + "}"
        lines.append(f"- (:{r.source_label})-[:{r.type}{props}]->(:{r.target_label})")
        if r.notes:
            lines.append(f"  note: {r.notes}")
    lines.append("")
    lines.append("Do not query provenance, CanonicalFact, AttributeFact, or evaluation labels.")
    for k, v in CONVENTIONS.items():
        lines.append(f"- {k}: {v}")
    return "\n".join(lines)
