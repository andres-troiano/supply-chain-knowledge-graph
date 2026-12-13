"""Build entity and assertion index collections from frozen M5.0 runtime artifacts."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from supply_chain_kg.semantic.config import (
    COMBINED_GRAPH,
    INDEX_SCHEMA_VERSION,
    ITEM_CATALOG,
    PROVENANCE_BUNDLE,
    REPRESENTATION_VERSION,
    load_freeze_identity,
)
from supply_chain_kg.semantic.models import IndexCollection, IndexUnit
from supply_chain_kg.semantic.text_builders import (
    assertion_unit,
    build_assertion_text,
    build_facility_text,
    build_incident_text,
    build_item_text,
    build_supplier_text,
    entity_unit,
    parse_evidence_spans,
    validate_span_against_document,
)

ENTITY_TYPES = ("Supplier", "Facility", "Item", "Incident")


@dataclass
class IndexBuildReport:
    representation_version: str
    index_schema_version: str
    freeze: dict[str, Any]
    entity_counts: dict[str, int] = field(default_factory=dict)
    assertion_count: int = 0
    total_units: int = 0
    span_validation: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_item_catalog(path: Path | None = None) -> dict[str, dict[str, Any]]:
    data = json.loads((path or ITEM_CATALOG).read_text(encoding="utf-8"))
    return {e["item_id"]: e for e in data.get("entries") or [] if e.get("item_id")}


def build_entity_units(
    graph_dir: Path | None = None,
    catalog_path: Path | None = None,
) -> list[IndexUnit]:
    root = graph_dir or COMBINED_GRAPH
    catalog = load_item_catalog(catalog_path)
    units: list[IndexUnit] = []

    for row in _read_csv(root / "suppliers.csv"):
        eid = row["id"]
        name = (row.get("name") or "").strip() or None
        text = build_supplier_text(entity_id=eid, name=name)
        units.append(
            entity_unit(
                entity_type="Supplier",
                entity_id=eid,
                embedding_text=text,
                metadata={
                    "name": name,
                    "descriptive_richness": "name_only" if name else "minimal",
                },
            )
        )

    for row in _read_csv(root / "facilities.csv"):
        eid = row["id"]
        name = (row.get("name") or "").strip() or None
        city = (row.get("city") or "").strip() or None
        country = (row.get("country") or "").strip() or None
        supplier_id = (row.get("supplier_id") or "").strip() or None
        text = build_facility_text(
            entity_id=eid,
            name=name,
            city=city,
            country=country,
            supplier_id=supplier_id,
        )
        units.append(
            entity_unit(
                entity_type="Facility",
                entity_id=eid,
                embedding_text=text,
                metadata={
                    "name": name,
                    "city": city,
                    "country": country,
                    "supplier_id": supplier_id,
                    "descriptive_richness": "name_location",
                },
            )
        )

    for row in _read_csv(root / "items.csv"):
        eid = row["id"]
        graph_name = (row.get("name") or "").strip() or None
        category = (row.get("category") or "").strip() or None
        cat = catalog.get(eid) or {}
        canonical = (cat.get("canonical_name") or "").strip() or None
        aliases = [str(a) for a in (cat.get("aliases") or []) if a]
        text = build_item_text(
            entity_id=eid,
            category=category,
            canonical_name=canonical,
            aliases=aliases,
            graph_name=graph_name,
        )
        units.append(
            entity_unit(
                entity_type="Item",
                entity_id=eid,
                embedding_text=text,
                metadata={
                    "graph_name": graph_name,
                    "canonical_name": canonical,
                    "aliases": aliases,
                    "category": category,
                    "descriptive_richness": "catalog" if canonical else "opaque_graph_name",
                },
            )
        )

    for row in _read_csv(root / "incidents.csv"):
        eid = row["id"]
        itype = (row.get("type") or "").strip() or None
        status = (row.get("status") or "").strip() or None
        start_date = (row.get("start_date") or "").strip() or None
        description = (row.get("description") or "").strip() or None
        text = build_incident_text(
            entity_id=eid,
            incident_type=itype,
            status=status,
            start_date=start_date,
            description=description,
        )
        richness = "narrative" if description else ("categorical" if itype or status else "minimal")
        units.append(
            entity_unit(
                entity_type="Incident",
                entity_id=eid,
                embedding_text=text,
                metadata={
                    "type": itype,
                    "status": status,
                    "start_date": start_date,
                    "has_description": bool(description),
                    "descriptive_richness": richness,
                },
            )
        )

    return units


def build_assertion_units(
    bundle_path: Path | None = None,
) -> tuple[list[IndexUnit], dict[str, Any]]:
    raw = json.loads((bundle_path or PROVENANCE_BUNDLE).read_text(encoding="utf-8"))
    docs = {d["document_id"]: d for d in raw.get("documents") or []}
    decisions = {d["assertion_uid"]: d for d in raw.get("decisions") or []}
    units: list[IndexUnit] = []
    span_ok = 0
    span_checked = 0
    span_mismatch = 0

    for a in raw.get("assertions") or []:
        uid = a["assertion_uid"]
        spans = parse_evidence_spans(a.get("evidence_spans_json"))
        quotes = [str(s.get("quote") or "") for s in spans if s.get("quote")]
        doc = docs.get(a.get("document_id"))
        doc_text = (doc or {}).get("text")
        for sp in spans:
            report = validate_span_against_document(document_text=doc_text, span=sp)
            if report["has_offsets"] and report["offsets_match_quote"] is not None:
                span_checked += 1
                if report["offsets_match_quote"]:
                    span_ok += 1
                else:
                    span_mismatch += 1

        text = build_assertion_text(
            predicate=a.get("predicate") or "",
            polarity=a.get("polarity") or "",
            modality=a.get("modality") or "",
            evidence_quotes=quotes,
            source_stance=a.get("source_stance"),
            attributed_to=a.get("attributed_to"),
        )
        dec = decisions.get(uid) or {}
        meta = {
            "document_id": a.get("document_id"),
            "predicate": a.get("predicate"),
            "polarity": a.get("polarity"),
            "modality": a.get("modality"),
            "source_stance": a.get("source_stance"),
            "disposition": dec.get("disposition"),
            "support_role": dec.get("support_role"),
            "materialization_status": dec.get("materialization_status"),
            "eligible_for_materialization": dec.get("eligible_for_materialization"),
            "subject_canonical_id": dec.get("subject_canonical_id"),
            "object_canonical_id": dec.get("object_canonical_id"),
            "fact_id": dec.get("fact_id"),
            "decision_uid": dec.get("decision_uid"),
            "evidence_quotes": quotes,
            # Operational — not part of embedding text
            "descriptive_richness": "evidence_quote" if quotes else "qualifiers_only",
        }
        units.append(assertion_unit(assertion_uid=uid, embedding_text=text, metadata=meta))

    span_stats = {
        "spans_offset_checked": span_checked,
        "spans_offsets_match_quote": span_ok,
        "spans_offset_mismatch": span_mismatch,
        "documents_in_bundle": len(docs),
        "assertions": len(units),
    }
    return units, span_stats


def build_index_collections(
    *,
    graph_dir: Path | None = None,
    catalog_path: Path | None = None,
    bundle_path: Path | None = None,
    freeze_path: Path | None = None,
) -> tuple[list[IndexUnit], list[IndexUnit], IndexBuildReport]:
    freeze = load_freeze_identity(freeze_path)
    entities = build_entity_units(graph_dir=graph_dir, catalog_path=catalog_path)
    assertions, span_stats = build_assertion_units(bundle_path=bundle_path)

    entity_counts: dict[str, int] = {}
    for u in entities:
        et = str(u.metadata.get("entity_type"))
        entity_counts[et] = entity_counts.get(et, 0) + 1

    report = IndexBuildReport(
        representation_version=REPRESENTATION_VERSION,
        index_schema_version=INDEX_SCHEMA_VERSION,
        freeze={
            "world_version": freeze.get("world_version"),
            "aggregate_sha256": freeze.get("aggregate_sha256"),
            "stage": freeze.get("stage"),
        },
        entity_counts=entity_counts,
        assertion_count=len(assertions),
        total_units=len(entities) + len(assertions),
        span_validation=span_stats,
        limitations=[
            "Customer and Order entities are excluded from the entity embedding collection.",
            "Documents without persisted assertions are not represented in the assertion collection.",
            "Information omitted by knowledge extraction is not recoverable from assertion quotes alone.",
            "Full original documents are not indexed in M5.3a.",
            "CanonicalFact records are not indexed as semantic text units.",
        ],
        notes=[
            "Item embedding text uses item_catalog.json canonical names and aliases.",
            "Structured incidents without descriptions use categorical attributes only.",
            "Promotion/disposition metadata is stored separately from embedding text.",
        ],
    )
    return entities, assertions, report


def units_to_jsonable(units: list[IndexUnit]) -> list[dict[str, Any]]:
    return [asdict(u) | {"collection": u.collection.value} for u in units]
