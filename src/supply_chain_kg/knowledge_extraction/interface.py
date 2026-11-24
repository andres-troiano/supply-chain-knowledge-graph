"""Common extractor interface and result types for M3.2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from supply_chain_kg.knowledge_extraction.grounding import GroundingResult
from supply_chain_kg.knowledge_extraction.models import Document
from supply_chain_kg.knowledge_extraction.raw_models import RawExtraction


ExtractionAvailability = Literal[
    "available",
    "empty_success",
    "operational_failure",
    "parse_failure",
    "partial",
]


@dataclass
class ExtractionResult:
    """Unified output of an ordinary knowledge extractor."""

    document_id: str
    extractor_id: str
    configuration_id: str
    availability: ExtractionAvailability
    raw: RawExtraction | None = None
    grounded: GroundingResult | None = None
    operational_error: str | None = None
    operational_error_code: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class KnowledgeExtractor(Protocol):
    """Ordinary extractors operate on ``Document`` only (no gold labels)."""

    extractor_id: str
    configuration_id: str

    def extract(self, document: Document) -> ExtractionResult:
        ...
