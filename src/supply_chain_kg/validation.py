"""Application-level and graph-oriented validation of the source dataset.

Validation layers
-----------------
1. **Record-level (Pydantic)**: types, identities, controlled enums when
   present, non-empty identifiers, positive quantities, non-negative lead
   times when present, and rejection of self-referential USED_IN rows.
   Incident type/start_date/status and PRODUCES lead_time may be unknown.
2. **Dataset-level (this module)**: uniqueness, referential integrity,
   BOM acyclicity, cardinality rules (order ownership/items, incident
   facilities), and conflicting duplicate relationships.
3. **Database constraints (Neo4j)**: uniqueness of canonical entity ids.
   Neo4j Community Edition does not provide property existence or
   relationship cardinality constraints used here; those remain
   application-enforced against the *incoming dataset*.

Guarantees from this module apply to the validated source dataset, not to
arbitrary concurrent writers or previously persisted graph state.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from supply_chain_kg.models import Dataset


@dataclass
class ValidationIssue:
    code: str
    message: str


@dataclass
class ValidationResult:
    errors: list[ValidationIssue] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_invalid(self) -> None:
        if self.errors:
            details = "\n".join(f"- [{issue.code}] {issue.message}" for issue in self.errors)
            raise DatasetValidationError(f"Dataset validation failed:\n{details}")


class DatasetValidationError(ValueError):
    """Raised when the source dataset violates domain rules."""


def _unique_ids(result: ValidationResult, label: str, ids: list[str]) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for entity_id in ids:
        if entity_id in seen:
            duplicates.add(entity_id)
        seen.add(entity_id)
    for entity_id in sorted(duplicates):
        result.errors.append(
            ValidationIssue(
                code="duplicate_id",
                message=f"Duplicate {label} id: {entity_id}",
            )
        )
    return seen


def _detect_bom_cycles(edges: list[tuple[str, str]]) -> list[list[str]]:
    """Return simple cycles in the USED_IN digraph (constituent -> parent)."""
    adjacency: dict[str, list[str]] = defaultdict(list)
    for source, target in edges:
        adjacency[source].append(target)

    cycles: list[list[str]] = []
    visiting: set[str] = set()
    visited: set[str] = set()
    stack: list[str] = []

    def dfs(node: str) -> None:
        visiting.add(node)
        stack.append(node)
        for neighbor in adjacency.get(node, []):
            if neighbor in visiting:
                cycle_start = stack.index(neighbor)
                cycles.append(stack[cycle_start:] + [neighbor])
            elif neighbor not in visited:
                dfs(neighbor)
        stack.pop()
        visiting.remove(node)
        visited.add(node)

    for node in list(adjacency):
        if node not in visited:
            dfs(node)
    return cycles


def validate_dataset(dataset: Dataset) -> ValidationResult:
    """Validate cross-record domain rules for a loaded dataset."""
    result = ValidationResult()

    supplier_ids = _unique_ids(result, "Supplier", [s.id for s in dataset.suppliers])
    facility_ids = _unique_ids(result, "Facility", [f.id for f in dataset.facilities])
    item_ids = _unique_ids(result, "Item", [i.id for i in dataset.items])
    customer_ids = _unique_ids(result, "Customer", [c.id for c in dataset.customers])
    order_ids = _unique_ids(result, "Order", [o.id for o in dataset.orders])
    incident_ids = _unique_ids(result, "Incident", [i.id for i in dataset.incidents])

    for facility in dataset.facilities:
        if facility.supplier_id not in supplier_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=(
                        f"Facility {facility.id} references unknown supplier "
                        f"{facility.supplier_id}"
                    ),
                )
            )

    for order in dataset.orders:
        if order.customer_id not in customer_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"Order {order.id} references unknown customer {order.customer_id}",
                )
            )

    # PRODUCES uniqueness and references (lead_time_days may be None / unknown)
    produces_keys: dict[tuple[str, str], int | None] = {}
    for row in dataset.produces:
        key = (row.facility_id, row.item_id)
        if key in produces_keys:
            previous = produces_keys[key]
            if previous != row.lead_time_days:
                result.errors.append(
                    ValidationIssue(
                        code="conflicting_relationship",
                        message=(
                            f"Conflicting PRODUCES records for {key}: "
                            f"lead_time_days {previous} vs {row.lead_time_days}"
                        ),
                    )
                )
            else:
                result.errors.append(
                    ValidationIssue(
                        code="duplicate_relationship",
                        message=f"Duplicate PRODUCES record for facility/item {key}",
                    )
                )
        else:
            produces_keys[key] = row.lead_time_days
        if row.facility_id not in facility_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"PRODUCES references unknown facility {row.facility_id}",
                )
            )
        if row.item_id not in item_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"PRODUCES references unknown item {row.item_id}",
                )
            )

    # USED_IN uniqueness, references, cycles
    used_in_keys: dict[tuple[str, str], float] = {}
    used_in_edges: list[tuple[str, str]] = []
    for row in dataset.used_in:
        key = (row.constituent_item_id, row.parent_item_id)
        if key in used_in_keys:
            previous = used_in_keys[key]
            if previous != row.quantity:
                result.errors.append(
                    ValidationIssue(
                        code="conflicting_relationship",
                        message=(
                            f"Conflicting USED_IN records for {key}: "
                            f"quantity {previous} vs {row.quantity}"
                        ),
                    )
                )
            else:
                result.errors.append(
                    ValidationIssue(
                        code="duplicate_relationship",
                        message=f"Duplicate USED_IN record for {key}",
                    )
                )
        else:
            used_in_keys[key] = row.quantity
            used_in_edges.append(key)
        if row.constituent_item_id not in item_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"USED_IN references unknown constituent {row.constituent_item_id}",
                )
            )
        if row.parent_item_id not in item_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"USED_IN references unknown parent {row.parent_item_id}",
                )
            )

    for cycle in _detect_bom_cycles(used_in_edges):
        result.errors.append(
            ValidationIssue(
                code="cyclic_bom",
                message=f"Cyclic BOM detected: {' -> '.join(cycle)}",
            )
        )

    # Order items: references, uniqueness, every order has >= 1 item
    order_item_keys: dict[tuple[str, str], float] = {}
    items_by_order: dict[str, int] = defaultdict(int)
    for row in dataset.order_items:
        key = (row.order_id, row.item_id)
        if key in order_item_keys:
            previous = order_item_keys[key]
            if previous != row.quantity:
                result.errors.append(
                    ValidationIssue(
                        code="conflicting_relationship",
                        message=(
                            f"Conflicting REQUIRED_BY records for {key}: "
                            f"quantity {previous} vs {row.quantity}"
                        ),
                    )
                )
            else:
                result.errors.append(
                    ValidationIssue(
                        code="duplicate_relationship",
                        message=f"Duplicate REQUIRED_BY record for {key}",
                    )
                )
        else:
            order_item_keys[key] = row.quantity
            items_by_order[row.order_id] += 1
        if row.order_id not in order_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"Order item references unknown order {row.order_id}",
                )
            )
        if row.item_id not in item_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"Order item references unknown item {row.item_id}",
                )
            )

    for order in dataset.orders:
        if items_by_order.get(order.id, 0) < 1:
            result.errors.append(
                ValidationIssue(
                    code="order_without_items",
                    message=f"Order {order.id} has no line items",
                )
            )

    # Every order belongs to exactly one customer: enforced by single customer_id
    # on the order record plus uniqueness of order ids (already checked).

    # Incident facilities
    incident_facility_keys: set[tuple[str, str]] = set()
    facilities_by_incident: dict[str, int] = defaultdict(int)
    for row in dataset.incident_facilities:
        key = (row.incident_id, row.facility_id)
        if key in incident_facility_keys:
            result.errors.append(
                ValidationIssue(
                    code="duplicate_relationship",
                    message=f"Duplicate AFFECTS record for {key}",
                )
            )
        else:
            incident_facility_keys.add(key)
            facilities_by_incident[row.incident_id] += 1
        if row.incident_id not in incident_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"AFFECTS references unknown incident {row.incident_id}",
                )
            )
        if row.facility_id not in facility_ids:
            result.errors.append(
                ValidationIssue(
                    code="missing_reference",
                    message=f"AFFECTS references unknown facility {row.facility_id}",
                )
            )

    for incident in dataset.incidents:
        if facilities_by_incident.get(incident.id, 0) < 1:
            result.errors.append(
                ValidationIssue(
                    code="incident_without_facility",
                    message=f"Incident {incident.id} affects no facilities",
                )
            )

    # Orphan relationship rows already covered; warn on unused entities (non-fatal)
    referenced_facilities = {f.id for f in dataset.facilities}
    producing_facilities = {row.facility_id for row in dataset.produces}
    for facility_id in sorted(referenced_facilities - producing_facilities):
        result.warnings.append(
            ValidationIssue(
                code="facility_without_production",
                message=f"Facility {facility_id} has no PRODUCES relationships",
            )
        )

    return result
