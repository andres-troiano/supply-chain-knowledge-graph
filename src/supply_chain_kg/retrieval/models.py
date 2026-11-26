"""Typed retrieval contract for M5.1 Graph Retrieval Foundation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Literal


ENTITY_LABELS = frozenset({"Supplier", "Facility", "Item", "Customer", "Order", "Incident"})


class RetrievalOperation(StrEnum):
    ENTITY = "entity"
    FACILITY_PRODUCTION = "facility_production"  # Q1
    DIRECT_DEPENDENCIES = "direct_dependencies"  # Q2
    TRANSITIVE_DEPENDENCIES = "transitive_dependencies"  # Q3
    EXPOSED_ORDERS = "exposed_pending_orders"  # Q4
    EXPOSED_CUSTOMERS = "exposed_customers"  # Q5
    ALTERNATIVE_SOURCES = "alternative_sources"  # Q6
    SINGLE_SOURCED_ITEMS = "single_sourced_items"  # Q7
    FACT_EVIDENCE = "fact_evidence"
    TEXT_TO_CYPHER = "text_to_cypher"
    SEMANTIC_GRAPHRAG = "semantic_graphrag"


@dataclass(frozen=True)
class ContextLimits:
    """Bounds on explanatory context — never on answer computation."""

    include_paths: bool = True
    include_provenance: bool = True
    include_non_accepted: bool = False
    max_explained_entities: int | None = 10
    max_paths_per_entity: int = 1


@dataclass
class RetrievalRequest:
    operation: RetrievalOperation
    entity_id: str | None = None
    entity_type: str | None = None
    facility_id: str | None = None
    item_id: str | None = None
    incident_id: str | None = None
    fact_id: str | None = None
    predicate: str | None = None
    subject_id: str | None = None
    object_id: str | None = None
    max_bom_depth: int | None = None
    attribute_name: str | None = None
    context: ContextLimits = field(default_factory=ContextLimits)
    # Effective parameters recorded after validation
    effective_max_bom_depth: int | None = None
    # M5.2 Text-to-Cypher (optional; unused by structured Q1–Q7 callers)
    strategy: str | None = None
    question: str | None = None
    cypher: str | None = None
    parameters: dict[str, Any] | None = None
    generation_status: str | None = None
    generation_trace: dict[str, Any] | None = None


@dataclass
class RetrievedEntity:
    entity_id: str
    entity_type: str
    attributes: dict[str, Any] = field(default_factory=dict)
    unknown_attributes: list[str] = field(default_factory=list)
    found: bool = True


@dataclass
class PathHop:
    """One directed traversal step along a selected path."""

    from_id: str
    from_type: str
    to_id: str
    to_type: str
    relationship_type: str
    traversal_direction: Literal["forward", "reverse"] = "forward"
    relationship_attributes: dict[str, Any] = field(default_factory=dict)
    fact_id: str | None = None
    edge_exists: bool = True


@dataclass
class RetrievedPath:
    path_id: str
    node_ids: list[str]
    node_types: list[str]
    hops: list[PathHop]
    path_length: int  # number of relationships
    bom_hops: int | None = None
    explained_entity_id: str | None = None
    start_facility_id: str | None = None
    start_produced_item_id: str | None = None


@dataclass
class CanonicalFactRef:
    fact_id: str
    predicate: str
    subject_id: str
    object_id: str
    relationship_exists: bool = True
    canonical_fact_node_exists: bool = False
    relationship_attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class EvidenceRecord:
    evidence_id: str  # stable dedup key
    kind: Literal["structured_source", "documentary_assertion", "attribute_support", "non_accepted_claim"]
    fact_id: str | None = None
    attribute_name: str | None = None
    supports_canonical_attribute: bool | None = None
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievedContext:
    entities: dict[str, RetrievedEntity] = field(default_factory=dict)
    facts: dict[str, CanonicalFactRef] = field(default_factory=dict)
    paths: list[RetrievedPath] = field(default_factory=list)
    evidence: dict[str, EvidenceRecord] = field(default_factory=dict)
    alternate_claims: list[EvidenceRecord] = field(default_factory=list)
    non_accepted_claims: list[EvidenceRecord] = field(default_factory=list)
    explained_entity_ids: list[str] = field(default_factory=list)


@dataclass
class RetrievalCoverage:
    answer_complete_within_scope: bool | None = None
    answer_entities_total: int | None = None
    answer_entities_with_paths: int | None = None
    supporting_paths_returned: int = 0
    supporting_paths_exhaustive: bool | None = None  # False when bounded; None if not assessed
    path_selection_policy: str | None = None
    max_bom_depth: int | None = None
    reachability_beyond_bound_assessed: bool = False
    provenance_requested: bool = False
    provenance_availability: Literal["full", "partial", "none", "not_requested", "not_applicable"] = (
        "not_requested"
    )
    context_truncated: bool = False
    structural_exposure_only: bool | None = None
    knowledge_scope_qualification: str | None = None
    notes: list[str] = field(default_factory=list)
    # M5.2 dynamic-query coverage (defaults preserve M5.1 semantics)
    execution_complete: bool | None = None
    result_truncated: bool = False
    semantic_correctness: Literal["not_assessed", "verified_correct", "verified_incorrect"] = (
        "not_assessed"
    )
    supporting_fact_coverage: Literal[
        "not_established", "partial", "full", "not_applicable"
    ] = "not_applicable"
    validation_outcome: str | None = None
    execution_outcome: str | None = None
    # M5.3 semantic GraphRAG coverage (defaults preserve M5.1/M5.2 semantics)
    vector_search_mode: str | None = None  # e.g. exact_cosine
    semantic_relevance: Literal[
        "not_assessed", "similarity_only", "selector_selected", "ambiguous", "none"
    ] = "not_assessed"
    semantic_seed_recall: Literal["unknown", "not_applicable"] = "not_applicable"
    structural_complete_for_selected_seeds: bool | None = None
    global_semantic_completeness: Literal["not_established", "not_applicable"] = (
        "not_applicable"
    )


@dataclass
class OperationAnswer:
    """Operation-specific computed answer; independent of context limits."""

    operation: RetrievalOperation
    found: bool = True
    payload: dict[str, Any] = field(default_factory=dict)
    qualifications: list[str] = field(default_factory=list)


@dataclass
class RetrievalResult:
    query: RetrievalRequest
    answer: OperationAnswer
    context: RetrievedContext = field(default_factory=RetrievedContext)
    coverage: RetrievalCoverage = field(default_factory=RetrievalCoverage)

    def to_dict(self) -> dict[str, Any]:
        from supply_chain_kg.retrieval.serialize import to_jsonable

        return to_jsonable(asdict(self))
