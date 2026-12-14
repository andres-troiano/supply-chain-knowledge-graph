"""Snapshot manifest generation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from rdflib import Graph
from rdflib.namespace import RDF

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.mapping import PREDICATE_TO_RELATION_CLASS
from supply_chain_kg.ontology.export.snapshot import (
    ENTITY_LABELS,
    OPTIONAL_NODE_PROPERTIES,
    RELATION_TYPES,
    CanonicalSnapshot,
)
from supply_chain_kg.ontology.namespaces import (
    EXPORT_MAPPING_VERSION,
    ONTOLOGY_IRI,
    ONTOLOGY_VERSION,
    ONTOLOGY_VERSION_IRI,
    SC,
)


def _missing_optional_counts(snapshot: CanonicalSnapshot) -> dict[str, int]:
    counts = {
        "incident_type": 0,
        "incident_status": 0,
        "incident_start_date": 0,
        "incident_description": 0,
        "produces_lead_time_days": 0,
    }
    for entity in snapshot.entities:
        if entity.label != "Incident":
            continue
        for name, key in (
            ("type", "incident_type"),
            ("status", "incident_status"),
            ("start_date", "incident_start_date"),
            ("description", "incident_description"),
        ):
            if name not in entity.attributes:
                counts[key] += 1
    for rel in snapshot.relationships:
        if rel.predicate == "PRODUCES" and "lead_time_days" not in rel.attributes:
            counts["produces_lead_time_days"] += 1
    return counts


def _attribute_counts(snapshot: CanonicalSnapshot) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entity in snapshot.entities:
        for name in entity.attributes:
            if name == "id":
                continue
            key = f"{entity.label}.{name}"
            counts[key] = counts.get(key, 0) + 1
    for rel in snapshot.relationships:
        for name in rel.attributes:
            key = f"{rel.predicate}.{name}"
            counts[key] = counts.get(key, 0) + 1
        if rel.fact_id:
            counts["relationship.fact_id"] = counts.get("relationship.fact_id", 0) + 1
    return counts


def build_manifest(
    snapshot: CanonicalSnapshot,
    graph: Graph,
    *,
    extraction_timestamp: str | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    entity_counts = {label: 0 for label in ENTITY_LABELS}
    for entity in snapshot.entities:
        entity_counts[entity.label] += 1
    relationship_counts = {pred: 0 for pred in RELATION_TYPES}
    qualified_counts = {pred: 0 for pred in RELATION_TYPES}
    for rel in snapshot.relationships:
        relationship_counts[rel.predicate] += 1
        qualified_counts[rel.predicate] += 1

    observed_qualified = {
        pred: len(list(graph.subjects(RDF.type, PREDICATE_TO_RELATION_CLASS[pred])))
        for pred in RELATION_TYPES
    }
    limitations = [
        "Accepted RDF is not a lossless representation of the entire Neo4j database.",
        "Documentary assertions, decisions, and evidence are deferred.",
        "Inferred ontology consequences are not part of the accepted export.",
        "Named extraction uses a read transaction, not a stronger snapshot store.",
        "xsd:date is preserved and is outside the OWL 2 RL datatype list.",
    ]
    return {
        "world_id": snapshot.world_id,
        "snapshot_id": snapshot.snapshot_id,
        "source_description": snapshot.source_description,
        "extraction_timestamp": extraction_timestamp
        or datetime.now(timezone.utc).isoformat(),
        "ontology_iri": str(ONTOLOGY_IRI),
        "ontology_version": ONTOLOGY_VERSION,
        "ontology_version_iri": str(ONTOLOGY_VERSION_IRI),
        "export_mapping_version": EXPORT_MAPPING_VERSION,
        "construction_policy_version": snapshot.construction_policy_version,
        "source_provenance_present": snapshot.provenance_present,
        "entity_counts": entity_counts,
        "direct_relationship_counts": relationship_counts,
        "qualified_relationship_counts": observed_qualified,
        "attribute_counts": _attribute_counts(snapshot),
        "missing_optional_attribute_counts": _missing_optional_counts(snapshot),
        "accepted_triple_count": len(graph),
        "content_digest": content_digest(graph),
        "warnings": list(warnings or snapshot.warnings),
        "limitations": limitations,
        "extraction_assumptions": list(snapshot.extraction_assumptions),
        "stable_semantic_fields": [
            "world_id",
            "snapshot_id",
            "ontology_iri",
            "ontology_version",
            "export_mapping_version",
            "entity_counts",
            "direct_relationship_counts",
            "qualified_relationship_counts",
            "attribute_counts",
            "missing_optional_attribute_counts",
            "accepted_triple_count",
            "content_digest",
        ],
        "volatile_fields": ["extraction_timestamp"],
        "optional_node_properties": {
            label: sorted(OPTIONAL_NODE_PROPERTIES[label]) for label in ENTITY_LABELS
        },
        "domain_classes_exported": [
            str(SC.Supplier),
            str(SC.Facility),
            str(SC.Item),
            str(SC.Customer),
            str(SC.Order),
            str(SC.Incident),
        ],
    }
