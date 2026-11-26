"""Semantic query interpretation (explicit + simulated structured LLM)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SeedType,
    SemanticInterpretation,
    StructuralOperation,
)

IMPLEMENTED_OPERATIONS = frozenset(op.value for op in StructuralOperation)


class ProviderFilter(BaseModel):
    """Strict filter entry (OpenAI structured outputs disallow free-form maps)."""

    key: str
    value: str


class ProviderSemanticInterpretation(BaseModel):
    """Structured output schema for NL interpretation (simulated in M5.3a / paid in M5.3b)."""

    semantic_subquery: str
    requested_seed_type: str = "any"
    structural_operation: str = "claim_retrieval"
    filters: list[ProviderFilter] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    unsupported_constraints: list[str] = Field(default_factory=list)
    max_bom_depth: int | None = None
    ambiguous: bool = False
    unresolved: bool = False
    unsupported: bool = False
    notes: list[str] = Field(default_factory=list)


def _parse_seed_type(raw: str | SeedType | None) -> SeedType:
    if raw is None:
        return SeedType.ANY
    if isinstance(raw, SeedType):
        return raw
    try:
        return SeedType(raw)
    except ValueError:
        # Accept lowercase entity labels
        mapping = {s.value.lower(): s for s in SeedType}
        return mapping.get(str(raw).lower(), SeedType.ANY)


def _parse_operation(raw: str | StructuralOperation | None) -> tuple[StructuralOperation, list[str]]:
    unsupported: list[str] = []
    if raw is None:
        return StructuralOperation.CLAIM_RETRIEVAL, unsupported
    if isinstance(raw, StructuralOperation):
        return raw, unsupported
    try:
        return StructuralOperation(raw), unsupported
    except ValueError:
        unsupported.append(f"unsupported_structural_operation:{raw}")
        return StructuralOperation.CLAIM_RETRIEVAL, unsupported


def interpret_explicit(
    question: str,
    *,
    semantic_subquery: str | None = None,
    requested_seed_type: SeedType | str = SeedType.ANY,
    structural_operation: StructuralOperation | str = StructuralOperation.CLAIM_RETRIEVAL,
    filters: dict[str, Any] | None = None,
    constraints: list[str] | None = None,
    unsupported_constraints: list[str] | None = None,
    max_bom_depth: int | None = None,
    top_k_entities: int | None = None,
    top_k_assertions: int | None = None,
    ambiguous: bool = False,
    unresolved: bool = False,
    unsupported: bool = False,
    notes: list[str] | None = None,
) -> SemanticInterpretation:
    op, op_unsup = _parse_operation(structural_operation)
    unsup = list(unsupported_constraints or []) + op_unsup
    return SemanticInterpretation(
        original_question=question,
        semantic_subquery=semantic_subquery or question,
        requested_seed_type=_parse_seed_type(requested_seed_type),
        structural_operation=op,
        filters=dict(filters or {}),
        constraints=list(constraints or []),
        unsupported_constraints=unsup,
        max_bom_depth=max_bom_depth,
        top_k_entities=top_k_entities,
        top_k_assertions=top_k_assertions,
        ambiguous=ambiguous,
        unresolved=unresolved,
        unsupported=unsupported or bool(unsup and op == StructuralOperation.CLAIM_RETRIEVAL and "unsupported_structural_operation" in (unsup[0] if unsup else "")),
        notes=list(notes or []),
        source=InterpretationMode.EXPLICIT,
    )


def interpret_from_provider_payload(
    question: str,
    payload: dict[str, Any] | ProviderSemanticInterpretation,
    *,
    source: InterpretationMode = InterpretationMode.SIMULATED_LLM,
) -> SemanticInterpretation:
    if isinstance(payload, ProviderSemanticInterpretation):
        data = payload.model_dump()
    else:
        parsed = ProviderSemanticInterpretation.model_validate(payload)
        data = parsed.model_dump()
    op, op_unsup = _parse_operation(data.get("structural_operation"))
    unsup = list(data.get("unsupported_constraints") or []) + op_unsup
    # Preserve caller-declared unsupported constraints; never silently drop.
    unsupported_flag = bool(data.get("unsupported")) or bool(op_unsup)
    raw_filters = data.get("filters") or {}
    if isinstance(raw_filters, list):
        filters = {
            str(item.get("key")): item.get("value")
            for item in raw_filters
            if isinstance(item, dict) and item.get("key") is not None
        }
    elif isinstance(raw_filters, dict):
        filters = dict(raw_filters)
    else:
        filters = {}
    return SemanticInterpretation(
        original_question=question,
        semantic_subquery=data.get("semantic_subquery") or question,
        requested_seed_type=_parse_seed_type(data.get("requested_seed_type")),
        structural_operation=op,
        filters=filters,
        constraints=list(data.get("constraints") or []),
        unsupported_constraints=unsup,
        max_bom_depth=data.get("max_bom_depth"),
        ambiguous=bool(data.get("ambiguous")),
        unresolved=bool(data.get("unresolved")),
        unsupported=unsupported_flag,
        notes=list(data.get("notes") or []),
        source=source,
    )


def resolve_interpretation(
    question: str,
    *,
    mode: InterpretationMode,
    explicit: SemanticInterpretation | None = None,
    simulated_payload: dict[str, Any] | None = None,
) -> SemanticInterpretation:
    if mode is InterpretationMode.EXPLICIT:
        if explicit is None:
            raise ValueError("explicit interpretation required for InterpretationMode.EXPLICIT")
        return explicit
    if mode is InterpretationMode.SIMULATED_LLM:
        if simulated_payload is None:
            raise ValueError("simulated_interpretation payload required")
        return interpret_from_provider_payload(
            question, simulated_payload, source=InterpretationMode.SIMULATED_LLM
        )
    if mode is InterpretationMode.LLM:
        raise RuntimeError(
            "Paid LLM interpretation is not authorized in M5.3a; use simulated_llm or explicit."
        )
    raise ValueError(f"unknown interpretation mode: {mode}")
