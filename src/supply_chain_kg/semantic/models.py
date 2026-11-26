"""Typed models for M5.3 semantic retrieval (offline foundation)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


class IndexCollection(StrEnum):
    ENTITIES = "entities"
    ASSERTIONS = "assertions"


class StructuralOperation(StrEnum):
    """Bounded structural ops after semantic seed identification."""

    SEMANTIC_ENTITY_DISCOVERY = "semantic_entity_discovery"
    CLAIM_RETRIEVAL = "claim_retrieval"
    FACILITY_PRODUCTION = "facility_production"
    DIRECT_DEPENDENCIES = "direct_dependencies"
    TRANSITIVE_DEPENDENCIES = "transitive_dependencies"
    EXPOSED_ORDERS = "exposed_pending_orders"
    EXPOSED_CUSTOMERS = "exposed_customers"
    ALTERNATIVE_SOURCES = "alternative_sources"
    FACT_EVIDENCE = "fact_evidence"


class SeedType(StrEnum):
    SUPPLIER = "Supplier"
    FACILITY = "Facility"
    ITEM = "Item"
    INCIDENT = "Incident"
    ASSERTION = "Assertion"
    ANY = "any"


class SelectionMode(StrEnum):
    SIMILARITY_ONLY = "similarity_only"
    LLM_RELEVANCE = "llm_relevance"


class InterpretationMode(StrEnum):
    EXPLICIT = "explicit"
    SIMULATED_LLM = "simulated_llm"
    # Paid LLM reserved for M5.3b
    LLM = "llm"


@dataclass(frozen=True)
class IndexUnit:
    """One indexable retrieval unit with embedding text separated from metadata."""

    unit_id: str
    collection: IndexCollection
    embedding_text: str
    source_text_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SemanticInterpretation:
    """Structured interpretation of a natural-language question."""

    original_question: str
    semantic_subquery: str
    requested_seed_type: SeedType = SeedType.ANY
    structural_operation: StructuralOperation = StructuralOperation.CLAIM_RETRIEVAL
    filters: dict[str, Any] = field(default_factory=dict)
    constraints: list[str] = field(default_factory=list)
    unsupported_constraints: list[str] = field(default_factory=list)
    max_bom_depth: int | None = None
    top_k_entities: int | None = None
    top_k_assertions: int | None = None
    ambiguous: bool = False
    unresolved: bool = False
    unsupported: bool = False
    notes: list[str] = field(default_factory=list)
    source: InterpretationMode = InterpretationMode.EXPLICIT


@dataclass
class SemanticRetrievalRequest:
    """Explicit typed semantic retrieval request."""

    question: str
    interpretation: SemanticInterpretation | None = None
    interpretation_mode: InterpretationMode = InterpretationMode.EXPLICIT
    selection_mode: SelectionMode = SelectionMode.SIMILARITY_ONLY
    entity_filters: dict[str, Any] = field(default_factory=dict)
    assertion_filters: dict[str, Any] = field(default_factory=dict)
    # Controlled/offline: optional override query vectors per collection
    controlled_query_vectors: dict[str, list[float]] | None = None
    # Simulated LLM payloads (interpretation / relevance)
    simulated_interpretation: dict[str, Any] | None = None
    simulated_relevance: dict[str, Any] | None = None
    include_paths: bool = True
    include_provenance: bool = True
    include_non_accepted: bool = True
    max_explained_entities: int | None = 10
    max_paths_per_entity: int = 1


@dataclass
class ScoredCandidate:
    unit_id: str
    collection: IndexCollection
    score: float
    rank: int
    embedding_text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    selected: bool | None = None
    selection_reason: str | None = None


@dataclass
class CanonicalSeed:
    entity_type: str
    entity_id: str
    source: Literal["entity_hit", "assertion_mapping"]
    matched_unit_ids: list[str] = field(default_factory=list)
    matched_fact_ids: list[str] = field(default_factory=list)
    matched_predicates: list[str] = field(default_factory=list)
    matched_assertion_uids: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class ExcludedClaim:
    assertion_uid: str
    reason: str
    disposition: str | None = None
    support_role: str | None = None
    materialization_status: str | None = None
    fact_id: str | None = None
    subject_id: str | None = None
    object_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SeedMappingResult:
    seeds: list[CanonicalSeed] = field(default_factory=list)
    excluded_claims: list[ExcludedClaim] = field(default_factory=list)
    matched_assertions: list[dict[str, Any]] = field(default_factory=list)
    unsupported_cases: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
