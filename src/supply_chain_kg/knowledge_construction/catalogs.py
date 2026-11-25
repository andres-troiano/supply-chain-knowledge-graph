"""Load visible base catalogs for knowledge construction (no held-out leakage)."""

from __future__ import annotations

import json
from pathlib import Path

from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.entity_resolution.models import EntityType, MasterCandidate
from supply_chain_kg.knowledge_construction.item_linking import ItemCatalogEntry
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, partition_root
from supply_chain_kg.models import Dataset


def load_partition_base_dataset(
    partition: str,
    *,
    root: Path | None = None,
) -> Dataset:
    base = partition_root(partition, root or DOCUMENTS_ROOT) / "base_graph"
    return load_dataset(base)


def master_candidates_from_dataset(dataset: Dataset) -> list[MasterCandidate]:
    out: list[MasterCandidate] = []
    for s in dataset.suppliers:
        out.append(
            MasterCandidate(
                canonical_id=s.id,
                entity_type=EntityType.SUPPLIER,
                name=s.name,
                country=None,
                registration_country=None,
            )
        )
    for f in dataset.facilities:
        out.append(
            MasterCandidate(
                canonical_id=f.id,
                entity_type=EntityType.FACILITY,
                name=f.name,
                country=f.country,
                city=f.city,
                operator_supplier_id=f.supplier_id,
            )
        )
    return out


def load_item_catalog(
    partition: str,
    *,
    root: Path | None = None,
) -> list[ItemCatalogEntry]:
    path = partition_root(partition, root or DOCUMENTS_ROOT) / "item_catalog.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries: list[ItemCatalogEntry] = []
    for row in payload.get("entries") or []:
        entries.append(
            ItemCatalogEntry(
                item_id=row["item_id"],
                canonical_name=row["canonical_name"],
                item_code=row.get("item_code"),
                aliases=tuple(row.get("aliases") or []),
            )
        )
    return entries


def existing_produces_index(dataset: Dataset) -> dict[tuple[str, str], int | None]:
    return {(p.facility_id, p.item_id): p.lead_time_days for p in dataset.produces}


def existing_operates_index(dataset: Dataset) -> dict[str, str]:
    """Facility id → authoritative supplier id."""
    return {f.id: f.supplier_id for f in dataset.facilities}


def existing_incident_ids(dataset: Dataset) -> set[str]:
    return {i.id for i in dataset.incidents}
