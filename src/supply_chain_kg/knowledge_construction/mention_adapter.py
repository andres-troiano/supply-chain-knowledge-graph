"""Adapt document-local entity groups into M2 MatchingRecord inputs."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    EntityType,
    MatchingRecord,
    SourceSystem,
)
from supply_chain_kg.knowledge_construction.models import LocalEntityGroup


DOCUMENT_SOURCE = SourceSystem.RISK


def local_entity_to_matching_record(
    group: LocalEntityGroup,
    *,
    associated_supplier_local_id: str | None = None,
) -> MatchingRecord | None:
    etype = group.entity_type.lower()
    if etype == "supplier":
        entity_type = EntityType.SUPPLIER
    elif etype == "facility":
        entity_type = EntityType.FACILITY
    else:
        return None

    name = str(group.attributes.get("name") or group.surface_forms[0])
    city = _attr(group, "city")
    country = _attr(group, "country")
    # Do not invent country from city.
    return MatchingRecord(
        source_system=DOCUMENT_SOURCE,
        source_record_id=f"{group.document_id}:{group.local_entity_id}",
        entity_type=entity_type,
        name=name,
        city=city,
        country=country,
        address=_attr(group, "address"),
        postal_code=_attr(group, "postal_code"),
        associated_supplier_source_id=(
            f"{group.document_id}:{associated_supplier_local_id}"
            if associated_supplier_local_id
            else None
        ),
        associated_supplier_source_system=DOCUMENT_SOURCE if associated_supplier_local_id else None,
        extra={
            "document_id": group.document_id,
            "local_entity_id": group.local_entity_id,
            "mention_ids": list(group.mention_ids),
            "surface_forms": list(group.surface_forms),
        },
    )


def _attr(group: LocalEntityGroup, key: str) -> str | None:
    value = group.attributes.get(key)
    if value is None or str(value).strip() == "":
        return None
    return str(value).strip()
