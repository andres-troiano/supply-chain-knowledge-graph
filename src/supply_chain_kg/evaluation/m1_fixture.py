"""Build the small M1-derived heterogeneous integration fixture.

Preserves M1 canonical identities and expected query outcomes while exposing
challenging name/attribute variants through opaque procurement and risk IDs.
"""

from __future__ import annotations

import csv
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.entity_resolution.models import EntityType, SourceSystem
from supply_chain_kg.evaluation.ground_truth import (
    EvaluationGroundTruth,
    IdentityMapping,
    RelationshipFact,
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
from supply_chain_kg.models import Dataset

FIXTURE_ROOT = REPO_ROOT / "data" / "heterogeneous" / "m1_fixture"

# Opaque source identifiers (independent of canonical SUP-/FAC- ids)
PROC_VENDOR = {
    "SUP-001": "PV-88101",
    "SUP-002": "PV-88202",
    "SUP-003": "PV-88303",
    "SUP-004": "PV-88404",
}
PROC_SITE = {
    "FAC-001": "PS-77101",
    "FAC-002": "PS-77202",
    "FAC-003": "PS-77303",
    "FAC-004": "PS-77404",
    "FAC-005": "PS-77505",
}
RISK_ORG = {
    "SUP-001": "RO-55101",
    "SUP-004": "RO-55404",
}
RISK_LOC = {
    "FAC-001": "RL-44101",
    "FAC-002": "RL-44202",
    "FAC-005": "RL-44505",
}

# Extra hard-negative / no-match records
NO_MATCH_VENDOR = "PV-89999"
NO_MATCH_SITE = "PS-79999"
NO_MATCH_ORG = "RO-59999"
NO_MATCH_LOC = "RL-49999"


def build_m1_heterogeneous_sources(canonical: Dataset | None = None) -> HeterogeneousSources:
    if canonical is None:
        canonical = load_dataset(REPO_ROOT / "data" / "synthetic")

    supplier_reg = {
        "SUP-001": "Germany",
        "SUP-002": "United States",
        "SUP-003": "Sweden",
        "SUP-004": "United Kingdom",
    }
    facility_addr = {
        "FAC-001": ("Industriestrasse 12", "70173"),
        "FAC-002": ("Fertigungsring 4", "01067"),
        "FAC-003": ("1-2-3 Nanko-kita", "554-0031"),
        "FAC-004": ("Hamngatan 8", "41106"),
        "FAC-005": ("Trafford Park Road 22", "M17 1PB"),
    }

    erp = ERPCatalog(
        suppliers=[
            ERPSupplier(
                supplier_code=s.id,
                legal_name=s.name,
                registration_country=supplier_reg[s.id],
            )
            for s in canonical.suppliers
        ],
        facilities=[
            ERPFacility(
                plant_code=f.id,
                plant_name=f.name,
                country=f.country,
                city=f.city,
                address_line=facility_addr[f.id][0],
                postal_code=facility_addr[f.id][1],
                operator_supplier_code=f.supplier_id,
            )
            for f in canonical.facilities
        ],
        items=[
            ERPItem(item_code=i.id, description=i.name, category=i.category)
            for i in canonical.items
        ],
        customers=[
            ERPCustomer(customer_code=c.id, customer_name=c.name)
            for c in canonical.customers
        ],
        orders=[
            ERPOrder(
                order_number=o.id,
                customer_code=o.customer_id,
                status=o.status,
                due_date=o.due_date,
            )
            for o in canonical.orders
        ],
        order_lines=[
            ERPOrderLine(order_number=r.order_id, item_code=r.item_id, quantity=r.quantity)
            for r in canonical.order_items
        ],
        bom=[
            ERPBomLine(
                constituent_item_code=r.constituent_item_id,
                parent_item_code=r.parent_item_id,
                quantity=r.quantity,
            )
            for r in canonical.used_in
        ],
        affiliations=[
            ERPAffiliation(plant_code=f.id, supplier_code=f.supplier_id)
            for f in canonical.facilities
        ],
    )

    # Procurement with controlled name corruptions
    vendors = [
        ProcurementVendor(
            vendor_id=PROC_VENDOR["SUP-001"],
            vendor_name="meridian components",  # case + suffix stripped
            country="Germany",
            city="Stuttgart",
        ),
        ProcurementVendor(
            vendor_id=PROC_VENDOR["SUP-002"],
            vendor_name="Pacific Precision Parts",  # missing Inc.
            country="USA",  # alias
            city="Osaka",
        ),
        ProcurementVendor(
            vendor_id=PROC_VENDOR["SUP-003"],
            vendor_name="Nordic Casting AB",
            country="Sweden",
            city="Gothenburg",
        ),
        ProcurementVendor(
            vendor_id=PROC_VENDOR["SUP-004"],
            vendor_name="Atlas Electronics Limited",  # Ltd -> Limited
            country="United Kingdom",
            city="Manchester",
        ),
        # Hard negative: similar name, different org, no ERP counterpart
        ProcurementVendor(
            vendor_id=NO_MATCH_VENDOR,
            vendor_name="Meridian Components AG",
            country="Switzerland",
            city="Zurich",
        ),
    ]

    sites = [
        ProcurementSite(
            site_id=PROC_SITE["FAC-001"],
            site_name="Meridan Stuttgart Plant",  # typo
            country="Germany",
            city="Stuttgart",
            address="Industriestrasse 12",
            postal_code="70173",
            vendor_id=PROC_VENDOR["SUP-001"],
        ),
        ProcurementSite(
            site_id=PROC_SITE["FAC-002"],
            site_name="Meridian Dresden Plant",
            country="Germany",
            city="Dresden",
            address="Fertigungsring 4",
            postal_code="01067",
            vendor_id=PROC_VENDOR["SUP-001"],
        ),
        ProcurementSite(
            site_id=PROC_SITE["FAC-003"],
            site_name="Pacific Osaka Works",
            country="Japan",
            city="Osaka",
            address="1-2-3 Nanko-kita",
            postal_code="554-0031",
            vendor_id=PROC_VENDOR["SUP-002"],
        ),
        ProcurementSite(
            site_id=PROC_SITE["FAC-004"],
            site_name="Nordic Gothenburg Foundry",
            country="Sweden",
            city="Göteborg",  # accent
            address="Hamngatan 8",
            postal_code="41106",
            vendor_id=PROC_VENDOR["SUP-003"],
        ),
        ProcurementSite(
            site_id=PROC_SITE["FAC-005"],
            site_name="Atlas Mcr Works",  # abbreviation
            country="UK",
            city="Manchester",
            address="Trafford Park Road 22",
            postal_code="M17 1PB",
            vendor_id=PROC_VENDOR["SUP-004"],
        ),
        # No-match site: looks similar to Stuttgart plant but different city/org
        ProcurementSite(
            site_id=NO_MATCH_SITE,
            site_name="Meridian Stuttgart Depot",
            country="Germany",
            city="Stuttgart",
            address="Lagerstrasse 1",
            postal_code="70174",
            vendor_id=NO_MATCH_VENDOR,
        ),
    ]

    vendor_sites = [
        ProcurementVendorSite(vendor_id=s.vendor_id, site_id=s.site_id) for s in sites
    ]
    sourcing = [
        ProcurementSourcing(
            site_id=PROC_SITE[r.facility_id],
            item_code=r.item_id,
            production_lead_time_days=r.lead_time_days,
        )
        for r in canonical.produces
    ]

    # Risk orgs/facilities covering incidents (Meridian + Atlas)
    organizations = [
        RiskOrganization(
            org_id=RISK_ORG["SUP-001"],
            org_name="MERIDIAN COMPONENTS GMBH",  # case
            country="Germany",
        ),
        RiskOrganization(
            org_id=RISK_ORG["SUP-004"],
            org_name="Atlas Electronics Ltd",
            country="United Kingdom",
        ),
        RiskOrganization(
            org_id=NO_MATCH_ORG,
            org_name="Meridian Industrial Holdings",
            country="Germany",
        ),
    ]
    risk_facilities = [
        RiskFacility(
            location_id=RISK_LOC["FAC-001"],
            location_name="Plant Stuttgart — Meridian",  # token reorder / punctuation
            country="Germany",
            city="Stuttgart",
            address="Industriestr. 12",
            postal_code="70173",
            org_id=RISK_ORG["SUP-001"],
        ),
        RiskFacility(
            location_id=RISK_LOC["FAC-002"],
            location_name="Meridian Dresden Plant",
            country="Germany",
            city="Dresden",
            address="Fertigungsring 4",
            postal_code="01067",
            org_id=RISK_ORG["SUP-001"],
        ),
        RiskFacility(
            location_id=RISK_LOC["FAC-005"],
            location_name="Atlas Manchester Works",
            country="United Kingdom",
            city="Manchester",
            address="Trafford Park Road 22",
            postal_code="M17 1PB",
            org_id=RISK_ORG["SUP-004"],
        ),
        RiskFacility(
            location_id=NO_MATCH_LOC,
            location_name="Meridian Stuttgart Warehouse",
            country="Germany",
            city="Stuttgart",
            address="Speicherweg 9",
            postal_code="70176",
            org_id=NO_MATCH_ORG,
        ),
    ]
    incidents = [
        RiskIncident(
            incident_ref=i.id,
            incident_type=i.type,
            reported_date=i.start_date,
            status=i.status,
        )
        for i in canonical.incidents
    ]
    impacts = [
        RiskIncidentImpact(
            incident_ref=r.incident_id,
            location_id=RISK_LOC[r.facility_id],
        )
        for r in canonical.incident_facilities
    ]

    return HeterogeneousSources(
        erp=erp,
        procurement=ProcurementSources(
            vendors=vendors,
            sites=sites,
            vendor_sites=vendor_sites,
            sourcing=sourcing,
        ),
        risk=RiskSources(
            organizations=organizations,
            facilities=risk_facilities,
            incidents=incidents,
            impacts=impacts,
        ),
    )


def build_m1_ground_truth(canonical: Dataset | None = None) -> EvaluationGroundTruth:
    if canonical is None:
        canonical = load_dataset(REPO_ROOT / "data" / "synthetic")

    mappings: list[IdentityMapping] = []
    for can_id, src_id in PROC_VENDOR.items():
        labels = ["superficial_name"]
        if can_id == "SUP-001":
            labels = ["superficial_name", "suffix_variation"]
        if can_id == "SUP-002":
            labels = ["suffix_variation", "country_alias"]
        if can_id == "SUP-004":
            labels = ["abbreviation", "suffix_variation"]
        mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=src_id,
                entity_type=EntityType.SUPPLIER,
                canonical_id=can_id,
                difficulty_labels=labels,
            )
        )
    mappings.append(
        IdentityMapping(
            source_system=SourceSystem.PROCUREMENT,
            source_record_id=NO_MATCH_VENDOR,
            entity_type=EntityType.SUPPLIER,
            canonical_id=None,
            difficulty_labels=["hard_negative", "no_match"],
        )
    )

    facility_labels = {
        "FAC-001": ["typographical_errors"],
        "FAC-002": ["superficial_name", "same_supplier_facility"],
        "FAC-003": ["superficial_name"],
        "FAC-004": ["accents"],
        "FAC-005": ["abbreviations"],
    }
    for can_id, src_id in PROC_SITE.items():
        mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=src_id,
                entity_type=EntityType.FACILITY,
                canonical_id=can_id,
                difficulty_labels=facility_labels[can_id],
            )
        )
    mappings.append(
        IdentityMapping(
            source_system=SourceSystem.PROCUREMENT,
            source_record_id=NO_MATCH_SITE,
            entity_type=EntityType.FACILITY,
            canonical_id=None,
            difficulty_labels=["hard_negative", "no_match", "same_city_ambiguity"],
        )
    )

    for can_id, src_id in RISK_ORG.items():
        mappings.append(
            IdentityMapping(
                source_system=SourceSystem.RISK,
                source_record_id=src_id,
                entity_type=EntityType.SUPPLIER,
                canonical_id=can_id,
                difficulty_labels=["superficial_name"],
            )
        )
    mappings.append(
        IdentityMapping(
            source_system=SourceSystem.RISK,
            source_record_id=NO_MATCH_ORG,
            entity_type=EntityType.SUPPLIER,
            canonical_id=None,
            difficulty_labels=["hard_negative", "no_match"],
        )
    )
    for can_id, src_id in RISK_LOC.items():
        labels = ["superficial_name"]
        if can_id == "FAC-001":
            labels = ["token_reordering", "punctuation"]
        if can_id == "FAC-002":
            labels = ["same_supplier_facility"]
        mappings.append(
            IdentityMapping(
                source_system=SourceSystem.RISK,
                source_record_id=src_id,
                entity_type=EntityType.FACILITY,
                canonical_id=can_id,
                difficulty_labels=labels,
            )
        )
    mappings.append(
        IdentityMapping(
            source_system=SourceSystem.RISK,
            source_record_id=NO_MATCH_LOC,
            entity_type=EntityType.FACILITY,
            canonical_id=None,
            difficulty_labels=["hard_negative", "no_match"],
        )
    )

    rels: list[RelationshipFact] = []
    for f in canonical.facilities:
        rels.append(
            RelationshipFact(
                relationship_type="OPERATES",
                start_label="Supplier",
                start_id=f.supplier_id,
                end_label="Facility",
                end_id=f.id,
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for r in canonical.produces:
        rels.append(
            RelationshipFact(
                relationship_type="PRODUCES",
                start_label="Facility",
                start_id=r.facility_id,
                end_label="Item",
                end_id=r.item_id,
                properties={"lead_time_days": r.lead_time_days},
                source_origin="procurement",
                depends_on_er=True,
            )
        )
    for r in canonical.used_in:
        rels.append(
            RelationshipFact(
                relationship_type="USED_IN",
                start_label="Item",
                start_id=r.constituent_item_id,
                end_label="Item",
                end_id=r.parent_item_id,
                properties={"quantity": r.quantity},
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for o in canonical.orders:
        rels.append(
            RelationshipFact(
                relationship_type="PLACES",
                start_label="Customer",
                start_id=o.customer_id,
                end_label="Order",
                end_id=o.id,
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for r in canonical.order_items:
        rels.append(
            RelationshipFact(
                relationship_type="REQUIRED_BY",
                start_label="Item",
                start_id=r.item_id,
                end_label="Order",
                end_id=r.order_id,
                properties={"quantity": r.quantity},
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for r in canonical.incident_facilities:
        rels.append(
            RelationshipFact(
                relationship_type="AFFECTS",
                start_label="Incident",
                start_id=r.incident_id,
                end_label="Facility",
                end_id=r.facility_id,
                source_origin="risk",
                depends_on_er=True,
            )
        )

    return EvaluationGroundTruth(
        partition="m1_fixture",
        identity_mappings=mappings,
        reference_dataset=canonical,
        in_scope_relationships=rels,
        excluded_no_match_records=[
            NO_MATCH_VENDOR,
            NO_MATCH_SITE,
            NO_MATCH_ORG,
            NO_MATCH_LOC,
        ],
        notes="M1-derived fixture; opaque procurement/risk IDs; hard negatives included",
    )


def _write_models(path: Path, rows: list, fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            payload = row.model_dump(mode="json")
            writer.writerow({k: ("" if payload.get(k) is None else payload.get(k)) for k in fieldnames})


def write_heterogeneous_sources(sources: HeterogeneousSources, root: Path) -> Path:
    """Persist ERP / procurement / risk CSVs loadable by ``load_heterogeneous_sources``."""
    root = Path(root)
    erp = sources.erp
    _write_models(
        root / "erp" / "suppliers.csv",
        erp.suppliers,
        ["supplier_code", "legal_name", "registration_country", "trade_name"],
    )
    _write_models(
        root / "erp" / "facilities.csv",
        erp.facilities,
        [
            "plant_code",
            "plant_name",
            "country",
            "city",
            "address_line",
            "postal_code",
            "operator_supplier_code",
        ],
    )
    _write_models(
        root / "erp" / "items.csv",
        erp.items,
        ["item_code", "description", "category"],
    )
    _write_models(
        root / "erp" / "customers.csv",
        erp.customers,
        ["customer_code", "customer_name"],
    )
    _write_models(
        root / "erp" / "orders.csv",
        erp.orders,
        ["order_number", "customer_code", "status", "due_date"],
    )
    _write_models(
        root / "erp" / "order_lines.csv",
        erp.order_lines,
        ["order_number", "item_code", "quantity"],
    )
    _write_models(
        root / "erp" / "bom.csv",
        erp.bom,
        ["constituent_item_code", "parent_item_code", "quantity"],
    )
    _write_models(
        root / "erp" / "affiliations.csv",
        erp.affiliations,
        ["plant_code", "supplier_code"],
    )

    proc = sources.procurement
    _write_models(
        root / "procurement" / "vendors.csv",
        proc.vendors,
        ["vendor_id", "vendor_name", "country", "city"],
    )
    _write_models(
        root / "procurement" / "sites.csv",
        proc.sites,
        [
            "site_id",
            "site_name",
            "country",
            "city",
            "address",
            "postal_code",
            "vendor_id",
        ],
    )
    _write_models(
        root / "procurement" / "vendor_sites.csv",
        proc.vendor_sites,
        ["vendor_id", "site_id"],
    )
    _write_models(
        root / "procurement" / "sourcing.csv",
        proc.sourcing,
        ["site_id", "item_code", "production_lead_time_days"],
    )

    risk = sources.risk
    _write_models(
        root / "risk" / "organizations.csv",
        risk.organizations,
        ["org_id", "org_name", "country"],
    )
    _write_models(
        root / "risk" / "facilities.csv",
        risk.facilities,
        [
            "location_id",
            "location_name",
            "country",
            "city",
            "address",
            "postal_code",
            "org_id",
        ],
    )
    _write_models(
        root / "risk" / "incidents.csv",
        risk.incidents,
        ["incident_ref", "incident_type", "reported_date", "status"],
    )
    _write_models(
        root / "risk" / "impacts.csv",
        risk.impacts,
        ["incident_ref", "location_id"],
    )
    return root


def write_m1_fixture(root: Path | None = None) -> Path:
    """Materialize fixture CSVs under data/heterogeneous/m1_fixture."""
    root = root or FIXTURE_ROOT
    return write_heterogeneous_sources(build_m1_heterogeneous_sources(), root)
