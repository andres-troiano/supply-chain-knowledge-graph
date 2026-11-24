"""Unit tests for dataset-level validation (no Neo4j required)."""

from __future__ import annotations

from copy import deepcopy
from datetime import date

import pytest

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
from supply_chain_kg.validation import validate_dataset


def _minimal_valid_dataset() -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id="S1", name="Supplier 1")],
        facilities=[
            FacilityRecord(
                id="F1", name="Fac 1", country="DE", city="Berlin", supplier_id="S1"
            )
        ],
        items=[
            ItemRecord(id="I1", name="Part", category="component"),
            ItemRecord(id="I2", name="Asm", category="subassembly"),
        ],
        customers=[CustomerRecord(id="C1", name="Customer 1")],
        orders=[
            OrderRecord(
                id="O1", customer_id="C1", status="pending", due_date=date(2026, 1, 1)
            )
        ],
        incidents=[
            IncidentRecord(
                id="N1", type="outage", start_date=date(2026, 1, 1), status="open"
            )
        ],
        produces=[ProducesRecord(facility_id="F1", item_id="I1", lead_time_days=5)],
        used_in=[UsedInRecord(constituent_item_id="I1", parent_item_id="I2", quantity=1)],
        order_items=[OrderItemRecord(order_id="O1", item_id="I2", quantity=1)],
        incident_facilities=[IncidentFacilityRecord(incident_id="N1", facility_id="F1")],
    )


def test_valid_source_data(dataset: Dataset) -> None:
    result = validate_dataset(dataset)
    assert result.ok, result.errors


def test_valid_minimal_dataset() -> None:
    assert validate_dataset(_minimal_valid_dataset()).ok


def test_duplicate_identifiers() -> None:
    ds = _minimal_valid_dataset()
    ds.suppliers.append(SupplierRecord(id="S1", name="Dup"))
    result = validate_dataset(ds)
    assert any(e.code == "duplicate_id" for e in result.errors)


def test_missing_reference() -> None:
    ds = _minimal_valid_dataset()
    ds.produces.append(ProducesRecord(facility_id="F1", item_id="MISSING", lead_time_days=1))
    result = validate_dataset(ds)
    assert any(e.code == "missing_reference" for e in result.errors)


def test_invalid_relationship_endpoint_types_via_missing_ids() -> None:
    ds = _minimal_valid_dataset()
    ds.used_in.append(
        UsedInRecord(constituent_item_id="I1", parent_item_id="NOPE", quantity=1)
    )
    result = validate_dataset(ds)
    assert any(e.code == "missing_reference" for e in result.errors)


def test_duplicate_relationship_records() -> None:
    ds = _minimal_valid_dataset()
    ds.produces.append(ProducesRecord(facility_id="F1", item_id="I1", lead_time_days=5))
    result = validate_dataset(ds)
    assert any(e.code == "duplicate_relationship" for e in result.errors)


def test_conflicting_relationship_records() -> None:
    ds = _minimal_valid_dataset()
    ds.produces.append(ProducesRecord(facility_id="F1", item_id="I1", lead_time_days=9))
    result = validate_dataset(ds)
    assert any(e.code == "conflicting_relationship" for e in result.errors)


def test_cyclic_bom() -> None:
    ds = _minimal_valid_dataset()
    ds.used_in.append(
        UsedInRecord(constituent_item_id="I2", parent_item_id="I1", quantity=1)
    )
    result = validate_dataset(ds)
    assert any(e.code == "cyclic_bom" for e in result.errors)


def test_invalid_order_ownership() -> None:
    ds = _minimal_valid_dataset()
    ds.orders[0] = OrderRecord(
        id="O1", customer_id="UNKNOWN", status="pending", due_date=date(2026, 1, 1)
    )
    result = validate_dataset(ds)
    assert any(e.code == "missing_reference" for e in result.errors)


def test_order_without_items() -> None:
    ds = _minimal_valid_dataset()
    ds.order_items = []
    result = validate_dataset(ds)
    assert any(e.code == "order_without_items" for e in result.errors)


def test_incident_without_facility() -> None:
    ds = _minimal_valid_dataset()
    ds.incident_facilities = []
    result = validate_dataset(ds)
    assert any(e.code == "incident_without_facility" for e in result.errors)


def test_conflicting_used_in_quantity() -> None:
    ds = _minimal_valid_dataset()
    ds.used_in.append(
        UsedInRecord(constituent_item_id="I1", parent_item_id="I2", quantity=99)
    )
    result = validate_dataset(ds)
    assert any(e.code == "conflicting_relationship" for e in result.errors)


def test_raise_if_invalid() -> None:
    ds = _minimal_valid_dataset()
    ds.incident_facilities = []
    with pytest.raises(Exception):
        validate_dataset(ds).raise_if_invalid()


def test_deepcopy_isolation() -> None:
    a = _minimal_valid_dataset()
    b = deepcopy(a)
    b.items.append(ItemRecord(id="I9", name="X", category="component"))
    assert len(a.items) == 2
