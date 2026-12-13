"""Retrieval units for conventional RAG corpora."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class RagUnit:
    unit_id: str
    system_id: str
    unit_type: str
    embedding_text: str
    source_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_text_hash(self) -> str:
        return hashlib.sha256(self.embedding_text.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source_text_hash"] = self.source_text_hash
        return payload


def format_fields(fields: dict[str, Any]) -> str:
    lines = []
    for key in sorted(fields):
        val = fields[key]
        if val is None:
            shown = "unknown"
        else:
            shown = str(val)
        lines.append(f"  {key}: {shown}")
    return "\n".join(lines)
