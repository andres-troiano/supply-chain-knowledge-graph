"""End-to-end Text-to-Cypher retrieval pipeline (M5.2)."""

from __future__ import annotations

import time
from typing import Any

from neo4j import Session

from supply_chain_kg.retrieval.models import (
    ContextLimits,
    OperationAnswer,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)
from supply_chain_kg.text_to_cypher.candidates import (
    retrieve_entity_candidates,
    verify_known_entities,
)
from supply_chain_kg.text_to_cypher.config import TextToCypherConfig
from supply_chain_kg.text_to_cypher.enrich import enrich_execution_context
from supply_chain_kg.text_to_cypher.execute import execute_validated_query
from supply_chain_kg.text_to_cypher.explain import explain_readonly
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import (
    ExecutionLimits,
    ExecutionOutcome,
    GenerationStatus,
    KnownEntity,
    TextToCypherTrace,
    ValidationOutcome,
)
from supply_chain_kg.text_to_cypher.schema import SCHEMA_VERSION
from supply_chain_kg.text_to_cypher.validate import validate_cypher

# Errors eligible for a single repair attempt
_REPAIRABLE = frozenset(
    {
        ValidationOutcome.REJECTED_SYNTAX,
        ValidationOutcome.REJECTED_SCHEMA,
        ValidationOutcome.REJECTED_PARAMETERS,
        ValidationOutcome.REJECTED_EXPLAIN,
    }
)

_NON_REPAIRABLE = frozenset(
    {
        ValidationOutcome.REJECTED_POLICY,
        ValidationOutcome.REJECTED_NOT_READONLY,
        ValidationOutcome.REJECTED_RESOURCE,
    }
)


def retrieve_text_to_cypher(
    session: Session,
    question: str,
    *,
    known_entities: list[KnownEntity] | None = None,
    context_limits: ContextLimits | None = None,
    execution_limits: ExecutionLimits | None = None,
    generator: CypherGenerator | None = None,
    fixed_generation: dict[str, Any] | None = None,
    source_is_model_generated: bool | None = None,
    generator_max_variable_length_depth: int | None = None,
) -> RetrievalResult:
    """Translate a natural-language question into controlled Cypher retrieval.

    Offline stage: pass ``fixed_generation`` or a ``CypherGenerator`` with
    ``simulated_responder``. Live paid generation is blocked by default.
    """
    limits = execution_limits or ExecutionLimits()
    ctx_limits = context_limits or ContextLimits(include_paths=False)
    gen = generator or CypherGenerator(config=TextToCypherConfig(mode="simulated"))
    generator_depth = (
        limits.max_variable_length_depth
        if generator_max_variable_length_depth is None
        else generator_max_variable_length_depth
    )
    t0 = time.perf_counter()

    mode = "known_entities" if known_entities else "natural_language"
    verified: list[KnownEntity] = []
    verify_errors: list[str] = []
    candidates = []
    if known_entities:
        verified, verify_errors = verify_known_entities(session, known_entities)
    else:
        t_cand = time.perf_counter()
        candidates = retrieve_entity_candidates(session, question)
        cand_ms = (time.perf_counter() - t_cand) * 1000
    if known_entities:
        cand_ms = 0.0

    trace = TextToCypherTrace(
        question=question,
        mode=mode,  # type: ignore[arg-type]
        known_entities=verified,
        candidates=candidates,
        prompt_configuration_id=gen.config.prompt_configuration_id,
        schema_version=SCHEMA_VERSION,
        model=gen.config.inference.model,
        configuration_id=gen.config.configuration_id,
        diagnostics={"candidate_ms": round(cand_ms, 3), "known_entity_errors": verify_errors},
    )

    if verify_errors and known_entities and not verified:
        return _abstain_result(
            question,
            trace,
            status=GenerationStatus.UNRESOLVED_ENTITY.value,
            reason="known_entities_not_found:" + ";".join(verify_errors),
            ctx_limits=ctx_limits,
        )

    # Generation (simulated / cached / blocked paid)
    if fixed_generation is not None:
        from supply_chain_kg.text_to_cypher.generator import coerce_provider_generation
        from supply_chain_kg.text_to_cypher.models import GenerationAttempt

        parsed = coerce_provider_generation(fixed_generation)
        attempt = GenerationAttempt(
            attempt_index=0,
            status=parsed.status,
            cypher=parsed.cypher,
            parameters=parsed.parameters_dict(),
            expected_result_type=parsed.expected_result_type,
            selected_entity_ids=list(parsed.selected_entity_ids or []),
            assumptions=list(parsed.assumptions or []),
            abstention_reason=parsed.abstention_reason,
            unresolved_mentions=list(parsed.unresolved_mentions or []),
            raw=parsed.model_dump(),
            cache_status="fixed_input",
        )
        is_model = bool(source_is_model_generated)
    else:
        attempt = gen.generate(
            question,
            known_entities=verified or None,
            candidates=candidates or None,
            max_variable_length_depth=generator_depth,
        )
        is_model = source_is_model_generated
        if is_model is None:
            is_model = attempt.cache_status in {"miss_paid", "hit"} and gen.config.mode == "paid"

    trace.generation_attempts.append(attempt)

    if attempt.status != GenerationStatus.QUERY_GENERATED.value or not attempt.cypher:
        return _abstain_result(
            question,
            trace,
            status=attempt.status,
            reason=attempt.abstention_reason or attempt.error or attempt.status,
            ctx_limits=ctx_limits,
        )

    t_val = time.perf_counter()
    validation = validate_cypher(attempt.cypher, attempt.parameters, limits)
    if validation.outcome is ValidationOutcome.ACCEPTED:
        validation = explain_readonly(session, attempt.cypher, attempt.parameters, limits, validation)
    val_ms = (time.perf_counter() - t_val) * 1000
    trace.diagnostics["validation_ms"] = round(val_ms, 3)

    # One repair attempt for eligible errors (simulated or paid generation)
    if (
        validation.outcome in _REPAIRABLE
        and validation.outcome not in _NON_REPAIRABLE
        and fixed_generation is None
    ):
        feedback = ";".join(validation.reasons)[:500]
        repair = gen.generate(
            question,
            known_entities=verified or None,
            candidates=candidates or None,
            repair_feedback=feedback,
            attempt_index=1,
            repair_of_attempt=0,
            max_variable_length_depth=generator_depth,
        )
        trace.generation_attempts.append(repair)
        if repair.status == GenerationStatus.QUERY_GENERATED.value and repair.cypher:
            validation = validate_cypher(repair.cypher, repair.parameters, limits)
            if validation.outcome is ValidationOutcome.ACCEPTED:
                validation = explain_readonly(
                    session, repair.cypher, repair.parameters, limits, validation
                )
            attempt = repair

    trace.validation = validation

    if validation.outcome is not ValidationOutcome.ACCEPTED:
        return RetrievalResult(
            query=RetrievalRequest(
                operation=RetrievalOperation.TEXT_TO_CYPHER,
                strategy="text_to_cypher",
                question=question,
                cypher=attempt.cypher,
                parameters=attempt.parameters,
                generation_status=attempt.status,
                generation_trace=trace.to_dict(),
                context=ctx_limits,
            ),
            answer=OperationAnswer(
                operation=RetrievalOperation.TEXT_TO_CYPHER,
                found=False,
                payload={"status": "validation_rejected", "reasons": validation.reasons},
                qualifications=[
                    "Execution success is not assessed until validation passes.",
                    "Semantic correctness is not assessed by the validator.",
                ],
            ),
            coverage=RetrievalCoverage(
                answer_complete_within_scope=False,
                execution_complete=False,
                semantic_correctness="not_assessed",
                supporting_fact_coverage="not_applicable",
                validation_outcome=validation.outcome.value,
                execution_outcome=ExecutionOutcome.NOT_EXECUTED.value,
                notes=validation.reasons,
            ),
        )

    t_ex = time.perf_counter()
    execution = execute_validated_query(
        session,
        attempt.cypher,
        attempt.parameters,
        limits,
        validation,
        source_is_model_generated=bool(is_model),
    )
    trace.diagnostics["execution_ms"] = round((time.perf_counter() - t_ex) * 1000, 3)
    trace.execution = execution

    context = None
    enrich_summary: dict[str, Any] = {}
    if (
        execution.outcome in {ExecutionOutcome.SUCCESS, ExecutionOutcome.EMPTY, ExecutionOutcome.TRUNCATED}
        and ctx_limits.include_provenance
    ):
        t_en = time.perf_counter()
        context, enrich_summary = enrich_execution_context(
            session, execution, context_limits=ctx_limits
        )
        trace.diagnostics["enrichment_ms"] = round((time.perf_counter() - t_en) * 1000, 3)

    from supply_chain_kg.retrieval.models import RetrievedContext

    answer_complete: bool | None
    if execution.outcome is ExecutionOutcome.SUCCESS:
        answer_complete = True if not execution.truncated else False
    elif execution.outcome is ExecutionOutcome.EMPTY:
        answer_complete = True
    elif execution.outcome is ExecutionOutcome.TRUNCATED:
        answer_complete = False
    else:
        answer_complete = False

    trace.diagnostics["total_ms"] = round((time.perf_counter() - t0) * 1000, 3)

    return RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.TEXT_TO_CYPHER,
            strategy="text_to_cypher",
            question=question,
            cypher=attempt.cypher,
            parameters=attempt.parameters,
            generation_status=attempt.status,
            generation_trace=trace.to_dict(),
            context=ctx_limits,
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.TEXT_TO_CYPHER,
            found=execution.outcome
            in {
                ExecutionOutcome.SUCCESS,
                ExecutionOutcome.EMPTY,
                ExecutionOutcome.TRUNCATED,
            },
            payload={
                "columns": execution.columns,
                "rows": execution.rows,
                "row_count": execution.row_count,
                "expected_result_type": attempt.expected_result_type,
                "assumptions": attempt.assumptions,
                "selected_entity_ids": attempt.selected_entity_ids,
            },
            qualifications=[
                "Semantic correctness is not_assessed for dynamically generated queries.",
                "Executed Cypher is a computational trace, not original source evidence.",
                "Unknown attributes must not be interpreted as zero.",
            ],
        ),
        context=context or RetrievedContext(),
        coverage=RetrievalCoverage(
            answer_complete_within_scope=answer_complete,
            answer_entities_total=execution.row_count,
            execution_complete=execution.outcome
            in {ExecutionOutcome.SUCCESS, ExecutionOutcome.EMPTY},
            result_truncated=execution.truncated,
            semantic_correctness="not_assessed",
            supporting_fact_coverage=enrich_summary.get("supporting_fact_coverage", "not_applicable"),  # type: ignore[arg-type]
            provenance_requested=ctx_limits.include_provenance,
            provenance_availability=enrich_summary.get("provenance_availability", "not_requested"),  # type: ignore[arg-type]
            validation_outcome=validation.outcome.value,
            execution_outcome=execution.outcome.value,
            notes=[
                *(execution.truncation_reason and [execution.truncation_reason] or []),
                *([f"explain_query_type={validation.explain_query_type}"] if validation.explain_query_type else []),
            ],
        ),
    )


def _abstain_result(
    question: str,
    trace: TextToCypherTrace,
    *,
    status: str,
    reason: str,
    ctx_limits: ContextLimits,
) -> RetrievalResult:
    return RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.TEXT_TO_CYPHER,
            strategy="text_to_cypher",
            question=question,
            generation_status=status,
            generation_trace=trace.to_dict(),
            context=ctx_limits,
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.TEXT_TO_CYPHER,
            found=False,
            payload={"status": status, "reason": reason},
            qualifications=["No Cypher was executed for this abstention/unsupported outcome."],
        ),
        coverage=RetrievalCoverage(
            answer_complete_within_scope=None,
            execution_complete=False,
            semantic_correctness="not_assessed",
            supporting_fact_coverage="not_applicable",
            execution_outcome=ExecutionOutcome.NOT_EXECUTED.value,
            notes=[reason],
        ),
    )
