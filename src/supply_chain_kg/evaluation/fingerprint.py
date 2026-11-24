"""Deterministic full-content Neo4j graph fingerprints for safety checks.

The fingerprint covers all typed node identities and properties, relationship
types, typed endpoints, and relationship properties. Equivalent graphs yield
the same digest regardless of Neo4j record retrieval order.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Any

from neo4j import Session
from neo4j.time import Date as Neo4jDate
from neo4j.time import DateTime as Neo4jDateTime

from supply_chain_kg.config import Settings
from supply_chain_kg.database import neo4j_session


def _normalize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        if isinstance(value, float):
            return round(value, 12)
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Neo4jDate):
        return date(value.year, value.month, value.day).isoformat()
    if isinstance(value, Neo4jDateTime):
        return datetime(
            value.year,
            value.month,
            value.day,
            value.hour,
            value.minute,
            int(value.second),
            int((value.second % 1) * 1_000_000),
        ).isoformat()
    if isinstance(value, list):
        return [_normalize_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _normalize_value(value[k]) for k in sorted(value)}
    return str(value)


def _node_record(labels: list[str], props: dict[str, Any]) -> dict[str, Any]:
    return {
        "labels": sorted(labels),
        "properties": {
            str(k): _normalize_value(v)
            for k, v in sorted(props.items(), key=lambda item: str(item[0]))
        },
    }


def _rel_record(
    rel_type: str,
    start_labels: list[str],
    start_id: Any,
    end_labels: list[str],
    end_id: Any,
    props: dict[str, Any],
) -> dict[str, Any]:
    return {
        "type": rel_type,
        "start_labels": sorted(start_labels),
        "start_id": _normalize_value(start_id),
        "end_labels": sorted(end_labels),
        "end_id": _normalize_value(end_id),
        "properties": {
            str(k): _normalize_value(v)
            for k, v in sorted(props.items(), key=lambda item: str(item[0]))
        },
    }


def fingerprint_session(session: Session) -> dict[str, Any]:
    """Compute a deterministic full-content fingerprint from an open session."""
    nodes = []
    for record in session.run(
        """
        MATCH (n)
        RETURN labels(n) AS labels, properties(n) AS props
        """
    ):
        nodes.append(_node_record(list(record["labels"]), dict(record["props"])))
    nodes.sort(
        key=lambda n: (
            tuple(n["labels"]),
            json.dumps(n["properties"], sort_keys=True, default=str),
        )
    )

    relationships = []
    for record in session.run(
        """
        MATCH (a)-[r]->(b)
        RETURN type(r) AS type,
               labels(a) AS start_labels,
               a.id AS start_id,
               labels(b) AS end_labels,
               b.id AS end_id,
               properties(r) AS props
        """
    ):
        relationships.append(
            _rel_record(
                record["type"],
                list(record["start_labels"]),
                record["start_id"],
                list(record["end_labels"]),
                record["end_id"],
                dict(record["props"]),
            )
        )
    relationships.sort(
        key=lambda r: (
            r["type"],
            tuple(r["start_labels"]),
            str(r["start_id"]),
            tuple(r["end_labels"]),
            str(r["end_id"]),
            json.dumps(r["properties"], sort_keys=True, default=str),
        )
    )

    payload = {"nodes": nodes, "relationships": relationships}
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()
    return {
        "algorithm": "sha256-full-content-v1",
        "digest": digest,
        "node_count": len(nodes),
        "relationship_count": len(relationships),
        "payload": payload,
    }


def fingerprint_graph_full(settings: Settings) -> dict[str, Any]:
    """Read-only full-content fingerprint of the configured Neo4j database."""
    with neo4j_session(settings) as session:
        result = fingerprint_session(session)
    result["uri"] = settings.neo4j_uri
    result["database"] = settings.neo4j_database
    # Compact form for logs: omit huge payload by default callers can request
    return {
        "algorithm": result["algorithm"],
        "digest": result["digest"],
        "uri": result["uri"],
        "database": result["database"],
        "node_count": result["node_count"],
        "relationship_count": result["relationship_count"],
    }


def fingerprint_graph_full_with_payload(settings: Settings) -> dict[str, Any]:
    with neo4j_session(settings) as session:
        result = fingerprint_session(session)
    result["uri"] = settings.neo4j_uri
    result["database"] = settings.neo4j_database
    return result
