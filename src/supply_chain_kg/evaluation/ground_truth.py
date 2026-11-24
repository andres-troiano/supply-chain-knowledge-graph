"""Evaluation-only ground truth artifacts.

These structures are intentionally isolated from matcher modules. Matching
methods must never import this module. Benchmark / metric code may load
mappings after resolution completes.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from supply_chain_kg.entity_resolution.models import EntityType, SourceSystem
from supply_chain_kg.models import Dataset


class IdentityMapping(BaseModel):
    source_system: SourceSystem
    source_record_id: str
    entity_type: EntityType
    canonical_id: str | None  # None => no valid counterpart (no-match)
    difficulty_labels: list[str] = Field(default_factory=list)


class RelationshipFact(BaseModel):
    """Typed relationship identity for graph reconstruction evaluation."""

    relationship_type: str
    start_label: str
    start_id: str
    end_label: str
    end_id: str
    properties: dict[str, str | int | float] = Field(default_factory=dict)
    source_origin: str  # erp | procurement | risk
    depends_on_er: bool = False


class EvaluationGroundTruth(BaseModel):
    """Complete evaluation artifacts for one partition / fixture."""

    partition: str
    identity_mappings: list[IdentityMapping]
    reference_dataset: Dataset
    in_scope_relationships: list[RelationshipFact]
    excluded_no_match_records: list[str] = Field(default_factory=list)
    notes: str = ""

    def mapping_lookup(self) -> dict[tuple[str, str, str], str | None]:
        return {
            (m.source_system.value, m.entity_type.value, m.source_record_id): m.canonical_id
            for m in self.identity_mappings
        }

    def resolvable_keys(self) -> set[tuple[str, str, str]]:
        return {
            (m.source_system.value, m.entity_type.value, m.source_record_id)
            for m in self.identity_mappings
            if m.canonical_id is not None
        }

    def oracle_supplier_predictions(self) -> dict[tuple[str, str], str]:
        out: dict[tuple[str, str], str] = {}
        for m in self.identity_mappings:
            if m.entity_type != EntityType.SUPPLIER or m.canonical_id is None:
                continue
            out[(m.source_system.value, m.source_record_id)] = m.canonical_id
        return out
