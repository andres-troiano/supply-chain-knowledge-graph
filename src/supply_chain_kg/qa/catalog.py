"""Explicit catalog of supported M5.1 structured retrieval operations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from supply_chain_kg.retrieval.models import RetrievalOperation
from supply_chain_kg.retrieval.serialize import to_jsonable


@dataclass(frozen=True)
class OperationParameterSpec:
    name: str
    required: bool
    value_type: str  # str | int | bool
    entity_type: str | None = None
    description: str = ""
    default: Any = None
    min_value: int | None = None
    max_value: int | None = None


@dataclass(frozen=True)
class OperationCatalogEntry:
    operation: str
    display_name: str
    description: str
    required_entity_types: tuple[str, ...]
    parameters: tuple[OperationParameterSpec, ...]
    supported_constraints: tuple[str, ...]
    result_type: str
    qualifications: tuple[str, ...]
    allows_composition: bool = False
    notes: tuple[str, ...] = ()


def _bom_depth_param(*, required: bool = False) -> OperationParameterSpec:
    return OperationParameterSpec(
        name="max_bom_depth",
        required=required,
        value_type="int",
        description="Maximum BOM traversal depth (default 10). Bounds reachability for the answer.",
        default=10,
        min_value=0,
        max_value=100,
    )


OPERATION_CATALOG: dict[str, OperationCatalogEntry] = {
    RetrievalOperation.ENTITY.value: OperationCatalogEntry(
        operation=RetrievalOperation.ENTITY.value,
        display_name="Canonical entity retrieval",
        description="Retrieve a single canonical entity by type and id, including known attributes and unknowns.",
        required_entity_types=("any",),
        parameters=(
            OperationParameterSpec(
                "entity_type",
                True,
                "str",
                description="Canonical entity label (Supplier, Facility, Item, Customer, Order, Incident).",
            ),
            OperationParameterSpec(
                "entity_id",
                True,
                "str",
                entity_type="any",
                description="Canonical entity id present in the runtime graph.",
            ),
        ),
        supported_constraints=("exact entity identity",),
        result_type="entity_attributes",
        qualifications=(
            "Unknown attributes remain unknown; missing attributes are not zero.",
            "Entity presence is runtime-graph scoped.",
        ),
    ),
    RetrievalOperation.FACILITY_PRODUCTION.value: OperationCatalogEntry(
        operation=RetrievalOperation.FACILITY_PRODUCTION.value,
        display_name="Facility production (Q1)",
        description="List items produced at a facility via accepted PRODUCES relationships.",
        required_entity_types=("Facility",),
        parameters=(
            OperationParameterSpec(
                "facility_id",
                True,
                "str",
                entity_type="Facility",
                description="Canonical facility id.",
            ),
        ),
        supported_constraints=("facility identity",),
        result_type="item_id_set",
        qualifications=(
            "Known production only; absence of PRODUCES does not prove real-world non-production.",
        ),
    ),
    RetrievalOperation.DIRECT_DEPENDENCIES.value: OperationCatalogEntry(
        operation=RetrievalOperation.DIRECT_DEPENDENCIES.value,
        display_name="Direct dependencies (Q2)",
        description="Immediate USED_IN constituents of an item.",
        required_entity_types=("Item",),
        parameters=(
            OperationParameterSpec(
                "item_id", True, "str", entity_type="Item", description="Canonical item id."
            ),
        ),
        supported_constraints=("item identity",),
        result_type="item_id_set",
        qualifications=("Direct BOM only; not transitive.",),
    ),
    RetrievalOperation.TRANSITIVE_DEPENDENCIES.value: OperationCatalogEntry(
        operation=RetrievalOperation.TRANSITIVE_DEPENDENCIES.value,
        display_name="Transitive dependencies (Q3)",
        description="Items reachable via USED_IN within a BOM depth bound.",
        required_entity_types=("Item",),
        parameters=(
            OperationParameterSpec(
                "item_id", True, "str", entity_type="Item", description="Canonical item id."
            ),
            _bom_depth_param(),
        ),
        supported_constraints=("item identity", "max_bom_depth"),
        result_type="item_id_set",
        qualifications=(
            "Reachability is bounded by max_bom_depth.",
            "Missing USED_IN edges are not real-world falsity.",
        ),
    ),
    RetrievalOperation.EXPOSED_ORDERS.value: OperationCatalogEntry(
        operation=RetrievalOperation.EXPOSED_ORDERS.value,
        display_name="Exposed pending orders (Q4)",
        description=(
            "Distinct pending orders structurally exposed by an incident through AFFECTS "
            "and BOM dependency traversal."
        ),
        required_entity_types=("Incident",),
        parameters=(
            OperationParameterSpec(
                "incident_id",
                True,
                "str",
                entity_type="Incident",
                description="Canonical incident id.",
            ),
            _bom_depth_param(),
        ),
        supported_constraints=("incident identity", "max_bom_depth", "pending order status"),
        result_type="order_id_set_with_count",
        qualifications=(
            "Structural exposure only — does not imply actual production or delivery delays.",
            "Resolved incidents may retain historical AFFECTS relationships.",
            "Pending-status filter is part of the operation semantics.",
        ),
    ),
    RetrievalOperation.EXPOSED_CUSTOMERS.value: OperationCatalogEntry(
        operation=RetrievalOperation.EXPOSED_CUSTOMERS.value,
        display_name="Exposed customers (Q5)",
        description="Distinct customers of pending orders structurally exposed by an incident.",
        required_entity_types=("Incident",),
        parameters=(
            OperationParameterSpec(
                "incident_id",
                True,
                "str",
                entity_type="Incident",
                description="Canonical incident id.",
            ),
            _bom_depth_param(),
        ),
        supported_constraints=("incident identity", "max_bom_depth"),
        result_type="customer_id_set_with_count",
        qualifications=(
            "Structural exposure only.",
            "Does not imply confirmed operational impact on customers.",
        ),
    ),
    RetrievalOperation.ALTERNATIVE_SOURCES.value: OperationCatalogEntry(
        operation=RetrievalOperation.ALTERNATIVE_SOURCES.value,
        display_name="Alternative sources (Q6)",
        description=(
            "For items produced at facilities affected by an incident, list known producers "
            "that are not affected by the same incident."
        ),
        required_entity_types=("Incident",),
        parameters=(
            OperationParameterSpec(
                "incident_id",
                True,
                "str",
                entity_type="Incident",
                description="Canonical incident id (seed for Q6).",
            ),
        ),
        supported_constraints=("incident identity",),
        result_type="item_to_unaffected_producers",
        qualifications=(
            "Known alternative production does not imply available capacity.",
            "Seeded by incident_id; facility-specific AFFECTS scope is preserved.",
        ),
    ),
    RetrievalOperation.SINGLE_SOURCED_ITEMS.value: OperationCatalogEntry(
        operation=RetrievalOperation.SINGLE_SOURCED_ITEMS.value,
        display_name="Single-sourced items (Q7)",
        description="Items with exactly one known producer facility in the graph.",
        required_entity_types=(),
        parameters=(),
        supported_constraints=(),
        result_type="item_id_set",
        qualifications=(
            "Single sourcing refers to known producers in the graph, not real-world exclusivity.",
        ),
    ),
    RetrievalOperation.FACT_EVIDENCE.value: OperationCatalogEntry(
        operation=RetrievalOperation.FACT_EVIDENCE.value,
        display_name="Fact evidence retrieval",
        description=(
            "Retrieve supporting and related evidence for a CanonicalFact identity or "
            "predicate/subject/object lookup."
        ),
        required_entity_types=(),
        parameters=(
            OperationParameterSpec(
                "fact_id", False, "str", description="Canonical fact id when known."
            ),
            OperationParameterSpec(
                "predicate", False, "str", description="Relationship predicate (e.g. PRODUCES, AFFECTS)."
            ),
            OperationParameterSpec(
                "subject_id", False, "str", description="Subject entity id for lookup."
            ),
            OperationParameterSpec(
                "object_id", False, "str", description="Object entity id for lookup."
            ),
        ),
        supported_constraints=("fact identity", "predicate+endpoints"),
        result_type="evidence_bundle",
        qualifications=(
            "Attribute-value-specific support is distinct from relationship support.",
            "Non-accepted claims may appear as related context when requested.",
        ),
        notes=(
            "Requires fact_id OR (predicate with enough endpoints) per retrieve_fact_evidence.",
        ),
    ),
}


ALLOWED_STRUCTURED_OPERATIONS = frozenset(OPERATION_CATALOG.keys())


def catalog_for_prompt() -> list[dict[str, Any]]:
    """Compact catalog entries for operation-selection prompts / simulated responders."""
    out: list[dict[str, Any]] = []
    for entry in OPERATION_CATALOG.values():
        out.append(
            {
                "operation": entry.operation,
                "display_name": entry.display_name,
                "description": entry.description,
                "required_entity_types": list(entry.required_entity_types),
                "parameters": [asdict(p) for p in entry.parameters],
                "result_type": entry.result_type,
                "qualifications": list(entry.qualifications),
                "allows_composition": entry.allows_composition,
            }
        )
    return to_jsonable(out)


def get_operation(operation: str) -> OperationCatalogEntry | None:
    return OPERATION_CATALOG.get(operation)
