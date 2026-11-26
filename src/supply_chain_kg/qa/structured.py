"""Natural-language selection of predefined M5.1 structured operations (M5.4a offline)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Callable, Literal

from neo4j import Session
from pydantic import BaseModel, Field

from supply_chain_kg.qa.catalog import (
    ALLOWED_STRUCTURED_OPERATIONS,
    OPERATION_CATALOG,
    catalog_for_prompt,
    get_operation,
)
from supply_chain_kg.qa.config import OPERATION_SELECTION_PROMPT_VERSION, RetrievalConfig
from supply_chain_kg.qa.models import SelectionStatus, StructuredSelectionTrace
from supply_chain_kg.retrieval import retrieve
from supply_chain_kg.retrieval.models import RetrievalOperation, RetrievalResult
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.text_to_cypher.candidates import (
    load_item_alias_index,
    load_runtime_entity_index,
    retrieve_entity_candidates,
)
from supply_chain_kg.text_to_cypher.models import KnownEntity
from supply_chain_kg.text_to_cypher.candidates import verify_known_entities


class ProviderParam(BaseModel):
    key: str
    value: str


class ProviderOperationSelection(BaseModel):
    """Structured output schema for NL → M5.1 operation selection."""

    status: Literal[
        "operation_selected",
        "ambiguous_entity",
        "unresolved_entity",
        "unsupported",
        "unsupported_composition",
        "unsupported_constraint",
    ]
    operation: str | None = None
    parameters: list[ProviderParam] = Field(default_factory=list)
    selected_entity_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


SimulatedSelector = Callable[
    [str, list[dict[str, Any]], list[dict[str, Any]]], ProviderOperationSelection | dict[str, Any]
]


def operation_selection_prompt_bundle(
    question: str,
    *,
    candidates: list[dict[str, Any]],
    known_entities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "prompt_version": OPERATION_SELECTION_PROMPT_VERSION,
        "instructions": [
            "Select exactly one allowlisted M5.1 structured retrieval operation, or abstain.",
            "Do not invent operation names outside the catalog.",
            "Do not compose multiple operations.",
            "Map entity mentions to candidate canonical ids when unambiguous.",
            "Assumptions are unverified metadata.",
            "Preserve unsupported user constraints via unsupported_constraint status.",
        ],
        "catalog": catalog_for_prompt(),
        "question": question,
        "entity_candidates": candidates,
        "known_entities": known_entities or [],
    }


def _params_to_dict(params: list[ProviderParam] | list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in params or []:
        if isinstance(p, ProviderParam):
            key, value = p.key, p.value
        else:
            key, value = str(p.get("key")), p.get("value")
        out[key] = value
    return out


def coerce_provider_selection(
    payload: ProviderOperationSelection | dict[str, Any],
) -> ProviderOperationSelection:
    if isinstance(payload, ProviderOperationSelection):
        return payload
    return ProviderOperationSelection.model_validate(payload)


def gather_entity_candidates(
    session: Session,
    question: str,
    *,
    known_entities: list[KnownEntity] | None = None,
    max_candidates: int = 12,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Lexical candidates + verified known entities. Returns (candidates, known_ok, known_errors)."""
    alias_index = load_item_alias_index()
    entity_index = load_runtime_entity_index(session)
    candidates = retrieve_entity_candidates(
        session,
        question,
        alias_index=alias_index,
        max_candidates=max_candidates,
        entity_index=entity_index,
    )
    cand_dicts = [asdict(c) for c in candidates]
    known_ok: list[dict[str, Any]] = []
    known_errors: list[str] = []
    if known_entities:
        verified, errors = verify_known_entities(session, known_entities)
        known_ok = [asdict(v) for v in verified]
        known_errors = list(errors)
    return cand_dicts, known_ok, known_errors


def _coerce_param_types(
    operation: str, raw: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    entry = get_operation(operation)
    errors: list[str] = []
    if entry is None:
        return {}, [f"unknown_operation:{operation}"]
    out: dict[str, Any] = {}
    specs = {p.name: p for p in entry.parameters}
    for name, spec in specs.items():
        if name not in raw or raw[name] in (None, ""):
            if spec.required:
                errors.append(f"missing_required_parameter:{name}")
            elif spec.default is not None:
                out[name] = spec.default
            continue
        val = raw[name]
        if spec.value_type == "int":
            try:
                ival = int(val)
            except (TypeError, ValueError):
                errors.append(f"invalid_int:{name}:{val}")
                continue
            if spec.min_value is not None and ival < spec.min_value:
                errors.append(f"int_below_min:{name}:{ival}")
                continue
            if spec.max_value is not None and ival > spec.max_value:
                errors.append(f"int_above_max:{name}:{ival}")
                continue
            out[name] = ival
        elif spec.value_type == "bool":
            if isinstance(val, bool):
                out[name] = val
            elif str(val).lower() in {"true", "1", "yes"}:
                out[name] = True
            elif str(val).lower() in {"false", "0", "no"}:
                out[name] = False
            else:
                errors.append(f"invalid_bool:{name}:{val}")
        else:
            out[name] = str(val)
    # Reject unexpected params rather than silently dropping constraints encoded as params
    for key in raw:
        if key not in specs:
            errors.append(f"unsupported_parameter:{key}")
    return out, errors


def _entity_exists(session: Session, entity_type: str, entity_id: str) -> bool:
    row = session.run(
        f"MATCH (n:{entity_type} {{id: $id}}) RETURN n.id AS id LIMIT 1",
        id=entity_id,
    ).single()
    return row is not None


def validate_operation_selection(
    session: Session,
    selection: ProviderOperationSelection,
    *,
    candidates: list[dict[str, Any]] | None = None,
) -> tuple[SelectionStatus, dict[str, Any], list[str]]:
    """Validate allowlisted operation + parameters + entity types/existence."""
    status = SelectionStatus(selection.status)
    if status is not SelectionStatus.OPERATION_SELECTED:
        return status, {}, list(selection.notes or [])

    op = selection.operation
    if not op or op not in ALLOWED_STRUCTURED_OPERATIONS:
        return (
            SelectionStatus.INVALID_OPERATION,
            {},
            [f"operation_not_allowlisted:{op}"],
        )

    raw_params = _params_to_dict(selection.parameters)
    typed, errors = _coerce_param_types(op, raw_params)
    if errors:
        return SelectionStatus.VALIDATION_REJECTED, typed, errors

    entry = OPERATION_CATALOG[op]
    # Entity existence / type checks for typed entity parameters
    for spec in entry.parameters:
        if spec.entity_type and spec.name in typed:
            eid = str(typed[spec.name])
            etype = spec.entity_type
            if etype == "any":
                # entity retrieval uses separate entity_type param
                continue
            if not _entity_exists(session, etype, eid):
                errors.append(f"entity_not_found:{etype}:{eid}")
        if spec.name == "entity_id" and "entity_type" in typed:
            etype = str(typed["entity_type"])
            eid = str(typed["entity_id"])
            if etype not in {
                "Supplier",
                "Facility",
                "Item",
                "Customer",
                "Order",
                "Incident",
            }:
                errors.append(f"invalid_entity_type:{etype}")
            elif not _entity_exists(session, etype, eid):
                errors.append(f"entity_not_found:{etype}:{eid}")

    # fact_evidence requires fact_id or predicate lookup keys
    if op == RetrievalOperation.FACT_EVIDENCE.value:
        if not typed.get("fact_id") and not typed.get("predicate"):
            errors.append("fact_evidence_requires_fact_id_or_predicate")

    if errors:
        return SelectionStatus.VALIDATION_REJECTED, typed, errors

    # Compatibility note: selected_entity_ids should align with parameters when provided
    notes: list[str] = []
    if selection.selected_entity_ids and candidates is not None:
        cand_ids = {c.get("entity_id") for c in candidates}
        for eid in selection.selected_entity_ids:
            if eid not in cand_ids and eid not in set(typed.values()):
                notes.append(f"selected_entity_not_in_candidates:{eid}")

    return SelectionStatus.OPERATION_SELECTED, typed, notes


def execute_structured_operation(
    session: Session,
    operation: str,
    parameters: dict[str, Any],
    *,
    retrieval_config: RetrievalConfig | None = None,
) -> RetrievalResult | dict:
    """Dispatch a validated allowlisted operation via M5.1 ``retrieve``."""
    cfg = retrieval_config or RetrievalConfig()
    return retrieve(
        session,
        operation,
        entity_type=parameters.get("entity_type"),
        entity_id=parameters.get("entity_id"),
        facility_id=parameters.get("facility_id"),
        item_id=parameters.get("item_id"),
        incident_id=parameters.get("incident_id"),
        fact_id=parameters.get("fact_id"),
        predicate=parameters.get("predicate"),
        subject_id=parameters.get("subject_id"),
        object_id=parameters.get("object_id"),
        max_bom_depth=parameters.get("max_bom_depth", cfg.max_bom_depth),
        include_paths=cfg.include_paths,
        include_provenance=cfg.include_provenance,
        include_non_accepted=cfg.include_non_accepted,
        max_explained_entities=cfg.max_explained_entities,
        max_paths_per_entity=cfg.max_paths_per_entity,
    )


def select_and_retrieve_structured(
    session: Session,
    question: str,
    *,
    known_entities: list[KnownEntity] | None = None,
    simulated_selection: ProviderOperationSelection | dict[str, Any] | None = None,
    simulated_selector: SimulatedSelector | None = None,
    retrieval_config: RetrievalConfig | None = None,
    source: Literal["simulated", "llm", "explicit"] = "simulated",
) -> tuple[StructuredSelectionTrace, RetrievalResult | dict | None]:
    """NL structured path: candidates → (simulated) selection → validate → execute."""
    candidates, known_ok, known_errors = gather_entity_candidates(
        session, question, known_entities=known_entities
    )
    if known_errors and not simulated_selection and simulated_selector is None:
        trace = StructuredSelectionTrace(
            question=question,
            status=SelectionStatus.UNRESOLVED_ENTITY,
            entity_candidates=candidates,
            known_entities=known_ok,
            validation_errors=known_errors,
            notes=["Caller-provided known entities failed runtime validation."],
            source=source,
        )
        return trace, None

    if simulated_selection is not None:
        provider = coerce_provider_selection(simulated_selection)
    elif simulated_selector is not None:
        provider = coerce_provider_selection(
            simulated_selector(question, candidates, known_ok)
        )
    else:
        raise ValueError(
            "M5.4a requires simulated_selection or simulated_selector "
            "(paid operation selection is not authorized)."
        )

    status, params, val_notes = validate_operation_selection(
        session, provider, candidates=candidates
    )
    trace = StructuredSelectionTrace(
        question=question,
        status=status,
        operation=provider.operation,
        parameters=params if status is SelectionStatus.OPERATION_SELECTED else _params_to_dict(
            provider.parameters
        ),
        selected_entity_ids=list(provider.selected_entity_ids or []),
        assumptions=list(provider.assumptions or []),
        entity_candidates=candidates,
        known_entities=known_ok,
        model_output=provider.model_dump(),
        validation_errors=val_notes
        if status is not SelectionStatus.OPERATION_SELECTED
        else [],
        notes=list(provider.notes or [])
        + (val_notes if status is SelectionStatus.OPERATION_SELECTED else [])
        + known_errors,
        source=source,
    )

    if status is not SelectionStatus.OPERATION_SELECTED:
        return trace, None

    result = execute_structured_operation(
        session, provider.operation or "", params, retrieval_config=retrieval_config
    )
    return trace, result


def normalize_retrieval_result(result: RetrievalResult | dict | None) -> RetrievalResult | None:
    """Normalize fact_evidence dict responses into RetrievalResult when possible."""
    if result is None:
        return None
    if isinstance(result, RetrievalResult):
        return result
    if isinstance(result, dict):
        # fact_evidence convenience dict — wrap minimally for downstream assembly
        from supply_chain_kg.retrieval.models import (
            OperationAnswer,
            RetrievalCoverage,
            RetrievalRequest,
            RetrievedContext,
        )

        payload = dict(result)
        return RetrievalResult(
            query=RetrievalRequest(
                operation=RetrievalOperation.FACT_EVIDENCE,
                strategy="structured",
                fact_id=payload.get("fact_id"),
            ),
            answer=OperationAnswer(
                operation=RetrievalOperation.FACT_EVIDENCE,
                found=bool(payload.get("found", True)),
                payload=payload,
                qualifications=list(payload.get("qualifications") or []),
            ),
            context=RetrievedContext(),
            coverage=RetrievalCoverage(
                provenance_requested=True,
                provenance_availability="partial",
                notes=["Normalized from fact_evidence dict response."],
            ),
        )
    raise TypeError(f"unexpected retrieval result type: {type(result)}")


def selection_trace_dict(trace: StructuredSelectionTrace) -> dict[str, Any]:
    return to_jsonable(trace.to_dict())
