"""System A: deterministic raw-source RAG corpus.

Uses original observable heterogeneous records, narrative documents, and the
runtime-visible product catalog. No ER joins, gold mappings, or extracted facts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from supply_chain_kg.baselines.units import RagUnit, format_fields
from supply_chain_kg.integration.adapters import load_heterogeneous_sources


def _model_fields(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "model_dump"):
        data = obj.model_dump(mode="json")
    elif isinstance(obj, dict):
        data = dict(obj)
    else:
        data = dict(getattr(obj, "__dict__", {}))
    return data


def _record_unit(
    *,
    system_id: str,
    source: str,
    record_type: str,
    record_id: str,
    fields: dict[str, Any],
) -> RagUnit:
    text = (
        f"SOURCE {source}\n"
        f"RECORD_TYPE {record_type}\n"
        f"SOURCE_ID {record_id}\n"
        f"FIELDS:\n{format_fields(fields)}\n"
        f"ATTRIBUTION original {source} record {record_id}"
    )
    return RagUnit(
        unit_id=f"A:{source}:{record_type}:{record_id}",
        system_id=system_id,
        unit_type="structured_record",
        embedding_text=text,
        source_ids=[record_id],
        metadata={"source": source, "record_type": record_type, "record_id": record_id},
    )


def build_raw_source_corpus(
    *,
    sources_root: Path,
    documents_dir: Path,
    catalog_path: Path,
    system_id: str = "A",
) -> list[RagUnit]:
    sources = load_heterogeneous_sources(sources_root)
    units: list[RagUnit] = []

    erp = sources.erp
    for row in erp.suppliers:
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="supplier",
                record_id=row.supplier_code,
                fields=_model_fields(row),
            )
        )
    for row in erp.facilities:
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="facility",
                record_id=row.plant_code,
                fields=_model_fields(row),
            )
        )
    for row in erp.items:
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="item",
                record_id=row.item_code,
                fields=_model_fields(row),
            )
        )
    for row in erp.customers:
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="customer",
                record_id=row.customer_code,
                fields=_model_fields(row),
            )
        )
    for row in erp.orders:
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="order",
                record_id=row.order_number,
                fields=_model_fields(row),
            )
        )
    for i, row in enumerate(erp.order_lines):
        rid = f"{row.order_number}:{row.item_code}:{i}"
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="order_line",
                record_id=rid,
                fields=_model_fields(row) | {"quantity_unit": "count"},
            )
        )
    for i, row in enumerate(erp.bom):
        rid = f"{row.constituent_item_code}:{row.parent_item_code}:{i}"
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="bom_line",
                record_id=rid,
                fields=_model_fields(row) | {"quantity_unit": "count"},
            )
        )
    for row in erp.affiliations:
        rid = f"{row.supplier_code}:{row.plant_code}"
        units.append(
            _record_unit(
                system_id=system_id,
                source="erp",
                record_type="affiliation",
                record_id=rid,
                fields=_model_fields(row),
            )
        )

    proc = sources.procurement
    for row in proc.vendors:
        units.append(
            _record_unit(
                system_id=system_id,
                source="procurement",
                record_type="vendor",
                record_id=row.vendor_id,
                fields=_model_fields(row),
            )
        )
    for row in proc.sites:
        units.append(
            _record_unit(
                system_id=system_id,
                source="procurement",
                record_type="site",
                record_id=row.site_id,
                fields=_model_fields(row),
            )
        )
    for row in proc.vendor_sites:
        rid = f"{row.vendor_id}:{row.site_id}"
        units.append(
            _record_unit(
                system_id=system_id,
                source="procurement",
                record_type="vendor_site",
                record_id=rid,
                fields=_model_fields(row),
            )
        )
    for row in proc.sourcing:
        rid = f"{row.site_id}:{row.item_code}"
        fields = _model_fields(row)
        fields["production_lead_time_unit"] = "days"
        units.append(
            _record_unit(
                system_id=system_id,
                source="procurement",
                record_type="sourcing",
                record_id=rid,
                fields=fields,
            )
        )

    risk = sources.risk
    for row in risk.organizations:
        units.append(
            _record_unit(
                system_id=system_id,
                source="risk",
                record_type="organization",
                record_id=row.org_id,
                fields=_model_fields(row),
            )
        )
    for row in risk.facilities:
        units.append(
            _record_unit(
                system_id=system_id,
                source="risk",
                record_type="facility",
                record_id=row.location_id,
                fields=_model_fields(row),
            )
        )
    for row in risk.incidents:
        units.append(
            _record_unit(
                system_id=system_id,
                source="risk",
                record_type="incident",
                record_id=row.incident_ref,
                fields=_model_fields(row),
            )
        )
    for i, row in enumerate(risk.impacts):
        rid = f"{row.incident_ref}:{row.location_id}:{i}"
        units.append(
            _record_unit(
                system_id=system_id,
                source="risk",
                record_type="impact",
                record_id=rid,
                fields=_model_fields(row),
            )
        )

    for path in sorted(documents_dir.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc_id = str(doc["document_id"])
        text = (
            f"SOURCE narrative_document\n"
            f"DOCUMENT_ID {doc_id}\n"
            f"TITLE {doc.get('title')}\n"
            f"DOCUMENT_TYPE {doc.get('document_type')}\n"
            f"PUBLICATION_DATE {doc.get('publication_date')}\n"
            f"SOURCE_NAME {doc.get('source_name')}\n"
            f"TEXT:\n{doc.get('text') or ''}\n"
            f"ATTRIBUTION original narrative document {doc_id}"
        )
        units.append(
            RagUnit(
                unit_id=f"A:document:{doc_id}",
                system_id=system_id,
                unit_type="document",
                embedding_text=text,
                source_ids=[doc_id],
                metadata={"document_id": doc_id, "content_hash": doc.get("content_hash")},
            )
        )

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    for entry in catalog.get("entries") or []:
        item_id = str(entry["item_id"])
        text = (
            f"SOURCE product_catalog\n"
            f"ITEM_ID {item_id}\n"
            f"CANONICAL_NAME {entry.get('canonical_name')}\n"
            f"ALIASES {entry.get('aliases')}\n"
            f"ATTRIBUTION runtime-visible product catalog entry {item_id}"
        )
        units.append(
            RagUnit(
                unit_id=f"A:catalog:{item_id}",
                system_id=system_id,
                unit_type="catalog_entry",
                embedding_text=text,
                source_ids=[item_id],
                metadata={"item_id": item_id},
            )
        )

    units.sort(key=lambda u: u.unit_id)
    return units
