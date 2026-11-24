"""Load synthetic CSV source files into Pydantic models."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)

T = TypeVar("T", bound=BaseModel)

REQUIRED_FILES = {
    "suppliers.csv": SupplierRecord,
    "facilities.csv": FacilityRecord,
    "items.csv": ItemRecord,
    "customers.csv": CustomerRecord,
    "orders.csv": OrderRecord,
    "incidents.csv": IncidentRecord,
    "produces.csv": ProducesRecord,
    "used_in.csv": UsedInRecord,
    "order_items.csv": OrderItemRecord,
    "incident_facilities.csv": IncidentFacilityRecord,
}


class DatasetLoadError(ValueError):
    """Raised when source CSV files cannot be loaded or parsed."""


def _load_csv(path: Path, model: type[T]) -> list[T]:
    if not path.exists():
        raise DatasetLoadError(f"Missing required dataset file: {path}")

    records: list[T] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise DatasetLoadError(f"CSV file has no header row: {path}")
        for row_number, row in enumerate(reader, start=2):
            cleaned = {key: (value.strip() if isinstance(value, str) else value) for key, value in row.items()}
            try:
                records.append(model.model_validate(cleaned))
            except ValidationError as exc:
                raise DatasetLoadError(
                    f"Invalid record in {path.name} at line {row_number}: {exc}"
                ) from exc
    return records


def load_dataset(data_dir: Path) -> Dataset:
    """Load and type-validate all CSV source files from ``data_dir``."""
    data_dir = data_dir.resolve()
    if not data_dir.is_dir():
        raise DatasetLoadError(f"Data directory does not exist: {data_dir}")

    loaded: dict[str, list[BaseModel]] = {}
    for filename, model in REQUIRED_FILES.items():
        loaded[filename] = _load_csv(data_dir / filename, model)  # type: ignore[arg-type]

    return Dataset(
        suppliers=loaded["suppliers.csv"],  # type: ignore[arg-type]
        facilities=loaded["facilities.csv"],  # type: ignore[arg-type]
        items=loaded["items.csv"],  # type: ignore[arg-type]
        customers=loaded["customers.csv"],  # type: ignore[arg-type]
        orders=loaded["orders.csv"],  # type: ignore[arg-type]
        incidents=loaded["incidents.csv"],  # type: ignore[arg-type]
        produces=loaded["produces.csv"],  # type: ignore[arg-type]
        used_in=loaded["used_in.csv"],  # type: ignore[arg-type]
        order_items=loaded["order_items.csv"],  # type: ignore[arg-type]
        incident_facilities=loaded["incident_facilities.csv"],  # type: ignore[arg-type]
    )
