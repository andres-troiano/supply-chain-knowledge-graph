"""Adapters that map source-specific schemas to matching records and catalogs.

Schema mapping lives here; entity matching and Neo4j ingestion do not.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingRecord,
    MasterCandidate,
    SourceSystem,
)
from supply_chain_kg.integration.source_models import (
    ERPAffiliation,
    ERPBomLine,
    ERPCatalog,
    ERPCustomer,
    ERPFacility,
    ERPItem,
    ERPOrder,
    ERPOrderLine,
    ERPSupplier,
    HeterogeneousSources,
    ProcurementSite,
    ProcurementSources,
    ProcurementSourcing,
    ProcurementVendor,
    ProcurementVendorSite,
    RiskFacility,
    RiskIncident,
    RiskIncidentImpact,
    RiskOrganization,
    RiskSources,
)

T = TypeVar("T", bound=BaseModel)


class SourceLoadError(ValueError):
    """Raised when heterogeneous source files cannot be loaded."""


def _load_csv(path: Path, model: type[T]) -> list[T]:
    if not path.exists():
        raise SourceLoadError(f"Missing source file: {path}")
    records: list[T] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SourceLoadError(f"CSV has no header: {path}")
        for row_number, row in enumerate(reader, start=2):
            cleaned = {
                k: (v.strip() if isinstance(v, str) else v)
                for k, v in row.items()
                if k is not None
            }
            # Empty optional strings -> None
            for key, value in list(cleaned.items()):
                if value == "":
                    cleaned[key] = None
            try:
                records.append(model.model_validate(cleaned))
            except ValidationError as exc:
                raise SourceLoadError(
                    f"Invalid record in {path.name} line {row_number}: {exc}"
                ) from exc
    return records


def load_erp_catalog(erp_dir: Path) -> ERPCatalog:
    return ERPCatalog(
        suppliers=_load_csv(erp_dir / "suppliers.csv", ERPSupplier),
        facilities=_load_csv(erp_dir / "facilities.csv", ERPFacility),
        items=_load_csv(erp_dir / "items.csv", ERPItem),
        customers=_load_csv(erp_dir / "customers.csv", ERPCustomer),
        orders=_load_csv(erp_dir / "orders.csv", ERPOrder),
        order_lines=_load_csv(erp_dir / "order_lines.csv", ERPOrderLine),
        bom=_load_csv(erp_dir / "bom.csv", ERPBomLine),
        affiliations=_load_csv(erp_dir / "affiliations.csv", ERPAffiliation),
    )


def load_procurement(procurement_dir: Path) -> ProcurementSources:
    return ProcurementSources(
        vendors=_load_csv(procurement_dir / "vendors.csv", ProcurementVendor),
        sites=_load_csv(procurement_dir / "sites.csv", ProcurementSite),
        vendor_sites=_load_csv(procurement_dir / "vendor_sites.csv", ProcurementVendorSite),
        sourcing=_load_csv(procurement_dir / "sourcing.csv", ProcurementSourcing),
    )


def load_risk(risk_dir: Path) -> RiskSources:
    return RiskSources(
        organizations=_load_csv(risk_dir / "organizations.csv", RiskOrganization),
        facilities=_load_csv(risk_dir / "facilities.csv", RiskFacility),
        incidents=_load_csv(risk_dir / "incidents.csv", RiskIncident),
        impacts=_load_csv(risk_dir / "impacts.csv", RiskIncidentImpact),
    )


def load_heterogeneous_sources(root: Path) -> HeterogeneousSources:
    root = root.resolve()
    return HeterogeneousSources(
        erp=load_erp_catalog(root / "erp"),
        procurement=load_procurement(root / "procurement"),
        risk=load_risk(root / "risk"),
    )


def build_master_catalog(erp: ERPCatalog) -> list[MasterCandidate]:
    """ERP master catalog visible to the resolver (legitimate matching input)."""
    affiliation = {a.plant_code: a.supplier_code for a in erp.affiliations}
    candidates: list[MasterCandidate] = []
    for supplier in erp.suppliers:
        candidates.append(
            MasterCandidate(
                canonical_id=supplier.supplier_code,
                entity_type=EntityType.SUPPLIER,
                name=supplier.legal_name,
                country=supplier.registration_country,
                registration_country=supplier.registration_country,
            )
        )
    for facility in erp.facilities:
        operator = affiliation.get(facility.plant_code, facility.operator_supplier_code)
        candidates.append(
            MasterCandidate(
                canonical_id=facility.plant_code,
                entity_type=EntityType.FACILITY,
                name=facility.plant_name,
                country=facility.country,
                city=facility.city,
                address=facility.address_line,
                postal_code=facility.postal_code,
                operator_supplier_id=operator,
            )
        )
    return candidates


def extract_matching_records(sources: HeterogeneousSources) -> list[MatchingRecord]:
    """External supplier/facility records that require entity linking."""
    records: list[MatchingRecord] = []

    for vendor in sources.procurement.vendors:
        records.append(
            MatchingRecord(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=vendor.vendor_id,
                entity_type=EntityType.SUPPLIER,
                name=vendor.vendor_name,
                country=vendor.country,
                city=vendor.city,
            )
        )
    for site in sources.procurement.sites:
        records.append(
            MatchingRecord(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=site.site_id,
                entity_type=EntityType.FACILITY,
                name=site.site_name,
                country=site.country,
                city=site.city,
                address=site.address,
                postal_code=site.postal_code,
                associated_supplier_source_id=site.vendor_id,
                associated_supplier_source_system=SourceSystem.PROCUREMENT,
            )
        )

    for org in sources.risk.organizations:
        records.append(
            MatchingRecord(
                source_system=SourceSystem.RISK,
                source_record_id=org.org_id,
                entity_type=EntityType.SUPPLIER,
                name=org.org_name,
                country=org.country,
            )
        )
    for facility in sources.risk.facilities:
        records.append(
            MatchingRecord(
                source_system=SourceSystem.RISK,
                source_record_id=facility.location_id,
                entity_type=EntityType.FACILITY,
                name=facility.location_name,
                country=facility.country,
                city=facility.city,
                address=facility.address,
                postal_code=facility.postal_code,
                associated_supplier_source_id=facility.org_id,
                associated_supplier_source_system=SourceSystem.RISK,
            )
        )
    return records


def assert_unique_source_ids(sources: HeterogeneousSources) -> None:
    """Detect duplicate local identifiers within each source system entity type."""

    def _check(label: str, ids: list[str]) -> None:
        seen: set[str] = set()
        dupes: set[str] = set()
        for i in ids:
            if i in seen:
                dupes.add(i)
            seen.add(i)
        if dupes:
            raise SourceLoadError(f"Duplicate {label} ids: {sorted(dupes)}")

    _check("ERP supplier", [s.supplier_code for s in sources.erp.suppliers])
    _check("ERP facility", [f.plant_code for f in sources.erp.facilities])
    _check("procurement vendor", [v.vendor_id for v in sources.procurement.vendors])
    _check("procurement site", [s.site_id for s in sources.procurement.sites])
    _check("risk org", [o.org_id for o in sources.risk.organizations])
    _check("risk facility", [f.location_id for f in sources.risk.facilities])
    _check("risk incident", [i.incident_ref for i in sources.risk.incidents])
