"""Read-only Neo4j extraction of an accepted canonical snapshot."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from neo4j import Session, Transaction

from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.snapshot import (
    ENTITY_LABELS,
    NODE_PROPERTIES,
    OPTIONAL_NODE_PROPERTIES,
    PROVENANCE_LABELS,
    RELATION_ENDPOINTS,
    RELATION_PROPERTIES,
    RELATION_TYPES,
    REQUIRED_NODE_PROPERTIES,
    CanonicalEntity,
    CanonicalRelationship,
    CanonicalSnapshot,
)

EXTRACTION_ASSUMPTIONS = (
    "Extraction uses allowlisted MATCH queries inside one execute_read transaction.",
    "Neo4j default isolation is read-committed. A read transaction does not guarantee a repeatable snapshot under concurrent writes.",
    "Extraction assumes an identified, quiescent source graph. Concurrent mutation is outside the tested guarantee.",
    "Provenance overlay nodes and PROV_* relationships are observed only as presence flags and are not exported.",
    "No retrieval APIs, APOC procedures, or generated Cypher are used.",
)

NODE_QUERY = """
MATCH (n)
WHERE any(label IN labels(n) WHERE label IN $labels)
RETURN labels(n) AS labels, properties(n) AS props
"""

REL_QUERY = """
MATCH (a)-[r]->(b)
WHERE type(r) IN $rel_types
RETURN labels(a) AS start_labels, properties(a) AS start_props,
       type(r) AS rel_type, properties(r) AS rel_props,
       labels(b) AS end_labels, properties(b) AS end_props
"""

PROVENANCE_PRESENCE_QUERY = """
MATCH (n)
WHERE any(label IN labels(n) WHERE label IN $prov_labels)
RETURN count(n) AS n
"""

WRITE_TOKENS = ("CREATE", "MERGE", "SET ", "DELETE", "REMOVE", "DROP", "LOAD CSV")


def _canonical_labels(labels: list[str]) -> list[str]:
    return [label for label in labels if label in ENTITY_LABELS]


def _as_python_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        raise ExportError("datetime values are not canonical calendar dates")
    if isinstance(value, date):
        return value
    if hasattr(value, "to_native"):
        native = value.to_native()
        if isinstance(native, datetime) or not isinstance(native, date):
            raise ExportError("Neo4j temporal value is not a calendar date")
        return native
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ExportError(f"unsupported date value type {type(value).__name__}")


def _require_read_query(query: str) -> None:
    upper = query.upper()
    for token in WRITE_TOKENS:
        if token in upper:
            raise ExportError(f"extraction query is not read-only: contains {token.strip()}")


def _extract_tx(tx: Transaction, world_id: str, snapshot_id: str, source_description: str) -> CanonicalSnapshot:
    issues: list[str] = []
    for query in (NODE_QUERY, REL_QUERY, PROVENANCE_PRESENCE_QUERY):
        _require_read_query(query)

    entities: list[CanonicalEntity] = []
    seen: dict[str, set[str]] = {label: set() for label in ENTITY_LABELS}

    node_result = tx.run(NODE_QUERY, labels=list(ENTITY_LABELS))
    rows = list(node_result)
    summary = node_result.consume()
    if summary.query_type != "r":
        issues.append(f"node extraction query_type was {summary.query_type!r}, expected read")

    for row in rows:
        labels = list(row["labels"])
        canonical = _canonical_labels(labels)
        extra = [label for label in labels if label not in ENTITY_LABELS]
        if extra:
            issues.append(f"canonical node has unexpected labels {labels}")
            continue
        if len(canonical) != 1:
            issues.append(f"canonical node must have exactly one domain label, got {labels}")
            continue
        label = canonical[0]
        props = dict(row["props"])
        unexpected = set(props) - NODE_PROPERTIES[label]
        if unexpected:
            issues.append(f"{label} has unexpected properties {sorted(unexpected)}")
            continue
        missing = [name for name in REQUIRED_NODE_PROPERTIES[label] if props.get(name) in {None, ""}]
        if missing:
            issues.append(f"{label} missing required properties {missing}")
            continue
        canonical_id = props["id"]
        if not isinstance(canonical_id, str):
            issues.append(f"{label} id is not a string")
            continue
        if canonical_id in seen[label]:
            issues.append(f"duplicate {label} id {canonical_id}")
            continue
        seen[label].add(canonical_id)
        attributes: dict[str, Any] = {"id": canonical_id}
        for name in NODE_PROPERTIES[label]:
            if name == "id":
                continue
            if name not in props or props[name] is None:
                if name in OPTIONAL_NODE_PROPERTIES[label]:
                    continue
                issues.append(f"{label} {canonical_id} missing required property {name}")
                continue
            value = props[name]
            if name in {"start_date", "due_date"}:
                try:
                    attributes[name] = _as_python_date(value)
                except ExportError as exc:
                    issues.extend(exc.issues)
                continue
            if isinstance(value, str) and value == "":
                if name in OPTIONAL_NODE_PROPERTIES[label]:
                    issues.append(
                        f"{label} {canonical_id} has empty string for optional {name}"
                    )
                    continue
            attributes[name] = value
        entities.append(CanonicalEntity(label, canonical_id, attributes))

    relationships: list[CanonicalRelationship] = []
    seen_rels: set[tuple[str, str, str]] = set()
    rel_result = tx.run(REL_QUERY, rel_types=list(RELATION_TYPES))
    rel_rows = list(rel_result)
    rel_summary = rel_result.consume()
    if rel_summary.query_type != "r":
        issues.append(
            f"relationship extraction query_type was {rel_summary.query_type!r}, expected read"
        )

    for row in rel_rows:
        pred = row["rel_type"]
        start_labels = _canonical_labels(list(row["start_labels"]))
        end_labels = _canonical_labels(list(row["end_labels"]))
        expected = RELATION_ENDPOINTS[pred]
        if len(start_labels) != 1 or len(end_labels) != 1:
            issues.append(f"{pred} has invalid endpoint labels")
            continue
        if (start_labels[0], end_labels[0]) != expected:
            issues.append(
                f"{pred} endpoints {start_labels[0]}->{end_labels[0]} "
                f"do not match {expected[0]}->{expected[1]}"
            )
            continue
        start_id = row["start_props"].get("id")
        end_id = row["end_props"].get("id")
        if not isinstance(start_id, str) or not isinstance(end_id, str):
            issues.append(f"{pred} endpoint is missing a string id")
            continue
        key = (pred, start_id, end_id)
        if key in seen_rels:
            issues.append(f"duplicate {pred} {start_id}->{end_id}")
            continue
        seen_rels.add(key)
        props = dict(row["rel_props"])
        unexpected = set(props) - RELATION_PROPERTIES[pred]
        if unexpected:
            issues.append(f"{pred} {start_id}->{end_id} unexpected properties {sorted(unexpected)}")
            continue
        attributes: dict[str, Any] = {}
        if pred == "PRODUCES" and props.get("lead_time_days") is not None:
            attributes["lead_time_days"] = props["lead_time_days"]
        if pred in {"USED_IN", "REQUIRED_BY"}:
            if props.get("quantity") is None:
                issues.append(f"{pred} {start_id}->{end_id} missing quantity")
                continue
            attributes["quantity"] = props["quantity"]
        fact_id = props.get("fact_id")
        if fact_id is not None and not isinstance(fact_id, str):
            issues.append(f"{pred} {start_id}->{end_id} fact_id is not a string")
            continue
        relationships.append(
            CanonicalRelationship(
                pred,
                start_labels[0],
                start_id,
                end_labels[0],
                end_id,
                attributes,
                fact_id,
            )
        )

    prov = tx.run(PROVENANCE_PRESENCE_QUERY, prov_labels=list(PROVENANCE_LABELS)).single()
    provenance_present = bool(prov and prov["n"])

    if issues:
        raise ExportError(
            "canonical snapshot extraction failed with unresolved fidelity errors",
            issues=issues,
        )

    return CanonicalSnapshot(
        world_id=world_id,
        snapshot_id=snapshot_id,
        source_description=source_description,
        entities=entities,
        relationships=relationships,
        provenance_present=provenance_present,
        extraction_assumptions=EXTRACTION_ASSUMPTIONS,
    )


def extract_canonical_snapshot_tx(
    tx: Transaction,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> CanonicalSnapshot:
    """Extract accepted canonical knowledge from an existing read transaction."""
    return _extract_tx(tx, world_id, snapshot_id, source_description)


def extract_canonical_snapshot(
    session: Session,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> CanonicalSnapshot:
    """Extract accepted canonical knowledge through a read-only transaction."""
    return session.execute_read(
        _extract_tx, world_id, snapshot_id, source_description
    )
