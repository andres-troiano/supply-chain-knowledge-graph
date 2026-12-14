"""Read-only extraction of the persisted provenance overlay."""

from __future__ import annotations

from typing import Any

from neo4j import Session, Transaction

from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.extract import (
    WRITE_TOKENS,
    extract_canonical_snapshot_tx,
)
from supply_chain_kg.ontology.export.snapshot import CanonicalSnapshot
from supply_chain_kg.ontology.provenance.snapshot import (
    IDENTITY_PROPERTY,
    LABEL_PROPERTIES,
    PROVENANCE_NODE_LABELS,
    PROVENANCE_REL_TYPES,
    ProvenanceNode,
    ProvenanceRelationship,
    ProvenanceSnapshot,
)

EXTRACTION_ASSUMPTIONS = (
    "Provenance extraction uses allowlisted MATCH queries.",
    "Accepted and provenance snapshots used together are extracted in one execute_read transaction.",
    "Neo4j default isolation is read-committed. A read transaction does not guarantee a repeatable snapshot under concurrent writes.",
    "Extraction assumes an identified, quiescent source graph. Concurrent mutation is outside the tested guarantee.",
    "No writes, APOC procedures, retrieval convenience APIs, or generated Cypher are used.",
    "World identity is supplied by the caller because Neo4j provenance nodes do not store world_id.",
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


def _require_read_query(query: str) -> None:
    upper = query.upper()
    for token in WRITE_TOKENS:
        if token in upper:
            raise ExportError(f"extraction query is not read-only: contains {token.strip()}")


def _overlay_label(labels: list[str]) -> str | None:
    matched = [label for label in labels if label in PROVENANCE_NODE_LABELS]
    if len(matched) == 1 and len(labels) == 1:
        return matched[0]
    if matched:
        return None
    return ""


def _extract_provenance_tx(
    tx: Transaction,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> ProvenanceSnapshot:
    issues: list[str] = []
    unsupported: list[dict[str, Any]] = []
    for query in (NODE_QUERY, REL_QUERY):
        _require_read_query(query)

    buckets: dict[str, list[ProvenanceNode]] = {label: [] for label in PROVENANCE_NODE_LABELS}
    seen: dict[str, set[str]] = {label: set() for label in PROVENANCE_NODE_LABELS}

    node_result = tx.run(NODE_QUERY, labels=list(PROVENANCE_NODE_LABELS))
    rows = list(node_result)
    summary = node_result.consume()
    if summary.query_type != "r":
        issues.append(f"provenance node query_type was {summary.query_type!r}, expected read")

    for row in rows:
        labels = list(row["labels"])
        label = _overlay_label(labels)
        if label is None:
            issues.append(f"provenance node has unexpected labels {labels}")
            continue
        if label == "":
            continue
        props = dict(row["props"])
        unexpected = set(props) - LABEL_PROPERTIES[label]
        if unexpected:
            unsupported.append(
                {
                    "kind": "unsupported_property",
                    "label": label,
                    "properties": sorted(unexpected),
                    "identity": props.get(IDENTITY_PROPERTY[label]),
                }
            )
        identity = props.get(IDENTITY_PROPERTY[label])
        if not isinstance(identity, str) or not identity:
            issues.append(f"{label} is missing a string identity")
            continue
        if identity in seen[label]:
            issues.append(f"duplicate {label} identity {identity}")
            continue
        seen[label].add(identity)
        supported = {key: props[key] for key in LABEL_PROPERTIES[label] if key in props}
        buckets[label].append(ProvenanceNode(label, identity, supported))

    relationships: list[ProvenanceRelationship] = []
    seen_rels: set[tuple[str, str, str, str, str]] = set()
    rel_result = tx.run(REL_QUERY, rel_types=list(PROVENANCE_REL_TYPES))
    rel_rows = list(rel_result)
    rel_summary = rel_result.consume()
    if rel_summary.query_type != "r":
        issues.append(
            f"provenance relationship query_type was {rel_summary.query_type!r}, expected read"
        )

    for row in rel_rows:
        rel_type = row["rel_type"]
        start_labels = [label for label in row["start_labels"] if label in PROVENANCE_NODE_LABELS]
        end_labels = [label for label in row["end_labels"] if label in PROVENANCE_NODE_LABELS]
        if len(start_labels) != 1 or len(end_labels) != 1:
            issues.append(f"{rel_type} has invalid provenance endpoint labels")
            continue
        start_label = start_labels[0]
        end_label = end_labels[0]
        start_id = row["start_props"].get(IDENTITY_PROPERTY[start_label])
        end_id = row["end_props"].get(IDENTITY_PROPERTY[end_label])
        if not isinstance(start_id, str) or not isinstance(end_id, str):
            issues.append(f"{rel_type} endpoint is missing a string identity")
            continue
        key = (rel_type, start_label, start_id, end_label, end_id)
        if key in seen_rels:
            issues.append(f"duplicate provenance relationship {key}")
            continue
        seen_rels.add(key)
        if start_id not in seen[start_label] or end_id not in seen[end_label]:
            issues.append(f"dangling provenance relationship {key}")
            continue
        relationships.append(
            ProvenanceRelationship(
                rel_type,
                start_label,
                start_id,
                end_label,
                end_id,
                dict(row["rel_props"]),
            )
        )

    if issues:
        raise ExportError(
            "provenance snapshot extraction failed with unresolved fidelity errors",
            issues=issues,
        )

    return ProvenanceSnapshot(
        world_id=world_id,
        snapshot_id=snapshot_id,
        source_description=source_description,
        documents=buckets["ProvDocument"],
        assertions=buckets["ProvAssertion"],
        decisions=buckets["ProvDecision"],
        facts=buckets["CanonicalFact"],
        attribute_facts=buckets["AttributeFact"],
        source_records=buckets["ProvSourceRecord"],
        relationships=relationships,
        extraction_assumptions=EXTRACTION_ASSUMPTIONS,
        unsupported=unsupported,
    )


def extract_provenance_snapshot(
    session: Session,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> ProvenanceSnapshot:
    return session.execute_read(
        _extract_provenance_tx, world_id, snapshot_id, source_description
    )


def extract_accepted_and_provenance(
    session: Session,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> tuple[CanonicalSnapshot, ProvenanceSnapshot]:
    """Extract accepted knowledge and the provenance overlay in one read."""

    def _tx(tx: Transaction) -> tuple[CanonicalSnapshot, ProvenanceSnapshot]:
        canonical = extract_canonical_snapshot_tx(
            tx,
            world_id=world_id,
            snapshot_id=snapshot_id,
            source_description=source_description,
        )
        overlay = _extract_provenance_tx(
            tx, world_id, snapshot_id, source_description
        )
        return canonical, overlay

    return session.execute_read(_tx)
