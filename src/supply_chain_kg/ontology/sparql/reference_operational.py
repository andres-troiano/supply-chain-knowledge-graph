"""Independent operational Q1-Q7 answers from canonical Dataset records."""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from supply_chain_kg.models import Dataset

OPERATIONAL_REFERENCE_VERSION = "1.0.0"


def _item_index(dataset: Dataset) -> dict[str, Any]:
    return {row.id: row for row in dataset.items}


def _facility_index(dataset: Dataset) -> dict[str, Any]:
    return {row.id: row for row in dataset.facilities}


def q1_reference(dataset: Dataset, facility_id: str) -> dict[str, Any]:
    facilities = {row.id for row in dataset.facilities}
    if facility_id not in facilities:
        return {"facility_id": facility_id, "found": False, "items": []}
    items = _item_index(dataset)
    rows = []
    for row in dataset.produces:
        if row.facility_id != facility_id:
            continue
        item = items[row.item_id]
        rows.append(
            {
                "item_id": item.id,
                "item_name": item.name,
                "category": item.category.value,
                "lead_time_days": row.lead_time_days,
            }
        )
    rows.sort(key=lambda item: item["item_id"])
    return {"facility_id": facility_id, "found": True, "items": rows}


def q2_reference(dataset: Dataset, item_id: str) -> dict[str, Any]:
    items = _item_index(dataset)
    if item_id not in items:
        return {"item_id": item_id, "found": False, "parents": []}
    rows = []
    for row in dataset.used_in:
        if row.constituent_item_id != item_id:
            continue
        parent = items[row.parent_item_id]
        rows.append(
            {
                "item_id": parent.id,
                "item_name": parent.name,
                "category": parent.category.value,
                "quantity": float(row.quantity),
            }
        )
    rows.sort(key=lambda item: item["item_id"])
    return {"item_id": item_id, "found": True, "parents": rows}


def _parents(dataset: Dataset) -> dict[str, list[str]]:
    parents: dict[str, list[str]] = defaultdict(list)
    for row in dataset.used_in:
        parents[row.constituent_item_id].append(row.parent_item_id)
    for key in parents:
        parents[key].sort()
    return parents


def _bounded_paths(dataset: Dataset, start: str, max_depth: int) -> list[list[str]]:
    parents = _parents(dataset)
    paths: list[list[str]] = []

    def walk(path: list[str]) -> None:
        if len(path) - 1 >= max_depth:
            return
        for parent in parents.get(path[-1], ()):
            next_path = path + [parent]
            paths.append(next_path)
            walk(next_path)

    walk([start])
    return paths


def q3_reference(dataset: Dataset, item_id: str, max_depth: int = 10) -> dict[str, Any]:
    items = _item_index(dataset)
    if item_id not in items:
        return {
            "item_id": item_id,
            "found": False,
            "max_depth": max_depth,
            "dependents": [],
        }
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in _bounded_paths(dataset, item_id, max_depth):
        dependent = path[-1]
        grouped[dependent].append({"item_path": path, "depth": len(path) - 1})
    dependents = []
    for dep_id in sorted(grouped):
        item = items[dep_id]
        paths = sorted(grouped[dep_id], key=lambda row: (row["depth"], row["item_path"]))
        dependents.append(
            {
                "item_id": item.id,
                "item_name": item.name,
                "category": item.category.value,
                "paths": paths,
            }
        )
    return {
        "item_id": item_id,
        "found": True,
        "max_depth": max_depth,
        "dependents": dependents,
    }


def _exposure_paths(
    dataset: Dataset, incident_id: str, max_depth: int
) -> list[dict[str, Any]]:
    facilities = _facility_index(dataset)
    items = _item_index(dataset)
    orders = {row.id: row for row in dataset.orders}
    customers = {row.id: row for row in dataset.customers}
    produced: dict[str, list[str]] = defaultdict(list)
    for row in dataset.produces:
        produced[row.facility_id].append(row.item_id)
    required: dict[str, list[str]] = defaultdict(list)
    for row in dataset.order_items:
        required[row.item_id].append(row.order_id)

    paths: list[dict[str, Any]] = []
    affected = [
        row.facility_id
        for row in dataset.incident_facilities
        if row.incident_id == incident_id
    ]
    for facility_id in affected:
        for affected_item in produced.get(facility_id, ()):
            bom_paths = [[affected_item]] + _bounded_paths(
                dataset, affected_item, max_depth
            )
            for bom_path in bom_paths:
                ordered = bom_path[-1]
                for order_id in required.get(ordered, ()):
                    order = orders[order_id]
                    if order.status.value != "pending":
                        continue
                    customer = customers[order.customer_id]
                    facility = facilities[facility_id]
                    paths.append(
                        {
                            "incident_id": incident_id,
                            "facility_id": facility_id,
                            "facility_name": facility.name,
                            "directly_affected_item_id": affected_item,
                            "directly_affected_item_name": items[affected_item].name,
                            "bom_path_item_ids": list(bom_path),
                            "ordered_item_id": ordered,
                            "ordered_item_name": items[ordered].name,
                            "order_id": order.id,
                            "customer_id": customer.id,
                            "customer_name": customer.name,
                            "bom_relationship_types": ["USED_IN"] * (len(bom_path) - 1),
                            "status": order.status.value,
                            "due_date": order.due_date.isoformat(),
                        }
                    )
    paths.sort(
        key=lambda row: (
            row["customer_id"],
            row["order_id"],
            row["ordered_item_id"],
            row["facility_id"],
            row["directly_affected_item_id"],
            row["bom_path_item_ids"],
        )
    )
    return paths


def q4_reference(
    dataset: Dataset, incident_id: str, max_depth: int = 10
) -> dict[str, Any]:
    incidents = {row.id for row in dataset.incidents}
    if incident_id not in incidents:
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "orders": [],
        }
    orders = {}
    for path in _exposure_paths(dataset, incident_id, max_depth):
        orders[path["order_id"]] = {
            "order_id": path["order_id"],
            "status": path["status"],
            "due_date": path["due_date"],
        }
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "orders": [orders[key] for key in sorted(orders)],
    }


def q5_reference(
    dataset: Dataset, incident_id: str, max_depth: int = 10
) -> dict[str, Any]:
    incidents = {row.id for row in dataset.incidents}
    if incident_id not in incidents:
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "unique_customer_ids": [],
            "unique_order_ids": [],
            "path_count": 0,
            "evidence_paths": [],
        }
    paths = _exposure_paths(dataset, incident_id, max_depth)
    evidence = [
        {
            key: path[key]
            for key in (
                "incident_id",
                "facility_id",
                "facility_name",
                "directly_affected_item_id",
                "directly_affected_item_name",
                "bom_path_item_ids",
                "ordered_item_id",
                "ordered_item_name",
                "order_id",
                "customer_id",
                "customer_name",
                "bom_relationship_types",
            )
        }
        for path in paths
    ]
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "unique_customer_ids": sorted({path["customer_id"] for path in paths}),
        "unique_order_ids": sorted({path["order_id"] for path in paths}),
        "path_count": len(evidence),
        "evidence_paths": evidence,
    }


def q6_reference(dataset: Dataset, incident_id: str) -> dict[str, Any]:
    incidents = {row.id for row in dataset.incidents}
    if incident_id not in incidents:
        return {"incident_id": incident_id, "found": False, "items": []}
    items = _item_index(dataset)
    facilities = _facility_index(dataset)
    suppliers = {row.id: row for row in dataset.suppliers}
    affected = {
        row.facility_id
        for row in dataset.incident_facilities
        if row.incident_id == incident_id
    }
    exposed_items = {
        row.item_id for row in dataset.produces if row.facility_id in affected
    }
    produces_by_item: dict[str, list[Any]] = defaultdict(list)
    for row in dataset.produces:
        produces_by_item[row.item_id].append(row)
    result_items = []
    for item_id in sorted(exposed_items):
        alternatives = []
        for row in produces_by_item[item_id]:
            if row.facility_id in affected:
                continue
            facility = facilities[row.facility_id]
            supplier = suppliers[facility.supplier_id]
            alternatives.append(
                {
                    "facility_id": facility.id,
                    "facility_name": facility.name,
                    "country": facility.country,
                    "city": facility.city,
                    "supplier_id": supplier.id,
                    "supplier_name": supplier.name,
                    "lead_time_days": row.lead_time_days,
                }
            )
        alternatives.sort(key=lambda row: row["facility_id"])
        item = items[item_id]
        result_items.append(
            {
                "item_id": item.id,
                "item_name": item.name,
                "category": item.category.value,
                "alternatives": alternatives,
                "no_known_unaffected_alternative": len(alternatives) == 0,
            }
        )
    return {"incident_id": incident_id, "found": True, "items": result_items}


def q7_reference(dataset: Dataset) -> dict[str, Any]:
    items = _item_index(dataset)
    facilities = _facility_index(dataset)
    suppliers = {row.id: row for row in dataset.suppliers}
    producers: dict[str, list[Any]] = defaultdict(list)
    for row in dataset.produces:
        producers[row.item_id].append(row)
    result = []
    for item_id, rows in producers.items():
        facility_ids = {row.facility_id for row in rows}
        if len(facility_ids) != 1:
            continue
        row = rows[0]
        facility = facilities[row.facility_id]
        supplier = suppliers[facility.supplier_id]
        item = items[item_id]
        result.append(
            {
                "item_id": item.id,
                "item_name": item.name,
                "category": item.category.value,
                "facility_id": facility.id,
                "facility_name": facility.name,
                "supplier_id": supplier.id,
                "supplier_name": supplier.name,
                "lead_time_days": row.lead_time_days,
            }
        )
    result.sort(key=lambda row: row["item_id"])
    return {"items": result}
