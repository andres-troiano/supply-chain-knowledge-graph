"""Source-specific schemas for ERP, Procurement, and Risk Monitoring.

These models intentionally differ from the M1 canonical domain model.
ERP is the authoritative master catalog for supplier and facility identity.
Procurement and Risk use independent opaque identifiers.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field

from supply_chain_kg.models import IncidentStatus, IncidentType, ItemCategory, OrderStatus

NonEmpty = Annotated[str, Field(min_length=1)]


# ---------------------------------------------------------------------------
# ERP — authoritative master catalog + BOM / orders
# ---------------------------------------------------------------------------


class ERPSupplier(BaseModel):
    supplier_code: NonEmpty
    legal_name: NonEmpty
    registration_country: NonEmpty
    trade_name: str | None = None


class ERPFacility(BaseModel):
    plant_code: NonEmpty
    plant_name: NonEmpty
    country: NonEmpty
    city: NonEmpty
    address_line: str | None = None
    postal_code: str | None = None
    operator_supplier_code: NonEmpty


class ERPItem(BaseModel):
    item_code: NonEmpty
    description: NonEmpty
    category: ItemCategory


class ERPCustomer(BaseModel):
    customer_code: NonEmpty
    customer_name: NonEmpty


class ERPOrder(BaseModel):
    order_number: NonEmpty
    customer_code: NonEmpty
    status: OrderStatus
    due_date: date


class ERPOrderLine(BaseModel):
    order_number: NonEmpty
    item_code: NonEmpty
    quantity: float = Field(gt=0)


class ERPBomLine(BaseModel):
    constituent_item_code: NonEmpty
    parent_item_code: NonEmpty
    quantity: float = Field(gt=0)


class ERPAffiliation(BaseModel):
    """Known facility-to-supplier affiliation (authoritative OPERATES source)."""

    plant_code: NonEmpty
    supplier_code: NonEmpty


# ---------------------------------------------------------------------------
# Procurement — production / sourcing (PRODUCES)
# ---------------------------------------------------------------------------


class ProcurementVendor(BaseModel):
    vendor_id: NonEmpty
    vendor_name: NonEmpty
    country: str | None = None
    city: str | None = None


class ProcurementSite(BaseModel):
    site_id: NonEmpty
    site_name: NonEmpty
    country: str | None = None
    city: str | None = None
    address: str | None = None
    postal_code: str | None = None
    vendor_id: NonEmpty


class ProcurementVendorSite(BaseModel):
    """Non-authoritative ownership assertion used as matching context only."""

    vendor_id: NonEmpty
    site_id: NonEmpty


class ProcurementSourcing(BaseModel):
    site_id: NonEmpty
    item_code: NonEmpty  # shared with ERP item master
    production_lead_time_days: int = Field(ge=0)


# ---------------------------------------------------------------------------
# Risk monitoring — incidents (AFFECTS)
# ---------------------------------------------------------------------------


class RiskOrganization(BaseModel):
    org_id: NonEmpty
    org_name: NonEmpty
    country: str | None = None


class RiskFacility(BaseModel):
    location_id: NonEmpty
    location_name: NonEmpty
    country: str | None = None
    city: str | None = None
    address: str | None = None
    postal_code: str | None = None
    org_id: NonEmpty


class RiskIncident(BaseModel):
    incident_ref: NonEmpty
    incident_type: IncidentType
    reported_date: date
    status: IncidentStatus


class RiskIncidentImpact(BaseModel):
    incident_ref: NonEmpty
    location_id: NonEmpty


# ---------------------------------------------------------------------------
# Bundled sources
# ---------------------------------------------------------------------------


class ERPCatalog(BaseModel):
    suppliers: list[ERPSupplier]
    facilities: list[ERPFacility]
    items: list[ERPItem]
    customers: list[ERPCustomer]
    orders: list[ERPOrder]
    order_lines: list[ERPOrderLine]
    bom: list[ERPBomLine]
    affiliations: list[ERPAffiliation]


class ProcurementSources(BaseModel):
    vendors: list[ProcurementVendor]
    sites: list[ProcurementSite]
    vendor_sites: list[ProcurementVendorSite]
    sourcing: list[ProcurementSourcing]


class RiskSources(BaseModel):
    organizations: list[RiskOrganization]
    facilities: list[RiskFacility]
    incidents: list[RiskIncident]
    impacts: list[RiskIncidentImpact]


class HeterogeneousSources(BaseModel):
    """Complementary structured enterprise sources for one integration world."""

    erp: ERPCatalog
    procurement: ProcurementSources
    risk: RiskSources
