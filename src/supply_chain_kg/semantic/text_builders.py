"""Deterministic embedding-text builders (M5.3 representation v1)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from supply_chain_kg.semantic.config import REPRESENTATION_VERSION
from supply_chain_kg.semantic.models import IndexCollection, IndexUnit


def source_text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_supplier_text(*, entity_id: str, name: str | None) -> str:
    parts = ["Entity type: Supplier."]
    if name:
        parts.append(f"Name: {name}.")
    return " ".join(parts)


def build_facility_text(
    *,
    entity_id: str,
    name: str | None,
    city: str | None = None,
    country: str | None = None,
    supplier_id: str | None = None,
) -> str:
    parts = ["Entity type: Facility."]
    if name:
        parts.append(f"Name: {name}.")
    loc = ", ".join(p for p in [city, country] if p)
    if loc:
        parts.append(f"Location: {loc}.")
    if supplier_id:
        parts.append(f"Operated under supplier {supplier_id}.")
    return " ".join(parts)


def build_item_text(
    *,
    entity_id: str,
    category: str | None,
    canonical_name: str | None,
    aliases: list[str] | None = None,
    graph_name: str | None = None,
) -> str:
    """Prefer catalog canonical name/aliases; graph name is opaque and secondary."""
    parts = ["Entity type: Item."]
    if canonical_name:
        parts.append(f"Name: {canonical_name}.")
    elif graph_name:
        parts.append(f"Graph name: {graph_name}.")
    if aliases:
        cleaned = [a for a in aliases if a and a != canonical_name]
        if cleaned:
            parts.append("Also known as: " + "; ".join(cleaned) + ".")
    if category:
        parts.append(f"Category: {category}.")
    parts.append(f"Item code: {entity_id}.")
    return " ".join(parts)


def build_incident_text(
    *,
    entity_id: str,
    incident_type: str | None,
    status: str | None,
    start_date: str | None,
    description: str | None,
) -> str:
    parts = ["Entity type: Incident."]
    if description and description.strip():
        parts.append(description.strip())
    # Structured incidents may lack narrative; use known categorical attributes only.
    cats: list[str] = []
    if incident_type and str(incident_type).strip():
        cats.append(f"type={incident_type}")
    if status and str(status).strip():
        cats.append(f"status={status}")
    if start_date and str(start_date).strip():
        cats.append(f"start_date={start_date}")
    if cats:
        parts.append("Known attributes: " + ", ".join(cats) + ".")
    if not description and not cats:
        parts.append("No descriptive attributes available.")
    return " ".join(parts)


def build_assertion_text(
    *,
    predicate: str,
    polarity: str,
    modality: str,
    evidence_quotes: list[str],
    source_stance: str | None = None,
    attributed_to: str | None = None,
) -> str:
    """Grounded evidence first; qualifiers for negation/modality/attribution."""
    parts: list[str] = []
    quotes = [q.strip() for q in evidence_quotes if q and q.strip()]
    if quotes:
        parts.append("Evidence: " + " ".join(quotes))
    else:
        parts.append("Evidence: (no grounded quote available).")
    quals = [f"predicate={predicate}", f"polarity={polarity}", f"modality={modality}"]
    if source_stance:
        quals.append(f"source_stance={source_stance}")
    if attributed_to:
        quals.append(f"attributed_to={attributed_to}")
    parts.append("Qualifiers: " + "; ".join(quals) + ".")
    return " ".join(parts)


def entity_unit(
    *,
    entity_type: str,
    entity_id: str,
    embedding_text: str,
    metadata: dict[str, Any],
) -> IndexUnit:
    meta = {
        **metadata,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "representation_version": REPRESENTATION_VERSION,
        "descriptive_richness": metadata.get("descriptive_richness", "unknown"),
    }
    return IndexUnit(
        unit_id=f"entity:{entity_type}:{entity_id}",
        collection=IndexCollection.ENTITIES,
        embedding_text=embedding_text,
        source_text_hash=source_text_hash(embedding_text),
        metadata=meta,
    )


def assertion_unit(
    *,
    assertion_uid: str,
    embedding_text: str,
    metadata: dict[str, Any],
) -> IndexUnit:
    meta = {
        **metadata,
        "assertion_uid": assertion_uid,
        "representation_version": REPRESENTATION_VERSION,
    }
    return IndexUnit(
        unit_id=f"assertion:{assertion_uid}",
        collection=IndexCollection.ASSERTIONS,
        embedding_text=embedding_text,
        source_text_hash=source_text_hash(embedding_text),
        metadata=meta,
    )


def parse_evidence_spans(evidence_spans_json: str | list | None) -> list[dict[str, Any]]:
    if evidence_spans_json is None:
        return []
    if isinstance(evidence_spans_json, list):
        return evidence_spans_json
    try:
        data = json.loads(evidence_spans_json)
    except (TypeError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def validate_span_against_document(
    *,
    document_text: str | None,
    span: dict[str, Any],
) -> dict[str, Any]:
    """Validate evidence-span offsets against document text when available."""
    quote = span.get("quote")
    start = span.get("start")
    end = span.get("end")
    report: dict[str, Any] = {
        "has_quote": bool(quote),
        "has_offsets": start is not None and end is not None,
        "offsets_match_quote": None,
        "quote_found_in_document": None,
    }
    if document_text is None:
        return report
    if quote:
        report["quote_found_in_document"] = quote in document_text
    if (
        isinstance(start, int)
        and isinstance(end, int)
        and 0 <= start <= end <= len(document_text)
        and quote
    ):
        report["offsets_match_quote"] = document_text[start:end] == quote
    elif isinstance(start, int) and isinstance(end, int):
        report["offsets_match_quote"] = False
    return report
