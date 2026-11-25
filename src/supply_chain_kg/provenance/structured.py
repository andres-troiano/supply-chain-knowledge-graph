"""Build structured provenance bundles from M2 reconstruction outputs."""

from __future__ import annotations

import json
from typing import Any

from supply_chain_kg.entity_resolution.models import DecisionStatus, ResolutionBundle
from supply_chain_kg.integration.reconstruction import LineageEntry, ReconstructionResult
from supply_chain_kg.integration.source_models import HeterogeneousSources
from supply_chain_kg.provenance.identity import (
    attribute_fact_id,
    relational_fact_id,
    source_record_uid,
)
from supply_chain_kg.provenance.models import (
    ProvAttributeFactRecord,
    ProvFactRecord,
    ProvenanceBundle,
    ProvSourceRecord,
    ProvSupportLink,
)

_PRED_LABELS = {
    "OPERATES": ("Supplier", "Facility"),
    "PRODUCES": ("Facility", "Item"),
    "USED_IN": ("Item", "Item"),
    "REQUIRED_BY": ("Item", "Order"),
    "PLACES": ("Customer", "Order"),
    "AFFECTS": ("Incident", "Facility"),
}


def _content_for_lineage(
    sources: HeterogeneousSources,
    entry: LineageEntry,
) -> dict[str, Any]:
    sys = entry.source_system
    rtype = entry.record_type or ""
    key = entry.source_record_id
    if sys == "procurement" and rtype == "sourcing":
        site_id, _, item_code = key.partition(":")
        for row in sources.procurement.sourcing:
            if row.site_id == site_id and row.item_code == item_code:
                return row.model_dump()
    if sys == "risk" and rtype == "impact":
        inc, _, loc = key.partition(":")
        for row in sources.risk.impacts:
            if row.incident_ref == inc and row.location_id == loc:
                return row.model_dump()
    if sys == "risk" and rtype == "incident":
        for row in sources.risk.incidents:
            if row.incident_ref == key:
                return {
                    "incident_ref": row.incident_ref,
                    "incident_type": row.incident_type.value,
                    "reported_date": row.reported_date.isoformat(),
                    "status": row.status.value,
                }
    if sys == "erp" and rtype == "affiliation":
        return {"record_key": key, "supplier_id": entry.canonical_id, "facility_id": entry.object_canonical_id}
    if sys == "erp" and rtype == "bom":
        return {"record_key": key, "quantity": (entry.attribute_contributions or {}).get("quantity")}
    if sys == "erp" and rtype == "order":
        return {"order_number": key, "customer_code": entry.canonical_id}
    if sys == "erp" and rtype == "order_line":
        return {"record_key": key, "quantity": (entry.attribute_contributions or {}).get("quantity")}
    if sys == "erp" and rtype == "supplier":
        return {"supplier_code": key}
    return {"record_key": key}


def _mapping_for(
    bundle: ResolutionBundle | None,
    source_system: str,
    source_entity_id: str,
    entity_type: str,
) -> tuple[str | None, str | None]:
    if bundle is None:
        return None, None
    for d in bundle.decisions:
        if (
            d.source_system.value == source_system
            and d.entity_type.value == entity_type
            and d.source_record_id == source_entity_id
            and d.decision_status == DecisionStatus.ACCEPTED
        ):
            return d.matching_method.value, d.decision_reason
    return None, None


def build_structured_provenance(
    result: ReconstructionResult,
    sources: HeterogeneousSources,
    *,
    resolution: ResolutionBundle | None = None,
    dataset_id: str = "m2",
) -> ProvenanceBundle:
    """Convert accepted M2 lineage into a provenance bundle (no quarantined as support)."""
    bundle = ProvenanceBundle(metadata={"path": "structured_m2", "dataset_id": dataset_id})
    facts_by_id: dict[str, ProvFactRecord] = {}
    attrs_by_id: dict[str, ProvAttributeFactRecord] = {}
    records_by_uid: dict[str, ProvSourceRecord] = {}

    for entry in result.lineage:
        if entry.relationship_type is None and entry.record_type == "incident":
            # Incident attribute contributions (entity-level).
            _add_incident_attributes(bundle, attrs_by_id, records_by_uid, entry, sources, dataset_id)
            continue
        if entry.relationship_type is None:
            continue
        if entry.object_canonical_id is None:
            continue

        pred = entry.relationship_type
        subj = entry.canonical_id
        obj = entry.object_canonical_id
        # OPERATES lineage stores supplier as canonical_id / facility as object.
        fact_id = relational_fact_id(pred, subj, obj)
        labels = _PRED_LABELS[pred]
        if fact_id not in facts_by_id:
            facts_by_id[fact_id] = ProvFactRecord(
                fact_id=fact_id,
                predicate=pred,
                subject_id=subj,
                object_id=obj,
                subject_label=labels[0],
                object_label=labels[1],
            )
            bundle.relationship_fact_bindings.append((fact_id, pred, subj, obj))

        record_type = entry.record_type or "record"
        uid = source_record_uid(
            entry.source_system, record_type, entry.source_record_id, dataset_id=dataset_id
        )
        if uid not in records_by_uid:
            map_src_id = entry.source_record_id.split(":")[0]
            map_etype = "facility" if entry.source_system == "procurement" else (
                "facility" if entry.source_system == "risk" and record_type == "impact" else entry.entity_type
            )
            if entry.source_system == "risk" and record_type == "impact":
                map_src_id = entry.source_record_id.split(":", 1)[-1]
            method, reason = _mapping_for(resolution, entry.source_system, map_src_id, map_etype)
            records_by_uid[uid] = ProvSourceRecord(
                record_uid=uid,
                source_system=entry.source_system,
                record_type=record_type,
                record_key=entry.source_record_id,
                dataset_id=dataset_id,
                content_json=json.dumps(_content_for_lineage(sources, entry), sort_keys=True),
                mapping_canonical_id=entry.object_canonical_id if entry.source_system != "erp" else None,
                mapping_entity_type=map_etype if entry.source_system != "erp" else None,
                mapping_method=method,
                mapping_reason=reason,
            )
            bundle.source_records.append(records_by_uid[uid])

        bundle.support_links.append(
            ProvSupportLink(
                source_kind="source_record",
                source_id=uid,
                target_kind="fact",
                target_id=fact_id,
                role="supports",
            )
        )

        for attr_name, attr_value in (entry.attribute_contributions or {}).items():
            if pred == "PRODUCES" and attr_name == "lead_time_days":
                owner_kind = "fact"
                owner_id = fact_id
            elif entry.record_type == "incident":
                owner_kind = "entity"
                owner_id = entry.canonical_id
            else:
                # Same-record relationship attributes (e.g. quantity) on the fact.
                owner_kind = "fact"
                owner_id = fact_id
            afid = attribute_fact_id(owner_kind, owner_id, attr_name, attr_value)
            if afid not in attrs_by_id:
                attrs_by_id[afid] = ProvAttributeFactRecord(
                    attr_fact_id=afid,
                    owner_kind=owner_kind,  # type: ignore[arg-type]
                    owner_id=owner_id,
                    attribute_name=attr_name,
                    value=attr_value,
                    value_type="int" if attr_name in {"lead_time_days"} or attr_name == "quantity" else "string",
                )
                bundle.attribute_facts.append(attrs_by_id[afid])
            bundle.support_links.append(
                ProvSupportLink(
                    source_kind="source_record",
                    source_id=uid,
                    target_kind="attribute",
                    target_id=afid,
                    role="supports",
                    contributed_attributes_json=json.dumps([attr_name]),
                )
            )

    bundle.facts = list(facts_by_id.values())
    return bundle


def _add_incident_attributes(
    bundle: ProvenanceBundle,
    attrs_by_id: dict[str, ProvAttributeFactRecord],
    records_by_uid: dict[str, ProvSourceRecord],
    entry: LineageEntry,
    sources: HeterogeneousSources,
    dataset_id: str,
) -> None:
    uid = source_record_uid("risk", "incident", entry.source_record_id, dataset_id=dataset_id)
    if uid not in records_by_uid:
        records_by_uid[uid] = ProvSourceRecord(
            record_uid=uid,
            source_system="risk",
            record_type="incident",
            record_key=entry.source_record_id,
            dataset_id=dataset_id,
            content_json=json.dumps(_content_for_lineage(sources, entry), sort_keys=True),
            mapping_canonical_id=entry.canonical_id,
            mapping_entity_type="incident",
        )
        bundle.source_records.append(records_by_uid[uid])
    for attr_name, attr_value in (entry.attribute_contributions or {}).items():
        afid = attribute_fact_id("entity", entry.canonical_id, attr_name, attr_value)
        if afid not in attrs_by_id:
            attrs_by_id[afid] = ProvAttributeFactRecord(
                attr_fact_id=afid,
                owner_kind="entity",
                owner_id=entry.canonical_id,
                attribute_name=attr_name,
                value=attr_value,
            )
            bundle.attribute_facts.append(attrs_by_id[afid])
        bundle.support_links.append(
            ProvSupportLink(
                source_kind="source_record",
                source_id=uid,
                target_kind="attribute",
                target_id=afid,
                role="supports",
                contributed_attributes_json=json.dumps([attr_name]),
            )
        )
