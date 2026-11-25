"""Typed models for Text-to-Cypher generation and execution (M5.2)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class GenerationStatus(StrEnum):
    QUERY_GENERATED = "query_generated"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED_ENTITY = "unresolved_entity"
    UNSUPPORTED = "unsupported"


class ExpectedResultType(StrEnum):
    RECORDS = "records"
    SCALAR = "scalar"
    AGGREGATION = "aggregation"
    PATHS = "paths"
    EMPTY = "empty"


class ValidationOutcome(StrEnum):
    ACCEPTED = "accepted"
    REJECTED_POLICY = "rejected_policy"
    REJECTED_SCHEMA = "rejected_schema"
    REJECTED_SYNTAX = "rejected_syntax"
    REJECTED_PARAMETERS = "rejected_parameters"
    REJECTED_RESOURCE = "rejected_resource"
    REJECTED_EXPLAIN = "rejected_explain"
    REJECTED_NOT_READONLY = "rejected_not_readonly"


class ExecutionOutcome(StrEnum):
    SUCCESS = "success"
    EMPTY = "empty"
    TIMEOUT = "timeout"
    TRUNCATED = "truncated"
    FAILED = "failed"
    NOT_EXECUTED = "not_executed"


@dataclass(frozen=True)
class KnownEntity:
    entity_type: str
    entity_id: str
    name: str | None = None
    role: str | None = None  # e.g. "incident", "facility"


@dataclass
class EntityCandidate:
    entity_id: str
    entity_type: str
    canonical_name: str | None = None
    description: str | None = None
    matched_surface: str | None = None
    match_method: str = "unknown"
    match_score: float | None = None  # not a calibrated probability


@dataclass(frozen=True)
class ExecutionLimits:
    max_query_chars: int = 4000
    max_parameter_bytes: int = 16_384
    max_variable_length_depth: int = 17
    planning_timeout_ms: int = 5_000
    execution_timeout_ms: int = 15_000
    max_returned_rows: int = 500
    max_serialized_result_bytes: int = 512_000
    max_collection_items_per_cell: int = 200
    require_explain_readonly: bool = True
    require_driver_read_access: bool = True
    # Gate for live generated queries until owner reviews DB read-only safeguards
    allow_live_generated_execution: bool = False


class ProviderParam(BaseModel):
    """OpenAI-strict substitute for free-form parameter maps."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value_type: Literal["string", "int", "float", "bool", "null"]
    string_value: str | None = None
    int_value: int | None = None
    float_value: float | None = None
    bool_value: bool | None = None


class ProviderCypherGeneration(BaseModel):
    """OpenAI structured-output schema for Cypher generation (strict-compatible)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["query_generated", "ambiguous", "unresolved_entity", "unsupported"]
    cypher: str | None = None
    parameters: list[ProviderParam]
    expected_result_type: Literal["records", "scalar", "aggregation", "paths", "empty"]
    selected_entity_ids: list[str]
    assumptions: list[str]
    abstention_reason: str | None = None
    unresolved_mentions: list[str]
    notes: list[str]

    def parameters_dict(self) -> dict[str, str | int | float | bool | None]:
        out: dict[str, str | int | float | bool | None] = {}
        for p in self.parameters:
            if p.value_type == "string":
                out[p.name] = p.string_value
            elif p.value_type == "int":
                out[p.name] = p.int_value
            elif p.value_type == "float":
                out[p.name] = p.float_value
            elif p.value_type == "bool":
                out[p.name] = p.bool_value
            else:
                out[p.name] = None
        return out


@dataclass
class GenerationAttempt:
    attempt_index: int
    status: str
    cypher: str | None
    parameters: dict[str, Any]
    expected_result_type: str | None = None
    selected_entity_ids: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    abstention_reason: str | None = None
    unresolved_mentions: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    cache_status: str | None = None
    repair_of_attempt: int | None = None
    error: str | None = None


@dataclass
class ValidationReport:
    outcome: ValidationOutcome
    reasons: list[str] = field(default_factory=list)
    labels_found: list[str] = field(default_factory=list)
    relationship_types_found: list[str] = field(default_factory=list)
    properties_found: list[str] = field(default_factory=list)
    max_variable_length_observed: int | None = None
    explain_query_type: str | None = None
    explain_ms: float | None = None


@dataclass
class ExecutionReport:
    outcome: ExecutionOutcome
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    truncation_reason: str | None = None
    execution_ms: float | None = None
    serialized_bytes: int | None = None
    error: str | None = None
    generated_limit_present: bool = False
    external_row_cap_applied: bool = False


@dataclass
class TextToCypherTrace:
    question: str
    mode: Literal["known_entities", "natural_language"]
    known_entities: list[KnownEntity] = field(default_factory=list)
    candidates: list[EntityCandidate] = field(default_factory=list)
    generation_attempts: list[GenerationAttempt] = field(default_factory=list)
    validation: ValidationReport | None = None
    execution: ExecutionReport | None = None
    prompt_configuration_id: str | None = None
    schema_version: str | None = None
    model: str | None = None
    configuration_id: str | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from supply_chain_kg.retrieval.serialize import to_jsonable

        return to_jsonable(asdict(self))
