"""Pydantic domain models and controlled vocabularies for source data."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, Field, field_validator


NonEmptyId = Annotated[str, Field(min_length=1, pattern=r"^\S.*\S$|^\S$")]
PositiveQuantity = Annotated[float, Field(gt=0)]
NonNegativeLeadTime = Annotated[int, Field(ge=0)]


def _empty_to_none(value: Any) -> Any:
    """Treat blank CSV cells as unknown (None), not as invalid enum/date values."""
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


class ItemCategory(StrEnum):
    COMPONENT = "component"
    SUBASSEMBLY = "subassembly"
    FINISHED_PRODUCT = "finished_product"
    RAW_MATERIAL = "raw_material"


class OrderStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class IncidentStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    MITIGATED = "mitigated"


class IncidentType(StrEnum):
    OUTAGE = "outage"
    QUALITY_ISSUE = "quality_issue"
    NATURAL_DISASTER = "natural_disaster"
    LABOR_STRIKE = "labor_strike"


class SupplierRecord(BaseModel):
    id: NonEmptyId
    name: NonEmptyId


class FacilityRecord(BaseModel):
    id: NonEmptyId
    name: NonEmptyId
    country: NonEmptyId
    city: NonEmptyId
    supplier_id: NonEmptyId


class ItemRecord(BaseModel):
    id: NonEmptyId
    name: NonEmptyId
    category: ItemCategory


class CustomerRecord(BaseModel):
    id: NonEmptyId
    name: NonEmptyId


class OrderRecord(BaseModel):
    id: NonEmptyId
    customer_id: NonEmptyId
    status: OrderStatus
    due_date: date


class IncidentRecord(BaseModel):
    """Canonical incident.

    Descriptive attributes may be unknown (``None``). Absence is not a default
    status/type/date. When present, values must still satisfy the controlled
    vocabularies / date typing. ``description`` preserves the original extracted
    event description when available (document-derived knowledge); structured
    historical sources typically leave it unset.
    """

    id: NonEmptyId
    type: IncidentType | None = None
    start_date: date | None = None
    status: IncidentStatus | None = None
    description: str | None = None

    @field_validator("type", "start_date", "status", "description", mode="before")
    @classmethod
    def blank_optional_to_none(cls, value: Any) -> Any:
        return _empty_to_none(value)


class ProducesRecord(BaseModel):
    """Canonical production edge. ``lead_time_days`` may be unknown (``None``)."""

    facility_id: NonEmptyId
    item_id: NonEmptyId
    lead_time_days: NonNegativeLeadTime | None = None

    @field_validator("lead_time_days", mode="before")
    @classmethod
    def blank_lead_time_to_none(cls, value: Any) -> Any:
        return _empty_to_none(value)


class UsedInRecord(BaseModel):
    constituent_item_id: NonEmptyId
    parent_item_id: NonEmptyId
    quantity: PositiveQuantity

    @field_validator("parent_item_id")
    @classmethod
    def reject_self_reference(cls, parent_item_id: str, info) -> str:
        constituent = info.data.get("constituent_item_id")
        if constituent is not None and constituent == parent_item_id:
            raise ValueError("self-referential USED_IN relationships are not allowed")
        return parent_item_id


class OrderItemRecord(BaseModel):
    order_id: NonEmptyId
    item_id: NonEmptyId
    quantity: PositiveQuantity


class IncidentFacilityRecord(BaseModel):
    incident_id: NonEmptyId
    facility_id: NonEmptyId


class Dataset(BaseModel):
    """Validated in-memory representation of the synthetic source dataset."""

    suppliers: list[SupplierRecord]
    facilities: list[FacilityRecord]
    items: list[ItemRecord]
    customers: list[CustomerRecord]
    orders: list[OrderRecord]
    incidents: list[IncidentRecord]
    produces: list[ProducesRecord]
    used_in: list[UsedInRecord]
    order_items: list[OrderItemRecord]
    incident_facilities: list[IncidentFacilityRecord]
