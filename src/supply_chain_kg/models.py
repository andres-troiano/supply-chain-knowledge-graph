"""Pydantic domain models and controlled vocabularies for source data."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, field_validator


NonEmptyId = Annotated[str, Field(min_length=1, pattern=r"^\S.*\S$|^\S$")]
PositiveQuantity = Annotated[float, Field(gt=0)]
NonNegativeLeadTime = Annotated[int, Field(ge=0)]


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
    id: NonEmptyId
    type: IncidentType
    start_date: date
    status: IncidentStatus


class ProducesRecord(BaseModel):
    facility_id: NonEmptyId
    item_id: NonEmptyId
    lead_time_days: NonNegativeLeadTime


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
