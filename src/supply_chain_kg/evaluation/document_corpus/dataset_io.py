"""CSV dataset read/write helpers for M3 base and expected-final graphs."""

from __future__ import annotations

import csv
from pathlib import Path

from supply_chain_kg.dataset import REQUIRED_FILES, load_dataset
from supply_chain_kg.models import Dataset
from supply_chain_kg.validation import validate_dataset


def write_dataset(dataset: Dataset, data_dir: Path) -> None:
    """Write a Dataset to the M1 CSV layout under ``data_dir``."""
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_rows(
        data_dir / "suppliers.csv",
        ["id", "name"],
        [{"id": r.id, "name": r.name} for r in dataset.suppliers],
    )
    _write_rows(
        data_dir / "facilities.csv",
        ["id", "name", "country", "city", "supplier_id"],
        [
            {
                "id": r.id,
                "name": r.name,
                "country": r.country,
                "city": r.city,
                "supplier_id": r.supplier_id,
            }
            for r in dataset.facilities
        ],
    )
    _write_rows(
        data_dir / "items.csv",
        ["id", "name", "category"],
        [
            {"id": r.id, "name": r.name, "category": r.category.value}
            for r in dataset.items
        ],
    )
    _write_rows(
        data_dir / "customers.csv",
        ["id", "name"],
        [{"id": r.id, "name": r.name} for r in dataset.customers],
    )
    _write_rows(
        data_dir / "orders.csv",
        ["id", "customer_id", "status", "due_date"],
        [
            {
                "id": r.id,
                "customer_id": r.customer_id,
                "status": r.status.value,
                "due_date": r.due_date.isoformat(),
            }
            for r in dataset.orders
        ],
    )
    _write_rows(
        data_dir / "incidents.csv",
        ["id", "type", "start_date", "status", "description"],
        [
            {
                "id": r.id,
                "type": r.type.value if r.type is not None else "",
                "start_date": r.start_date.isoformat() if r.start_date is not None else "",
                "status": r.status.value if r.status is not None else "",
                "description": r.description or "",
            }
            for r in dataset.incidents
        ],
    )
    _write_rows(
        data_dir / "produces.csv",
        ["facility_id", "item_id", "lead_time_days"],
        [
            {
                "facility_id": r.facility_id,
                "item_id": r.item_id,
                "lead_time_days": (
                    r.lead_time_days if r.lead_time_days is not None else ""
                ),
            }
            for r in dataset.produces
        ],
    )
    _write_rows(
        data_dir / "used_in.csv",
        ["constituent_item_id", "parent_item_id", "quantity"],
        [
            {
                "constituent_item_id": r.constituent_item_id,
                "parent_item_id": r.parent_item_id,
                "quantity": r.quantity,
            }
            for r in dataset.used_in
        ],
    )
    _write_rows(
        data_dir / "order_items.csv",
        ["order_id", "item_id", "quantity"],
        [
            {"order_id": r.order_id, "item_id": r.item_id, "quantity": r.quantity}
            for r in dataset.order_items
        ],
    )
    _write_rows(
        data_dir / "incident_facilities.csv",
        ["incident_id", "facility_id"],
        [
            {"incident_id": r.incident_id, "facility_id": r.facility_id}
            for r in dataset.incident_facilities
        ],
    )


def _write_rows(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_and_validate(data_dir: Path) -> Dataset:
    dataset = load_dataset(data_dir)
    validate_dataset(dataset).raise_if_invalid()
    return dataset


def dataset_counts(dataset: Dataset) -> dict[str, int]:
    return {
        "suppliers": len(dataset.suppliers),
        "facilities": len(dataset.facilities),
        "items": len(dataset.items),
        "customers": len(dataset.customers),
        "orders": len(dataset.orders),
        "incidents": len(dataset.incidents),
        "produces": len(dataset.produces),
        "used_in": len(dataset.used_in),
        "order_items": len(dataset.order_items),
        "incident_facilities": len(dataset.incident_facilities),
        "nodes": (
            len(dataset.suppliers)
            + len(dataset.facilities)
            + len(dataset.items)
            + len(dataset.customers)
            + len(dataset.orders)
            + len(dataset.incidents)
        ),
        "relationships": (
            len(dataset.facilities)  # OPERATES implied 1:1 via facility.supplier_id
            + len(dataset.produces)
            + len(dataset.used_in)
            + len(dataset.order_items)  # REQUIRED_BY
            + len(dataset.orders)  # PLACES
            + len(dataset.incident_facilities)
        ),
    }


def produces_keys(dataset: Dataset) -> set[tuple[str, str]]:
    return {(r.facility_id, r.item_id) for r in dataset.produces}


def incident_keys(dataset: Dataset) -> set[str]:
    return {r.id for r in dataset.incidents}


def assert_required_csv_layout(data_dir: Path) -> None:
    missing = [name for name in REQUIRED_FILES if not (data_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"missing dataset files in {data_dir}: {missing}")
