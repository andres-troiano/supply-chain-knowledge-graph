"""JSON-compatible serialization for retrieval results."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any


def to_jsonable(obj: Any) -> Any:
    """Recursively convert dataclasses/dicts/Neo4j values to JSON-safe types."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    # neo4j temporal / Date types often expose iso_format
    if hasattr(obj, "iso_format") and callable(obj.iso_format):
        try:
            return obj.iso_format()
        except Exception:  # noqa: BLE001
            pass
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, set):
        return [to_jsonable(v) for v in sorted(obj, key=lambda x: str(x))]
    # Fallback: string representation without claiming structure
    return str(obj)
