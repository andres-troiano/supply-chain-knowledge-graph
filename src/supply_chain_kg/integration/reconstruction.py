"""Canonical graph reconstruction from heterogeneous sources + ER decisions.

ERP ownership (OPERATES), BOM, customers, and orders are authoritative.
Procurement contributes PRODUCES; Risk contributes AFFECTS.
Unresolved / ambiguous endpoints cause relationship quarantine, not invention.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    ResolutionBundle,
    SourceSystem,
)
from supply_chain_kg.integration.source_models import HeterogeneousSources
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


@dataclass
class QuarantinedRelationship:
    source_system: str
    source_record_id: str
    relationship_type: str
    unresolved_endpoints: dict[str, str]
    rejection_reason: str
    details: dict[str, str] = field(default_factory=dict)


@dataclass
class LineageEntry:
    """Lightweight accepted-contribution lineage for M2 reconstruction.

    ``source_record_id`` is the stable natural/composite key for the contributing
    source row (e.g. ``site_id:item_code`` for procurement sourcing,
    ``incident_ref:location_id`` for risk impacts). Optional fields carry the
    relationship object endpoint and attribute contributions when applicable.
    """

    source_system: str
    source_record_id: str
    entity_type: str
    canonical_id: str
    relationship_type: str | None = None
    object_canonical_id: str | None = None
    record_type: str | None = None
    attribute_contributions: dict[str, str] | None = None


@dataclass
class ReconstructionResult:
    dataset: Dataset
    quarantined: list[QuarantinedRelationship]
    lineage: list[LineageEntry]
    incomplete_incidents: list[str]
    ownership_conflicts: list[QuarantinedRelationship]


def _accepted_facility_map(bundle: ResolutionBundle) -> dict[tuple[str, str], str]:
    return bundle.accepted_map(EntityType.FACILITY)


def _decision_status(
    bundle: ResolutionBundle, source_system: str, entity_type: EntityType, source_id: str
) -> DecisionStatus | None:
    for d in bundle.decisions:
        if (
            d.source_system.value == source_system
            and d.entity_type == entity_type
            and d.source_record_id == source_id
        ):
            return d.decision_status
    return None


def reconstruct_canonical_dataset(
    sources: HeterogeneousSources,
    resolution: ResolutionBundle,
) -> ReconstructionResult:
    """Build an M1-compatible Dataset from sources + resolution decisions."""
    erp = sources.erp
    quarantined: list[QuarantinedRelationship] = []
    lineage: list[LineageEntry] = []
    ownership_conflicts: list[QuarantinedRelationship] = []

    facility_map = _accepted_facility_map(resolution)
    supplier_map = resolution.accepted_map(EntityType.SUPPLIER)

    # --- Entities from ERP (canonical) ---
    suppliers = [
        SupplierRecord(id=s.supplier_code, name=s.legal_name) for s in erp.suppliers
    ]
    affiliation = {a.plant_code: a.supplier_code for a in erp.affiliations}
    facilities = [
        FacilityRecord(
            id=f.plant_code,
            name=f.plant_name,
            country=f.country,
            city=f.city,
            supplier_id=affiliation.get(f.plant_code, f.operator_supplier_code),
        )
        for f in erp.facilities
    ]
    items = [
        ItemRecord(id=i.item_code, name=i.description, category=i.category)
        for i in erp.items
    ]
    customers = [
        CustomerRecord(id=c.customer_code, name=c.customer_name) for c in erp.customers
    ]
    orders = [
        OrderRecord(
            id=o.order_number,
            customer_id=o.customer_code,
            status=o.status,
            due_date=o.due_date,
        )
        for o in erp.orders
    ]
    order_items = [
        OrderItemRecord(
            order_id=line.order_number,
            item_id=line.item_code,
            quantity=line.quantity,
        )
        for line in erp.order_lines
    ]
    used_in = [
        UsedInRecord(
            constituent_item_id=b.constituent_item_code,
            parent_item_id=b.parent_item_code,
            quantity=b.quantity,
        )
        for b in erp.bom
    ]

    for s in erp.suppliers:
        lineage.append(
            LineageEntry(
                source_system="erp",
                source_record_id=s.supplier_code,
                entity_type="supplier",
                canonical_id=s.supplier_code,
                record_type="supplier",
            )
        )
    for f in erp.facilities:
        operator = affiliation.get(f.plant_code, f.operator_supplier_code)
        lineage.append(
            LineageEntry(
                source_system="erp",
                source_record_id=f"{operator}:{f.plant_code}",
                entity_type="supplier",
                canonical_id=operator,
                relationship_type="OPERATES",
                object_canonical_id=f.plant_code,
                record_type="affiliation",
            )
        )
    for b in erp.bom:
        lineage.append(
            LineageEntry(
                source_system="erp",
                source_record_id=f"{b.constituent_item_code}:{b.parent_item_code}",
                entity_type="item",
                canonical_id=b.constituent_item_code,
                relationship_type="USED_IN",
                object_canonical_id=b.parent_item_code,
                record_type="bom",
                attribute_contributions={"quantity": str(b.quantity)},
            )
        )
    for o in erp.orders:
        lineage.append(
            LineageEntry(
                source_system="erp",
                source_record_id=o.order_number,
                entity_type="customer",
                canonical_id=o.customer_code,
                relationship_type="PLACES",
                object_canonical_id=o.order_number,
                record_type="order",
            )
        )
    for line in erp.order_lines:
        lineage.append(
            LineageEntry(
                source_system="erp",
                source_record_id=f"{line.order_number}:{line.item_code}",
                entity_type="item",
                canonical_id=line.item_code,
                relationship_type="REQUIRED_BY",
                object_canonical_id=line.order_number,
                record_type="order_line",
                attribute_contributions={"quantity": str(line.quantity)},
            )
        )

    # --- Validate external ownership assertions (do not overwrite OPERATES) ---
    authoritative_operator = {f.id: f.supplier_id for f in facilities}
    for vs in sources.procurement.vendor_sites:
        vendor_canonical = supplier_map.get((SourceSystem.PROCUREMENT.value, vs.vendor_id))
        site_canonical = facility_map.get((SourceSystem.PROCUREMENT.value, vs.site_id))
        if vendor_canonical is None or site_canonical is None:
            continue
        expected = authoritative_operator.get(site_canonical)
        if expected is not None and expected != vendor_canonical:
            conflict = QuarantinedRelationship(
                source_system="procurement",
                source_record_id=f"{vs.vendor_id}:{vs.site_id}",
                relationship_type="OPERATES",
                unresolved_endpoints={
                    "vendor": vs.vendor_id,
                    "site": vs.site_id,
                    "predicted_supplier": vendor_canonical,
                    "authoritative_supplier": expected,
                    "facility": site_canonical,
                },
                rejection_reason="ownership_conflict_with_erp",
            )
            quarantined.append(conflict)
            ownership_conflicts.append(conflict)

    # --- PRODUCES from procurement sourcing ---
    produces: list[ProducesRecord] = []
    produces_seen: dict[tuple[str, str], int] = {}
    item_ids = {i.id for i in items}

    for row in sources.procurement.sourcing:
        status = _decision_status(
            resolution, SourceSystem.PROCUREMENT.value, EntityType.FACILITY, row.site_id
        )
        facility_id = facility_map.get((SourceSystem.PROCUREMENT.value, row.site_id))
        if facility_id is None:
            reason = "unresolved_facility"
            if status == DecisionStatus.AMBIGUOUS:
                reason = "ambiguous_facility"
            elif status == DecisionStatus.UNRESOLVED:
                reason = "unresolved_facility"
            quarantined.append(
                QuarantinedRelationship(
                    source_system="procurement",
                    source_record_id=f"{row.site_id}:{row.item_code}",
                    relationship_type="PRODUCES",
                    unresolved_endpoints={"site_id": row.site_id, "item_code": row.item_code},
                    rejection_reason=reason,
                )
            )
            continue
        if row.item_code not in item_ids:
            quarantined.append(
                QuarantinedRelationship(
                    source_system="procurement",
                    source_record_id=f"{row.site_id}:{row.item_code}",
                    relationship_type="PRODUCES",
                    unresolved_endpoints={"item_code": row.item_code},
                    rejection_reason="unknown_item_code",
                )
            )
            continue
        key = (facility_id, row.item_code)
        if key in produces_seen:
            if produces_seen[key] != row.production_lead_time_days:
                quarantined.append(
                    QuarantinedRelationship(
                        source_system="procurement",
                        source_record_id=f"{row.site_id}:{row.item_code}",
                        relationship_type="PRODUCES",
                        unresolved_endpoints={
                            "facility_id": facility_id,
                            "item_code": row.item_code,
                        },
                        rejection_reason="conflicting_lead_time",
                        details={
                            "existing": str(produces_seen[key]),
                            "incoming": str(row.production_lead_time_days),
                        },
                    )
                )
            continue
        produces_seen[key] = row.production_lead_time_days
        produces.append(
            ProducesRecord(
                facility_id=facility_id,
                item_id=row.item_code,
                lead_time_days=row.production_lead_time_days,
            )
        )
        lineage.append(
            LineageEntry(
                source_system="procurement",
                source_record_id=f"{row.site_id}:{row.item_code}",
                entity_type="facility",
                canonical_id=facility_id,
                relationship_type="PRODUCES",
                object_canonical_id=row.item_code,
                record_type="sourcing",
                attribute_contributions={
                    "lead_time_days": str(row.production_lead_time_days),
                },
            )
        )

    # --- Incidents / AFFECTS from risk ---
    risk_incidents_by_id = {i.incident_ref: i for i in sources.risk.incidents}
    impacts_by_incident: dict[str, list[str]] = {}
    for impact in sources.risk.impacts:
        impacts_by_incident.setdefault(impact.incident_ref, []).append(impact.location_id)

    incidents: list[IncidentRecord] = []
    incident_facilities: list[IncidentFacilityRecord] = []
    incomplete_incidents: list[str] = []
    affects_seen: set[tuple[str, str]] = set()

    for incident_ref, location_ids in sorted(impacts_by_incident.items()):
        src_incident = risk_incidents_by_id.get(incident_ref)
        if src_incident is None:
            quarantined.append(
                QuarantinedRelationship(
                    source_system="risk",
                    source_record_id=incident_ref,
                    relationship_type="AFFECTS",
                    unresolved_endpoints={"incident_ref": incident_ref},
                    rejection_reason="unknown_incident_ref",
                )
            )
            continue

        resolved_facilities: list[str] = []
        unresolved_locations: list[str] = []
        for location_id in location_ids:
            status = _decision_status(
                resolution, SourceSystem.RISK.value, EntityType.FACILITY, location_id
            )
            facility_id = facility_map.get((SourceSystem.RISK.value, location_id))
            if facility_id is None:
                unresolved_locations.append(location_id)
                reason = "unresolved_facility"
                if status == DecisionStatus.AMBIGUOUS:
                    reason = "ambiguous_facility"
                quarantined.append(
                    QuarantinedRelationship(
                        source_system="risk",
                        source_record_id=f"{incident_ref}:{location_id}",
                        relationship_type="AFFECTS",
                        unresolved_endpoints={"location_id": location_id},
                        rejection_reason=reason,
                    )
                )
            else:
                resolved_facilities.append(facility_id)

        if not resolved_facilities:
            # M1 invariant: every persisted incident must affect >= 1 facility.
            quarantined.append(
                QuarantinedRelationship(
                    source_system="risk",
                    source_record_id=incident_ref,
                    relationship_type="Incident",
                    unresolved_endpoints={
                        "locations": ",".join(unresolved_locations),
                    },
                    rejection_reason="incident_without_resolved_facilities",
                )
            )
            incomplete_incidents.append(incident_ref)
            continue

        if unresolved_locations:
            incomplete_incidents.append(incident_ref)

        incidents.append(
            IncidentRecord(
                id=src_incident.incident_ref,
                type=src_incident.incident_type,
                start_date=src_incident.reported_date,
                status=src_incident.status,
            )
        )
        lineage.append(
            LineageEntry(
                source_system="risk",
                source_record_id=src_incident.incident_ref,
                entity_type="incident",
                canonical_id=src_incident.incident_ref,
                record_type="incident",
                attribute_contributions={
                    "type": src_incident.incident_type.value,
                    "start_date": src_incident.reported_date.isoformat(),
                    "status": src_incident.status.value,
                },
            )
        )
        for facility_id in resolved_facilities:
            key = (src_incident.incident_ref, facility_id)
            if key in affects_seen:
                continue
            affects_seen.add(key)
            incident_facilities.append(
                IncidentFacilityRecord(
                    incident_id=src_incident.incident_ref,
                    facility_id=facility_id,
                )
            )
            # Resolve which location_id mapped to this facility for complete keys.
            location_for_facility = next(
                (
                    loc
                    for loc in location_ids
                    if facility_map.get((SourceSystem.RISK.value, loc)) == facility_id
                ),
                None,
            )
            loc_key = (
                f"{src_incident.incident_ref}:{location_for_facility}"
                if location_for_facility
                else src_incident.incident_ref
            )
            lineage.append(
                LineageEntry(
                    source_system="risk",
                    source_record_id=loc_key,
                    entity_type="incident",
                    canonical_id=src_incident.incident_ref,
                    relationship_type="AFFECTS",
                    object_canonical_id=facility_id,
                    record_type="impact",
                )
            )

    # Incidents present in source but never referenced in impacts
    for inc in sources.risk.incidents:
        if inc.incident_ref not in impacts_by_incident:
            quarantined.append(
                QuarantinedRelationship(
                    source_system="risk",
                    source_record_id=inc.incident_ref,
                    relationship_type="Incident",
                    unresolved_endpoints={},
                    rejection_reason="incident_without_impact_rows",
                )
            )
            incomplete_incidents.append(inc.incident_ref)

    dataset = Dataset(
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
    validate_dataset(dataset).raise_if_invalid()

    return ReconstructionResult(
        dataset=dataset,
        quarantined=quarantined,
        lineage=lineage,
        incomplete_incidents=sorted(set(incomplete_incidents)),
        ownership_conflicts=ownership_conflicts,
    )
