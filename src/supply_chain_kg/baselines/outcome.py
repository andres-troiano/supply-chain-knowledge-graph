"""Common outcome record for later five-system comparison."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from supply_chain_kg.baselines.config import OUTCOME_SCHEMA_VERSION
from supply_chain_kg.retrieval.serialize import to_jsonable


@dataclass
class SystemOutcome:
    schema_version: str = OUTCOME_SCHEMA_VERSION
    question_id: str = ""
    system_id: str = ""
    question_text: str = ""
    retrieval: dict[str, Any] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)
    raw_generation: dict[str, Any] = field(default_factory=dict)
    final_answer_text: str = ""
    final_status: str = ""
    references: list[str] = field(default_factory=list)
    qualifications: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    artifacts: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))
