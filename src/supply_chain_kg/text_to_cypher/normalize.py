"""Normalize Neo4j values to JSON-compatible retrieval answers (M5.2)."""

from __future__ import annotations

import json
from typing import Any

from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.text_to_cypher.models import ExecutionLimits


def _truncate_value(value: Any, limits: ExecutionLimits) -> tuple[Any, bool]:
    truncated = False
    if isinstance(value, list):
        if len(value) > limits.max_collection_items_per_cell:
            value = value[: limits.max_collection_items_per_cell]
            truncated = True
        out = []
        for item in value:
            item2, t2 = _truncate_value(item, limits)
            truncated = truncated or t2
            out.append(item2)
        return out, truncated
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            v2, t2 = _truncate_value(v, limits)
            truncated = truncated or t2
            out[str(k)] = v2
        return out, truncated
    return value, False


def normalize_record(record: dict[str, Any], limits: ExecutionLimits) -> tuple[dict[str, Any], bool]:
    """Drop Neo4j element ids; JSON-normalize; bound nested collections."""
    out: dict[str, Any] = {}
    truncated = False
    for key, value in record.items():
        # neo4j Node/Relationship objects
        if hasattr(value, "id") and hasattr(value, "labels") and hasattr(value, "items"):
            # Node
            props = dict(value.items())
            props.pop("id", None)
            # Prefer canonical id property if present on node
            node_id = None
            try:
                node_id = value.get("id")
            except Exception:  # noqa: BLE001
                node_id = props.get("id")
            labels = list(value.labels) if getattr(value, "labels", None) else []
            out[key] = {
                "entity_type": labels[0] if labels else None,
                "entity_id": node_id,
                "attributes": {k: to_jsonable(v) for k, v in props.items() if k != "id"},
                "_neo4j_element_id_omitted": True,
            }
            continue
        if hasattr(value, "type") and hasattr(value, "start_node") and hasattr(value, "items"):
            props = dict(value.items())
            fact_id = props.get("fact_id")
            out[key] = {
                "relationship_type": value.type,
                "fact_id": fact_id,
                "attributes": {k: to_jsonable(v) for k, v in props.items() if k != "fact_id"},
                "_neo4j_element_id_omitted": True,
            }
            continue
        if hasattr(value, "nodes") and hasattr(value, "relationships"):
            # Path
            nodes = []
            for n in value.nodes:
                nid = n.get("id") if hasattr(n, "get") else None
                labels = list(n.labels) if getattr(n, "labels", None) else []
                nodes.append({"entity_id": nid, "entity_type": labels[0] if labels else None})
            rels = []
            for r in value.relationships:
                props = dict(r.items()) if hasattr(r, "items") else {}
                rels.append(
                    {
                        "relationship_type": r.type,
                        "fact_id": props.get("fact_id"),
                    }
                )
            out[key] = {"nodes": nodes, "relationships": rels, "length": len(rels)}
            continue
        jv = to_jsonable(value)
        jv2, t2 = _truncate_value(jv, limits)
        truncated = truncated or t2
        out[key] = jv2
    return out, truncated


def serialized_size(rows: list[dict[str, Any]]) -> int:
    return len(json.dumps(rows, default=str).encode("utf-8"))
