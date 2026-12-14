"""Normalize operational query payloads for semantic comparison."""

from __future__ import annotations

from typing import Any


def _lead(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def normalize_q1(payload: dict[str, Any]) -> dict[str, Any]:
    items = [
        {
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "category": row["category"],
            "lead_time_days": _lead(row.get("lead_time_days")),
        }
        for row in payload.get("items", [])
    ]
    items.sort(key=lambda row: row["item_id"])
    return {
        "found": payload["found"],
        "core": [row["item_id"] for row in items],
        "attributes": items,
    }


def normalize_q2(payload: dict[str, Any]) -> dict[str, Any]:
    parents = [
        {
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "category": row["category"],
            "quantity": float(row["quantity"]),
        }
        for row in payload.get("parents", [])
    ]
    parents.sort(key=lambda row: row["item_id"])
    return {
        "found": payload["found"],
        "core": [row["item_id"] for row in parents],
        "attributes": parents,
    }


def normalize_q3(payload: dict[str, Any]) -> dict[str, Any]:
    dependents = []
    paths = []
    for row in payload.get("dependents", []):
        dependents.append(row["item_id"])
        for path in row.get("paths", []):
            paths.append((row["item_id"], tuple(path["item_path"]), int(path["depth"])))
    return {
        "found": payload["found"],
        "core": sorted(dependents),
        "paths": sorted(paths),
        "path_count": len(paths),
    }


def normalize_q4(payload: dict[str, Any]) -> dict[str, Any]:
    orders = [
        {
            "order_id": row["order_id"],
            "status": row["status"],
            "due_date": str(row["due_date"]),
        }
        for row in payload.get("orders", [])
    ]
    orders.sort(key=lambda row: row["order_id"])
    return {
        "found": payload["found"],
        "core": [row["order_id"] for row in orders],
        "attributes": orders,
    }


def normalize_q5(payload: dict[str, Any]) -> dict[str, Any]:
    evidence = []
    for row in payload.get("evidence_paths", []):
        evidence.append(
            (
                row["customer_id"],
                row["order_id"],
                row["ordered_item_id"],
                row["facility_id"],
                row["directly_affected_item_id"],
                tuple(row["bom_path_item_ids"]),
            )
        )
    return {
        "found": payload["found"],
        "core_customers": sorted(payload.get("unique_customer_ids", [])),
        "core_orders": sorted(payload.get("unique_order_ids", [])),
        "path_count": int(payload.get("path_count", 0)),
        "paths": sorted(evidence),
    }


def normalize_q6(payload: dict[str, Any]) -> dict[str, Any]:
    items = []
    for row in payload.get("items", []):
        alts = []
        for alt in row.get("alternatives", []):
            alts.append(
                {
                    "facility_id": alt["facility_id"],
                    "facility_name": alt.get("facility_name"),
                    "country": alt.get("country"),
                    "city": alt.get("city"),
                    "supplier_id": alt.get("supplier_id"),
                    "supplier_name": alt.get("supplier_name"),
                    "lead_time_days": _lead(alt.get("lead_time_days")),
                }
            )
        alts.sort(key=lambda item: item["facility_id"] or "")
        items.append(
            {
                "item_id": row["item_id"],
                "item_name": row["item_name"],
                "category": row["category"],
                "alternatives": alts,
                "no_known_unaffected_alternative": bool(
                    row["no_known_unaffected_alternative"]
                ),
            }
        )
    items.sort(key=lambda row: row["item_id"])
    return {
        "found": payload["found"],
        "core": [row["item_id"] for row in items],
        "attributes": items,
    }


def normalize_q7(payload: dict[str, Any]) -> dict[str, Any]:
    items = []
    for row in payload.get("items", []):
        items.append(
            {
                "item_id": row["item_id"],
                "item_name": row["item_name"],
                "category": row["category"],
                "facility_id": row["facility_id"],
                "facility_name": row["facility_name"],
                "supplier_id": row.get("supplier_id"),
                "supplier_name": row.get("supplier_name"),
                "lead_time_days": _lead(row.get("lead_time_days")),
            }
        )
    items.sort(key=lambda row: row["item_id"])
    return {"core": [row["item_id"] for row in items], "attributes": items}
