"""Unit tests for Pydantic record validation."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from supply_chain_kg.models import (
    FacilityRecord,
    IncidentRecord,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)


def test_valid_supplier() -> None:
    s = SupplierRecord(id="SUP-001", name="Acme")
    assert s.id == "SUP-001"


def test_missing_required_field() -> None:
    with pytest.raises(ValidationError):
        SupplierRecord(id="SUP-001")  # type: ignore[call-arg]


def test_empty_identifier() -> None:
    with pytest.raises(ValidationError):
        SupplierRecord(id="   ", name="Acme")


def test_invalid_item_category() -> None:
    with pytest.raises(ValidationError):
        ItemRecord(id="ITM-001", name="X", category="widget")  # type: ignore[arg-type]


def test_invalid_order_status() -> None:
    with pytest.raises(ValidationError):
        OrderRecord(
            id="ORD-001",
            customer_id="CUS-001",
            status="shipped",  # type: ignore[arg-type]
            due_date=date(2026, 1, 1),
        )


def test_invalid_incident_status() -> None:
    with pytest.raises(ValidationError):
        IncidentRecord(
            id="INC-001",
            type="outage",
            start_date=date(2026, 1, 1),
            status="unknown",  # type: ignore[arg-type]
        )


def test_optional_incident_descriptive_attributes() -> None:
    inc = IncidentRecord(id="INC-001", description="Flooding reported")
    assert inc.type is None
    assert inc.start_date is None
    assert inc.status is None
    assert inc.description == "Flooding reported"


def test_optional_produces_lead_time() -> None:
    prod = ProducesRecord(facility_id="FAC-001", item_id="ITM-001")
    assert prod.lead_time_days is None


def test_invalid_quantity() -> None:
    with pytest.raises(ValidationError):
        OrderItemRecord(order_id="ORD-001", item_id="ITM-001", quantity=0)
    with pytest.raises(ValidationError):
        UsedInRecord(constituent_item_id="A", parent_item_id="B", quantity=-1)


def test_negative_lead_time() -> None:
    with pytest.raises(ValidationError):
        ProducesRecord(facility_id="FAC-001", item_id="ITM-001", lead_time_days=-1)


def test_self_referential_used_in() -> None:
    with pytest.raises(ValidationError):
        UsedInRecord(constituent_item_id="ITM-001", parent_item_id="ITM-001", quantity=1)


def test_invalid_property_types() -> None:
    with pytest.raises(ValidationError):
        ProducesRecord(facility_id="FAC-001", item_id="ITM-001", lead_time_days="soon")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        OrderRecord(
            id="ORD-001",
            customer_id="CUS-001",
            status="pending",
            due_date="not-a-date",  # type: ignore[arg-type]
        )
