"""M5.4 question-answering contracts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Literal

from supply_chain_kg.qa.config import (
    ANSWER_GENERATION_PROMPT_VERSION,
    CONTEXT_ASSEMBLY_POLICY_VERSION,
    REFERENCE_SCHEMA_VERSION,
)
from supply_chain_kg.retrieval.models import RetrievalResult
from supply_chain_kg.retrieval.serialize import to_jsonable


class QAStrategy(StrEnum):
    STRUCTURED = "structured"
    TEXT_TO_CYPHER = "text_to_cypher"
    SEMANTIC_GRAPHRAG = "semantic_graphrag"


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    ANSWERED_WITH_QUALIFICATIONS = "answered_with_qualifications"
    EMPTY_RESULT = "empty_result"
    ABSTAINED_AMBIGUOUS = "abstained_ambiguous"
    ABSTAINED_UNRESOLVED = "abstained_unresolved"
    ABSTAINED_UNSUPPORTED = "abstained_unsupported"
    ABSTAINED_INSUFFICIENT_CONTEXT = "abstained_insufficient_context"
    RETRIEVAL_FAILED = "retrieval_failed"
    GENERATION_INVALID = "generation_invalid"
    BUDGET_LIMITED = "budget_limited"


class SelectionStatus(StrEnum):
    OPERATION_SELECTED = "operation_selected"
    AMBIGUOUS_ENTITY = "ambiguous_entity"
    UNRESOLVED_ENTITY = "unresolved_entity"
    UNSUPPORTED = "unsupported"
    UNSUPPORTED_COMPOSITION = "unsupported_composition"
    UNSUPPORTED_CONSTRAINT = "unsupported_constraint"
    INVALID_OPERATION = "invalid_operation"
    VALIDATION_REJECTED = "validation_rejected"


class ReferenceKind(StrEnum):
    COMPUTED_RESULT = "computed_result"
    ENTITY = "entity"
    FACT = "fact"
    PATH = "path"
    EVIDENCE = "evidence"
    ALTERNATE_CLAIM = "alternate_claim"
    NON_ACCEPTED_CLAIM = "non_accepted_claim"
    QUALIFICATION = "qualification"


class ReferenceRole(StrEnum):
    CANONICAL_SUPPORT = "canonical_support"
    ATTRIBUTE_VALUE_SUPPORT = "attribute_value_support"
    RELATED_CONTEXT = "related_context"
    ALTERNATIVE_CLAIM = "alternative_claim"
    NON_ACCEPTED_CLAIM = "non_accepted_claim"
    COMPUTATIONAL_TRACE = "computational_trace"


@dataclass
class ReferenceEntry:
    ref_id: str
    kind: ReferenceKind
    role: ReferenceRole
    original_identity: str | None = None
    summary: str = ""
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReferenceRegistry:
    schema_version: str = REFERENCE_SCHEMA_VERSION
    entries: dict[str, ReferenceEntry] = field(default_factory=dict)

    def get(self, ref_id: str) -> ReferenceEntry | None:
        return self.entries.get(ref_id)

    def all_ids(self) -> list[str]:
        return sorted(self.entries.keys())

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(
            {
                "schema_version": self.schema_version,
                "entries": {k: asdict(v) for k, v in self.entries.items()},
            }
        )


@dataclass
class AssembledContext:
    """Compact projection of RetrievalResult for grounded generation."""

    policy_version: str = CONTEXT_ASSEMBLY_POLICY_VERSION
    strategy: str | None = None
    question: str | None = None
    computed_results: dict[str, Any] = field(default_factory=dict)
    supporting_facts: list[dict[str, Any]] = field(default_factory=list)
    supporting_paths: list[dict[str, Any]] = field(default_factory=list)
    supporting_evidence: list[dict[str, Any]] = field(default_factory=list)
    alternate_claims: list[dict[str, Any]] = field(default_factory=list)
    non_accepted_claims: list[dict[str, Any]] = field(default_factory=list)
    qualifications: list[str] = field(default_factory=list)
    mandatory_qualifications: list[str] = field(default_factory=list)
    truncation: dict[str, Any] = field(default_factory=dict)
    included_result_ids: list[str] = field(default_factory=list)
    omitted_result_ids: list[str] = field(default_factory=list)
    omitted_units: dict[str, int] = field(default_factory=dict)
    budget: dict[str, Any] = field(default_factory=dict)
    answerability: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))


@dataclass
class GeneratedAnswer:
    status: AnswerStatus | str
    answer: str = ""
    references: list[str] = field(default_factory=list)
    explanation: str = ""
    explanation_references: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    computed_field_echo: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)
    source: Literal["simulated", "llm", "deterministic"] = "simulated"
    prompt_version: str = ANSWER_GENERATION_PROMPT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))


@dataclass
class ValidationOutcome:
    schema_valid: bool = True
    references_valid: bool = True
    computed_fields_consistent: bool = True
    mandatory_qualifications_preserved: bool = True
    status_consistent_with_retrieval: bool = True
    truncation_disclosed: bool = True
    used_generated_answer: bool = True
    used_deterministic_fallback: bool = False
    semantic_entailment: Literal["not_assessed"] = "not_assessed"
    issues: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))


@dataclass
class RenderedAnswer:
    text: str
    status: AnswerStatus | str
    references_cited: list[str] = field(default_factory=list)
    mandatory_qualifications: list[str] = field(default_factory=list)
    computed_values_injected: dict[str, Any] = field(default_factory=dict)
    presentation: Literal["generated", "deterministic_fallback", "deterministic_non_answer"] = (
        "generated"
    )

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))


@dataclass
class StructuredSelectionTrace:
    question: str
    status: SelectionStatus | str
    operation: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    selected_entity_ids: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    entity_candidates: list[dict[str, Any]] = field(default_factory=list)
    known_entities: list[dict[str, Any]] = field(default_factory=list)
    model_output: dict[str, Any] | None = None
    validation_errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    source: Literal["simulated", "llm", "explicit"] = "simulated"

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(asdict(self))


@dataclass
class QuestionAnsweringResult:
    question: str
    strategy: QAStrategy | str
    retrieval_trace: dict[str, Any] = field(default_factory=dict)
    retrieval_result: RetrievalResult | None = None
    assembled_context: AssembledContext | None = None
    reference_registry: ReferenceRegistry | None = None
    generation: GeneratedAnswer | None = None
    validation: ValidationOutcome | None = None
    rendered: RenderedAnswer | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(
            {
                "question": self.question,
                "strategy": self.strategy.value
                if isinstance(self.strategy, QAStrategy)
                else self.strategy,
                "retrieval_trace": self.retrieval_trace,
                "retrieval_result": self.retrieval_result.to_dict()
                if self.retrieval_result is not None
                else None,
                "assembled_context": self.assembled_context.to_dict()
                if self.assembled_context is not None
                else None,
                "reference_registry": self.reference_registry.to_dict()
                if self.reference_registry is not None
                else None,
                "generation": self.generation.to_dict() if self.generation else None,
                "validation": self.validation.to_dict() if self.validation else None,
                "rendered": self.rendered.to_dict() if self.rendered else None,
                "diagnostics": self.diagnostics,
                "usage": self.usage,
            }
        )
