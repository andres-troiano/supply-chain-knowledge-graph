"""Reproducible synthetic benchmark generator for M2.

Development and test partitions use disjoint supplier/facility identity spaces
(separate seeds and id prefixes) to reduce leakage across partitions.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from random import Random

from supply_chain_kg.entity_resolution.models import EntityType, SourceSystem
from supply_chain_kg.evaluation import GENERATOR_VERSION
from supply_chain_kg.evaluation.corruption import CORRUPTION_FREQUENCIES, corrupt_record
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
from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    OrderStatus,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.validation import validate_dataset

COUNTRIES_CITIES = [
    ("Germany", "Stuttgart", "Industriestrasse", "70"),
    ("Germany", "Dresden", "Fertigungsring", "01"),
    ("Germany", "Munich", "Werkstrasse", "80"),
    ("Japan", "Osaka", "Nanko-kita", "554"),
    ("Japan", "Tokyo", "Minato", "105"),
    ("Sweden", "Gothenburg", "Hamngatan", "411"),
    ("Sweden", "Malmo", "Industrigatan", "211"),
    ("United Kingdom", "Manchester", "Trafford Park Road", "M17"),
    ("United Kingdom", "Birmingham", "Aston Way", "B6"),
    ("United States", "Cleveland", "Industrial Pkwy", "441"),
    ("United States", "Austin", "Tech Ridge", "787"),
    ("France", "Lyon", "Rue de l'Industrie", "690"),
    ("Italy", "Turin", "Via Plant", "101"),
    ("Spain", "Bilbao", "Calle Fabrica", "480"),
    ("Poland", "Wroclaw", "ul. Fabryczna", "50"),
    ("Netherlands", "Eindhoven", "High Tech Campus", "565"),
    ("Austria", "Graz", "Werksweg", "802"),
    ("Switzerland", "Basel", "Rheinstrasse", "405"),
    ("South Korea", "Busan", "Gongdan-ro", "467"),
    ("Canada", "Hamilton", "Steelway", "L8"),
]

SUPPLIER_ROOTS = [
    "Meridian", "Pacific", "Nordic", "Atlas", "Helix", "Vertex", "Summit",
    "Cascade", "Orion", "Nimbus", "Pinnacle", "Cobalt", "Granite", "Silverline",
    "Ironclad", "Bluepeak", "Amber", "Cedar", "Falcon", "Harbor", "Kinetic",
    "Lumen", "Magnet", "Nova", "Orbit", "Prism", "Quantum", "Ridge", "Solace",
    "Titan", "Umbra", "Vortex", "Willow", "Zenith", "Apex", "Beacon", "Cipher",
    "Delta", "Ember", "Forge", "Glacier", "Horizon", "Ivory", "Jade", "Keystone",
]

COMPANY_KINDS = [
    "Components", "Precision Parts", "Casting", "Electronics", "Manufacturing",
    "Systems", "Industrial", "Sensors", "Metals", "Automation",
]

LEGAL = ["GmbH", "Ltd.", "Inc.", "AB", "LLC", "Corp.", "AG", "S.A."]


@dataclass(frozen=True)
class GeneratorConfig:
    partition: str
    seed: int
    n_suppliers: int = 120
    facilities_per_supplier_min: int = 1
    facilities_per_supplier_max: int = 3
    n_items: int = 220
    n_customers: int = 12
    n_orders: int = 280
    n_incidents: int = 45
    n_no_match_suppliers: int = 12
    n_no_match_facilities: int = 15
    id_prefix: str = "D"  # D=dev, T=test
    multi_facility_incident_rate: float = 0.25


@dataclass
class GeneratedWorld:
    config: GeneratorConfig
    canonical: Dataset
    sources: HeterogeneousSources
    ground_truth: EvaluationGroundTruth
    metadata: dict


def _opaque_id(rng: Random, prefix: str) -> str:
    return f"{prefix}-{rng.randint(100000, 999999)}"


def _supplier_name(rng: Random) -> str:
    return f"{rng.choice(SUPPLIER_ROOTS)} {rng.choice(COMPANY_KINDS)} {rng.choice(LEGAL)}"


def _facility_name(supplier_name: str, city: str, rng: Random) -> str:
    root = supplier_name.split()[0]
    kind = rng.choice(["Plant", "Works", "Foundry", "Factory", "Campus"])
    return f"{root} {city} {kind}"


def generate_world(config: GeneratorConfig) -> GeneratedWorld:
    rng = Random(config.seed)
    prefix = config.id_prefix

    # --- Canonical suppliers / facilities ---
    suppliers: list[SupplierRecord] = []
    facilities: list[FacilityRecord] = []
    erp_suppliers: list[ERPSupplier] = []
    erp_facilities: list[ERPFacility] = []
    affiliations: list[ERPAffiliation] = []
    supplier_reg: dict[str, str] = {}
    facility_meta: dict[str, tuple[str, str, str, str]] = {}

    for i in range(1, config.n_suppliers + 1):
        sid = f"{prefix}SUP-{i:04d}"
        name = _supplier_name(rng)
        country, city, street, postal_stem = rng.choice(COUNTRIES_CITIES)
        # Registration country may differ from facility countries
        reg_country = country if rng.random() < 0.7 else rng.choice(COUNTRIES_CITIES)[0]
        suppliers.append(SupplierRecord(id=sid, name=name))
        supplier_reg[sid] = reg_country
        erp_suppliers.append(
            ERPSupplier(
                supplier_code=sid,
                legal_name=name,
                registration_country=reg_country,
            )
        )
        n_fac = rng.randint(
            config.facilities_per_supplier_min, config.facilities_per_supplier_max
        )
        used_cities: set[str] = set()
        for j in range(n_fac):
            fid = f"{prefix}FAC-{i:04d}{j+1:02d}"
            f_country, f_city, f_street, f_postal = rng.choice(COUNTRIES_CITIES)
            # Prefer unique city per supplier when possible
            attempts = 0
            while f_city in used_cities and attempts < 8:
                f_country, f_city, f_street, f_postal = rng.choice(COUNTRIES_CITIES)
                attempts += 1
            used_cities.add(f_city)
            fname = _facility_name(name, f_city, rng)
            addr = f"{f_street} {rng.randint(1, 120)}"
            postal = f"{f_postal}{rng.randint(10, 99)}"
            facilities.append(
                FacilityRecord(
                    id=fid,
                    name=fname,
                    country=f_country,
                    city=f_city,
                    supplier_id=sid,
                )
            )
            erp_facilities.append(
                ERPFacility(
                    plant_code=fid,
                    plant_name=fname,
                    country=f_country,
                    city=f_city,
                    address_line=addr,
                    postal_code=postal,
                    operator_supplier_code=sid,
                )
            )
            affiliations.append(ERPAffiliation(plant_code=fid, supplier_code=sid))
            facility_meta[fid] = (addr, postal, f_country, f_city)

    # --- Items + multi-level acyclic BOM ---
    categories = [
        ItemCategory.RAW_MATERIAL,
        ItemCategory.COMPONENT,
        ItemCategory.COMPONENT,
        ItemCategory.SUBASSEMBLY,
        ItemCategory.SUBASSEMBLY,
        ItemCategory.FINISHED_PRODUCT,
    ]
    items: list[ItemRecord] = []
    erp_items: list[ERPItem] = []
    for i in range(1, config.n_items + 1):
        iid = f"{prefix}ITM-{i:04d}"
        cat = categories[(i - 1) % len(categories)]
        name = f"Item-{i:04d}-{cat.value}"
        items.append(ItemRecord(id=iid, name=name, category=cat))
        erp_items.append(ERPItem(item_code=iid, description=name, category=cat))

    used_in: list[UsedInRecord] = []
    # Layer edges: lower index -> higher index only => acyclic
    for i in range(1, config.n_items):
        if rng.random() < 0.55:
            parent = min(config.n_items, i + rng.randint(1, 8))
            if parent == i:
                continue
            used_in.append(
                UsedInRecord(
                    constituent_item_id=f"{prefix}ITM-{i:04d}",
                    parent_item_id=f"{prefix}ITM-{parent:04d}",
                    quantity=float(rng.choice([1, 2, 3, 4])),
                )
            )
    # Shared components: extra edges from early items into mid/late parents
    for _ in range(config.n_items // 5):
        c = rng.randint(1, max(2, config.n_items // 3))
        p = rng.randint(c + 1, config.n_items)
        edge = (f"{prefix}ITM-{c:04d}", f"{prefix}ITM-{p:04d}")
        if any(
            u.constituent_item_id == edge[0] and u.parent_item_id == edge[1]
            for u in used_in
        ):
            continue
        used_in.append(
            UsedInRecord(
                constituent_item_id=edge[0],
                parent_item_id=edge[1],
                quantity=float(rng.choice([1, 2])),
            )
        )

    # --- PRODUCES: single- and multi-source items ---
    produces: list[ProducesRecord] = []
    facility_ids = [f.id for f in facilities]
    item_ids = [i.id for i in items]
    # Ensure every facility produces something
    for fid in facility_ids:
        n_prod = rng.randint(1, 4)
        chosen = rng.sample(item_ids, k=min(n_prod, len(item_ids)))
        for iid in chosen:
            produces.append(
                ProducesRecord(
                    facility_id=fid,
                    item_id=iid,
                    lead_time_days=rng.randint(3, 45),
                )
            )
    # Multi-source items
    for iid in rng.sample(item_ids, k=min(40, len(item_ids))):
        alts = rng.sample(facility_ids, k=min(2, len(facility_ids)))
        for fid in alts:
            if any(p.facility_id == fid and p.item_id == iid for p in produces):
                continue
            produces.append(
                ProducesRecord(
                    facility_id=fid,
                    item_id=iid,
                    lead_time_days=rng.randint(3, 45),
                )
            )

    # --- Customers / orders ---
    customers: list[CustomerRecord] = []
    erp_customers: list[ERPCustomer] = []
    for i in range(1, config.n_customers + 1):
        cid = f"{prefix}CUS-{i:03d}"
        cname = f"Customer {prefix} {i:03d} AG"
        customers.append(CustomerRecord(id=cid, name=cname))
        erp_customers.append(ERPCustomer(customer_code=cid, customer_name=cname))

    orders: list[OrderRecord] = []
    order_items: list[OrderItemRecord] = []
    erp_orders: list[ERPOrder] = []
    erp_lines: list[ERPOrderLine] = []
    statuses = [OrderStatus.PENDING] * 6 + [OrderStatus.COMPLETED] * 3 + [OrderStatus.CANCELLED]
    finished = [i.id for i in items if i.category == ItemCategory.FINISHED_PRODUCT]
    if not finished:
        finished = item_ids[-20:]
    for i in range(1, config.n_orders + 1):
        oid = f"{prefix}ORD-{i:04d}"
        cust = rng.choice(customers).id
        status = rng.choice(statuses)
        due = date(2026, 1, 1) + timedelta(days=rng.randint(0, 200))
        orders.append(OrderRecord(id=oid, customer_id=cust, status=status, due_date=due))
        erp_orders.append(
            ERPOrder(order_number=oid, customer_code=cust, status=status, due_date=due)
        )
        for item_id in rng.sample(finished, k=rng.randint(1, min(3, len(finished)))):
            qty = float(rng.randint(1, 20))
            order_items.append(OrderItemRecord(order_id=oid, item_id=item_id, quantity=qty))
            erp_lines.append(
                ERPOrderLine(order_number=oid, item_code=item_id, quantity=qty)
            )

    # --- Incidents ---
    incidents: list[IncidentRecord] = []
    incident_facilities: list[IncidentFacilityRecord] = []
    risk_incidents: list[RiskIncident] = []
    risk_impacts: list[RiskIncidentImpact] = []
    types = list(IncidentType)
    for i in range(1, config.n_incidents + 1):
        iid = f"{prefix}INC-{i:03d}"
        itype = rng.choice(types)
        start = date(2026, 2, 1) + timedelta(days=rng.randint(0, 90))
        status = rng.choice([IncidentStatus.OPEN, IncidentStatus.OPEN, IncidentStatus.MITIGATED])
        incidents.append(
            IncidentRecord(id=iid, type=itype, start_date=start, status=status)
        )
        risk_incidents.append(
            RiskIncident(
                incident_ref=iid,
                incident_type=itype,
                reported_date=start,
                status=status,
            )
        )
        n_aff = 2 if rng.random() < config.multi_facility_incident_rate else 1
        affected = rng.sample(facility_ids, k=min(n_aff, len(facility_ids)))
        for fid in affected:
            incident_facilities.append(
                IncidentFacilityRecord(incident_id=iid, facility_id=fid)
            )

    canonical = Dataset(
        suppliers=suppliers,
        facilities=facilities,
        items=items,
        customers=customers,
        orders=orders,
        incidents=incidents,
        produces=produces,
        used_in=used_in,
        order_items=order_items,
        incident_facilities=incident_facilities,
    )
    validate_dataset(canonical).raise_if_invalid()

    # --- External sources with corruption + opaque ids ---
    identity_mappings: list[IdentityMapping] = []
    proc_vendors: list[ProcurementVendor] = []
    proc_sites: list[ProcurementSite] = []
    proc_vendor_sites: list[ProcurementVendorSite] = []
    proc_sourcing: list[ProcurementSourcing] = []
    risk_orgs: list[RiskOrganization] = []
    risk_facilities: list[RiskFacility] = []

    supplier_to_proc: dict[str, str] = {}
    facility_to_proc: dict[str, str] = {}
    supplier_to_risk: dict[str, str] = {}
    facility_to_risk: dict[str, str] = {}

    # Procurement vendors for all suppliers
    for s in suppliers:
        vid = _opaque_id(rng, "PV")
        supplier_to_proc[s.id] = vid
        corr = corrupt_record(
            name=s.name,
            country=supplier_reg[s.id],
            city=None,
            address=None,
            postal_code=None,
            rng=rng,
        )
        proc_vendors.append(
            ProcurementVendor(
                vendor_id=vid,
                vendor_name=corr.name,
                country=corr.country,
                city=corr.city,
            )
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=vid,
                entity_type=EntityType.SUPPLIER,
                canonical_id=s.id,
                difficulty_labels=corr.labels or ["superficial_name"],
            )
        )

    for f in facilities:
        sid = _opaque_id(rng, "PS")
        facility_to_proc[f.id] = sid
        addr, postal, country, city = facility_meta[f.id]
        corr = corrupt_record(
            name=f.name,
            country=country,
            city=city,
            address=addr,
            postal_code=postal,
            rng=rng,
        )
        vendor_id = supplier_to_proc[f.supplier_id]
        proc_sites.append(
            ProcurementSite(
                site_id=sid,
                site_name=corr.name,
                country=corr.country,
                city=corr.city,
                address=corr.address,
                postal_code=corr.postal_code,
                vendor_id=vendor_id,
            )
        )
        proc_vendor_sites.append(
            ProcurementVendorSite(vendor_id=vendor_id, site_id=sid)
        )
        labels = list(corr.labels)
        if sum(1 for x in facilities if x.supplier_id == f.supplier_id) > 1:
            labels.append("same_supplier_facility")
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=sid,
                entity_type=EntityType.FACILITY,
                canonical_id=f.id,
                difficulty_labels=sorted(set(labels)) or ["superficial_name"],
            )
        )

    for p in produces:
        proc_sourcing.append(
            ProcurementSourcing(
                site_id=facility_to_proc[p.facility_id],
                item_code=p.item_id,
                production_lead_time_days=p.lead_time_days,
            )
        )

    # Risk orgs/facilities for facilities that appear in incidents (+ some extras)
    affected_facility_ids = {r.facility_id for r in incident_facilities}
    risk_supplier_ids = {f.supplier_id for f in facilities if f.id in affected_facility_ids}
    # Add a few extra suppliers for coverage diversity
    extra_suppliers = rng.sample(
        [s.id for s in suppliers if s.id not in risk_supplier_ids],
        k=min(15, max(0, len(suppliers) - len(risk_supplier_ids))),
    )
    risk_supplier_ids |= set(extra_suppliers)

    for sid in sorted(risk_supplier_ids):
        org_id = _opaque_id(rng, "RO")
        supplier_to_risk[sid] = org_id
        s = next(x for x in suppliers if x.id == sid)
        corr = corrupt_record(
            name=s.name,
            country=supplier_reg[sid],
            city=None,
            address=None,
            postal_code=None,
            rng=rng,
        )
        risk_orgs.append(
            RiskOrganization(org_id=org_id, org_name=corr.name, country=corr.country)
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.RISK,
                source_record_id=org_id,
                entity_type=EntityType.SUPPLIER,
                canonical_id=sid,
                difficulty_labels=corr.labels or ["superficial_name"],
            )
        )

    risk_facility_targets = set(affected_facility_ids)
    for fid in rng.sample(facility_ids, k=min(40, len(facility_ids))):
        risk_facility_targets.add(fid)

    for fid in sorted(risk_facility_targets):
        f = next(x for x in facilities if x.id == fid)
        if f.supplier_id not in supplier_to_risk:
            continue
        loc_id = _opaque_id(rng, "RL")
        facility_to_risk[fid] = loc_id
        addr, postal, country, city = facility_meta[fid]
        corr = corrupt_record(
            name=f.name,
            country=country,
            city=city,
            address=addr,
            postal_code=postal,
            rng=rng,
        )
        risk_facilities.append(
            RiskFacility(
                location_id=loc_id,
                location_name=corr.name,
                country=corr.country,
                city=corr.city,
                address=corr.address,
                postal_code=corr.postal_code,
                org_id=supplier_to_risk[f.supplier_id],
            )
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.RISK,
                source_record_id=loc_id,
                entity_type=EntityType.FACILITY,
                canonical_id=fid,
                difficulty_labels=corr.labels or ["superficial_name"],
            )
        )

    for row in incident_facilities:
        loc = facility_to_risk.get(row.facility_id)
        if loc is None:
            # Ensure coverage: create risk facility if missing
            f = next(x for x in facilities if x.id == row.facility_id)
            if f.supplier_id not in supplier_to_risk:
                org_id = _opaque_id(rng, "RO")
                supplier_to_risk[f.supplier_id] = org_id
                s = next(x for x in suppliers if x.id == f.supplier_id)
                risk_orgs.append(
                    RiskOrganization(
                        org_id=org_id,
                        org_name=s.name,
                        country=supplier_reg[f.supplier_id],
                    )
                )
                identity_mappings.append(
                    IdentityMapping(
                        source_system=SourceSystem.RISK,
                        source_record_id=org_id,
                        entity_type=EntityType.SUPPLIER,
                        canonical_id=f.supplier_id,
                        difficulty_labels=["superficial_name"],
                    )
                )
            loc = _opaque_id(rng, "RL")
            facility_to_risk[row.facility_id] = loc
            addr, postal, country, city = facility_meta[row.facility_id]
            risk_facilities.append(
                RiskFacility(
                    location_id=loc,
                    location_name=f.name,
                    country=country,
                    city=city,
                    address=addr,
                    postal_code=postal,
                    org_id=supplier_to_risk[f.supplier_id],
                )
            )
            identity_mappings.append(
                IdentityMapping(
                    source_system=SourceSystem.RISK,
                    source_record_id=loc,
                    entity_type=EntityType.FACILITY,
                    canonical_id=row.facility_id,
                    difficulty_labels=["superficial_name"],
                )
            )
        risk_impacts.append(
            RiskIncidentImpact(incident_ref=row.incident_id, location_id=loc)
        )

    # Hard negatives / no-match records
    for i in range(config.n_no_match_suppliers):
        vid = _opaque_id(rng, "PV")
        # Similar to a real supplier name
        base = rng.choice(suppliers).name.split()[0]
        name = f"{base} Holdings {rng.choice(LEGAL)}"
        proc_vendors.append(
            ProcurementVendor(
                vendor_id=vid,
                vendor_name=name,
                country=rng.choice(COUNTRIES_CITIES)[0],
                city=rng.choice(COUNTRIES_CITIES)[1],
            )
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=vid,
                entity_type=EntityType.SUPPLIER,
                canonical_id=None,
                difficulty_labels=["hard_negative", "no_match"],
            )
        )
        org_id = _opaque_id(rng, "RO")
        risk_orgs.append(
            RiskOrganization(
                org_id=org_id,
                org_name=name,
                country=rng.choice(COUNTRIES_CITIES)[0],
            )
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.RISK,
                source_record_id=org_id,
                entity_type=EntityType.SUPPLIER,
                canonical_id=None,
                difficulty_labels=["hard_negative", "no_match"],
            )
        )

    for i in range(config.n_no_match_facilities):
        # Same city as a real facility, similar name, different org
        real = rng.choice(facilities)
        site_id = _opaque_id(rng, "PS")
        vendor_id = rng.choice(
            [m.source_record_id for m in identity_mappings
             if m.canonical_id is None and m.entity_type == EntityType.SUPPLIER
             and m.source_system == SourceSystem.PROCUREMENT]
        )
        name = f"{real.name.split()[0]} {real.city} Depot"
        proc_sites.append(
            ProcurementSite(
                site_id=site_id,
                site_name=name,
                country=real.country,
                city=real.city,
                address=f"Alt Street {rng.randint(1, 50)}",
                postal_code=f"X{rng.randint(100, 999)}",
                vendor_id=vendor_id,
            )
        )
        proc_vendor_sites.append(
            ProcurementVendorSite(vendor_id=vendor_id, site_id=site_id)
        )
        identity_mappings.append(
            IdentityMapping(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=site_id,
                entity_type=EntityType.FACILITY,
                canonical_id=None,
                difficulty_labels=[
                    "hard_negative",
                    "no_match",
                    "same_city_ambiguity",
                ],
            )
        )

    erp = ERPCatalog(
        suppliers=erp_suppliers,
        facilities=erp_facilities,
        items=erp_items,
        customers=erp_customers,
        orders=erp_orders,
        order_lines=erp_lines,
        bom=[
            ERPBomLine(
                constituent_item_code=u.constituent_item_id,
                parent_item_code=u.parent_item_id,
                quantity=u.quantity,
            )
            for u in used_in
        ],
        affiliations=affiliations,
    )
    sources = HeterogeneousSources(
        erp=erp,
        procurement=ProcurementSources(
            vendors=proc_vendors,
            sites=proc_sites,
            vendor_sites=proc_vendor_sites,
            sourcing=proc_sourcing,
        ),
        risk=RiskSources(
            organizations=risk_orgs,
            facilities=risk_facilities,
            incidents=risk_incidents,
            impacts=risk_impacts,
        ),
    )

    rels: list[RelationshipFact] = []
    for f in facilities:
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
    for p in produces:
        rels.append(
            RelationshipFact(
                relationship_type="PRODUCES",
                start_label="Facility",
                start_id=p.facility_id,
                end_label="Item",
                end_id=p.item_id,
                properties={"lead_time_days": p.lead_time_days},
                source_origin="procurement",
                depends_on_er=True,
            )
        )
    for u in used_in:
        rels.append(
            RelationshipFact(
                relationship_type="USED_IN",
                start_label="Item",
                start_id=u.constituent_item_id,
                end_label="Item",
                end_id=u.parent_item_id,
                properties={"quantity": u.quantity},
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for o in orders:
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
    for oi in order_items:
        rels.append(
            RelationshipFact(
                relationship_type="REQUIRED_BY",
                start_label="Item",
                start_id=oi.item_id,
                end_label="Order",
                end_id=oi.order_id,
                properties={"quantity": oi.quantity},
                source_origin="erp",
                depends_on_er=False,
            )
        )
    for af in incident_facilities:
        rels.append(
            RelationshipFact(
                relationship_type="AFFECTS",
                start_label="Incident",
                start_id=af.incident_id,
                end_label="Facility",
                end_id=af.facility_id,
                source_origin="risk",
                depends_on_er=True,
            )
        )

    gt = EvaluationGroundTruth(
        partition=config.partition,
        identity_mappings=identity_mappings,
        reference_dataset=canonical,
        in_scope_relationships=rels,
        excluded_no_match_records=[
            m.source_record_id
            for m in identity_mappings
            if m.canonical_id is None
        ],
        notes="Synthetic world with complete in-scope source coverage for PRODUCES/AFFECTS",
    )

    metadata = {
        "generator_version": GENERATOR_VERSION,
        "config": asdict(config),
        "counts": {
            "suppliers": len(suppliers),
            "facilities": len(facilities),
            "items": len(items),
            "customers": len(customers),
            "orders": len(orders),
            "incidents": len(incidents),
            "produces": len(produces),
            "used_in": len(used_in),
            "order_items": len(order_items),
            "affects": len(incident_facilities),
            "procurement_vendors": len(proc_vendors),
            "procurement_sites": len(proc_sites),
            "risk_orgs": len(risk_orgs),
            "risk_facilities": len(risk_facilities),
            "identity_mappings": len(identity_mappings),
            "no_match_records": sum(1 for m in identity_mappings if m.canonical_id is None),
        },
        "corruption_frequencies": CORRUPTION_FREQUENCIES,
        "content_fingerprint": hashlib.sha256(
            json.dumps(
                {
                    "suppliers": [s.id for s in suppliers],
                    "facilities": [f.id for f in facilities],
                    "seed": config.seed,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()[:16],
    }
    return GeneratedWorld(
        config=config,
        canonical=canonical,
        sources=sources,
        ground_truth=gt,
        metadata=metadata,
    )


DEV_CONFIG = GeneratorConfig(
    partition="development",
    seed=20260301,
    n_suppliers=120,
    n_items=220,
    n_orders=280,
    n_incidents=45,
    id_prefix="D",
)

TEST_CONFIG = GeneratorConfig(
    partition="heldout_test",
    seed=20260399,
    n_suppliers=130,
    n_items=240,
    n_orders=300,
    n_incidents=50,
    id_prefix="T",
)


def generate_partitions() -> dict[str, GeneratedWorld]:
    return {
        "development": generate_world(DEV_CONFIG),
        "heldout_test": generate_world(TEST_CONFIG),
    }


def write_generation_summary(world: GeneratedWorld, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(world.metadata, indent=2), encoding="utf-8")
