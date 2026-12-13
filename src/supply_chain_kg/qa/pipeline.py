"""Common question-answering interface with independently executable stages."""

from __future__ import annotations

import json
from typing import Any

from neo4j import Session

from supply_chain_kg.qa.assemble import assemble_context
from supply_chain_kg.qa.config import ContextConfig, GenerationConfig, RetrievalConfig
from supply_chain_kg.qa.generate import (
    ProviderGeneratedAnswer,
    SimulatedGenerator,
    generate_answer,
)
from supply_chain_kg.qa.models import (
    AnswerStatus,
    AssembledContext,
    GeneratedAnswer,
    QAStrategy,
    QuestionAnsweringResult,
    ReferenceRegistry,
    SelectionStatus,
    StructuredSelectionTrace,
    ValidationOutcome,
)
from supply_chain_kg.qa.render import (
    render_answer,
    render_from_selection_failure,
    render_non_answer,
)
from supply_chain_kg.qa.structured import (
    ProviderOperationSelection,
    SimulatedSelector,
    normalize_retrieval_result,
    select_and_retrieve_structured,
)
from supply_chain_kg.qa.validate import validate_generated_answer
from supply_chain_kg.retrieval.models import RetrievalResult
from supply_chain_kg.semantic.config import SemanticConfig
from supply_chain_kg.semantic.models import SemanticRetrievalRequest
from supply_chain_kg.semantic.pipeline import retrieve_semantic
from supply_chain_kg.semantic.vectors import VectorStore
from supply_chain_kg.text_to_cypher.models import ExecutionLimits, KnownEntity
from supply_chain_kg.text_to_cypher.pipeline import retrieve_text_to_cypher


def retrieve_knowledge(
    session: Session | None,
    question: str,
    strategy: QAStrategy | str,
    *,
    retrieval_config: RetrievalConfig | None = None,
    known_entities: list[KnownEntity] | None = None,
    # Structured NL
    simulated_selection: ProviderOperationSelection | dict[str, Any] | None = None,
    simulated_selector: SimulatedSelector | None = None,
    # Text-to-Cypher
    fixed_generation: dict[str, Any] | None = None,
    t2c_generator: Any | None = None,
    source_is_model_generated: bool | None = None,
    execution_limits: ExecutionLimits | None = None,
    generator_max_variable_length_depth: int | None = None,
    structured_source: str = "simulated",
    # Semantic
    semantic_request: SemanticRetrievalRequest | None = None,
    semantic_config: SemanticConfig | None = None,
    vector_store: VectorStore | None = None,
    saved_query_vector: list[float] | None = None,
    embedding_client: Any | None = None,
    llm_ops: Any | None = None,
) -> tuple[RetrievalResult | None, dict[str, Any]]:
    """Execute exactly one explicit retrieval strategy. No cross-strategy fallback."""
    strat = QAStrategy(strategy)
    cfg = retrieval_config or RetrievalConfig()
    trace: dict[str, Any] = {"strategy": strat.value, "question": question}

    if strat is QAStrategy.STRUCTURED:
        if session is None:
            raise ValueError("structured retrieval requires a Neo4j session")
        sel_trace, raw = select_and_retrieve_structured(
            session,
            question,
            known_entities=known_entities,
            simulated_selection=simulated_selection,
            simulated_selector=simulated_selector,
            retrieval_config=cfg,
            source=structured_source,  # type: ignore[arg-type]
        )
        trace["structured_selection"] = sel_trace.to_dict()
        if raw is None:
            trace["selection_failed"] = True
            return None, trace
        result = normalize_retrieval_result(raw)
        if result is not None and result.query.strategy is None:
            result.query.strategy = strat.value
            result.query.question = question
        return result, trace

    if strat is QAStrategy.TEXT_TO_CYPHER:
        if session is None:
            raise ValueError("text_to_cypher requires a Neo4j session")
        # Preserve default live-execution gate: fixed_generation offline path uses
        # source_is_model_generated=False unless caller overrides.
        src_flag = False if source_is_model_generated is None else source_is_model_generated
        result = retrieve_text_to_cypher(
            session,
            question,
            known_entities=known_entities,
            generator=t2c_generator,
            fixed_generation=fixed_generation,
            source_is_model_generated=src_flag,
            execution_limits=execution_limits,
            generator_max_variable_length_depth=generator_max_variable_length_depth,
        )
        trace["text_to_cypher"] = {
            "generation_status": result.query.generation_status,
            "validation_outcome": result.coverage.validation_outcome,
            "execution_outcome": result.coverage.execution_outcome,
        }
        return result, trace

    if strat is QAStrategy.SEMANTIC_GRAPHRAG:
        if vector_store is None:
            raise ValueError("semantic_graphrag requires vector_store")
        if semantic_request is None:
            raise ValueError("semantic_graphrag requires semantic_request")
        result = retrieve_semantic(
            session,
            semantic_request,
            store=vector_store,
            config=semantic_config,
            embedding_client=embedding_client,
            llm_ops=llm_ops,
            saved_query_vector=saved_query_vector,
        )
        trace["semantic"] = {
            "selection_mode": semantic_request.selection_mode.value
            if hasattr(semantic_request.selection_mode, "value")
            else semantic_request.selection_mode,
            "interpretation_mode": semantic_request.interpretation_mode.value
            if hasattr(semantic_request.interpretation_mode, "value")
            else semantic_request.interpretation_mode,
        }
        return result, trace

    raise ValueError(f"unsupported strategy: {strat}")


def assemble_from_retrieval(
    result: RetrievalResult,
    *,
    question: str | None = None,
    strategy: str | None = None,
    context_config: ContextConfig | None = None,
) -> tuple[AssembledContext, ReferenceRegistry]:
    return assemble_context(
        result, question=question, strategy=strategy, config=context_config
    )


def generate_from_context(
    question: str,
    assembled: AssembledContext,
    registry: ReferenceRegistry,
    *,
    generation_config: GenerationConfig | None = None,
    simulated_answer: ProviderGeneratedAnswer | dict[str, Any] | None = None,
    simulated_generator: SimulatedGenerator | None = None,
) -> tuple[GeneratedAnswer, dict[str, Any]]:
    return generate_answer(
        question,
        assembled,
        registry,
        config=generation_config,
        simulated_answer=simulated_answer,
        simulated_generator=simulated_generator,
    )


def validate_and_render(
    generation: GeneratedAnswer,
    assembled: AssembledContext,
    registry: ReferenceRegistry,
) -> tuple[ValidationOutcome, Any]:
    validation = validate_generated_answer(
        generation, assembled=assembled, registry=registry
    )
    rendered = render_answer(generation, validation, assembled, registry)
    return validation, rendered


def answer_question(
    question: str,
    strategy: QAStrategy | str,
    *,
    session: Session | None = None,
    retrieval_config: RetrievalConfig | None = None,
    context_config: ContextConfig | None = None,
    generation_config: GenerationConfig | None = None,
    known_entities: list[KnownEntity] | None = None,
    simulated_selection: ProviderOperationSelection | dict[str, Any] | None = None,
    simulated_selector: SimulatedSelector | None = None,
    fixed_generation: dict[str, Any] | None = None,
    t2c_generator: Any | None = None,
    source_is_model_generated: bool | None = None,
    execution_limits: ExecutionLimits | None = None,
    generator_max_variable_length_depth: int | None = None,
    structured_source: str = "simulated",
    semantic_request: SemanticRetrievalRequest | None = None,
    semantic_config: SemanticConfig | None = None,
    vector_store: VectorStore | None = None,
    saved_query_vector: list[float] | None = None,
    embedding_client: Any | None = None,
    llm_ops: Any | None = None,
    simulated_answer: ProviderGeneratedAnswer | dict[str, Any] | None = None,
    simulated_generator: SimulatedGenerator | None = None,
    qa_llm_ops: Any | None = None,
    # Generation-only: skip retrieval
    retrieval_result: RetrievalResult | None = None,
    skip_generation: bool = False,
) -> QuestionAnsweringResult:
    """Explicit-strategy QA. Failures stay visible; no strategy fallback."""
    strat = QAStrategy(strategy)
    diagnostics: dict[str, Any] = {}
    usage: dict[str, Any] = {"paid_calls": 0, "mode": "offline_m54a"}

    if retrieval_result is not None:
        result = retrieval_result
        trace = {
            "strategy": strat.value,
            "question": question,
            "retrieval_source": "provided_retrieval_result",
        }
    else:
        result, trace = retrieve_knowledge(
            session,
            question,
            strat,
            retrieval_config=retrieval_config,
            known_entities=known_entities,
            simulated_selection=simulated_selection,
            simulated_selector=simulated_selector,
            fixed_generation=fixed_generation,
            t2c_generator=t2c_generator,
            source_is_model_generated=source_is_model_generated,
            execution_limits=execution_limits,
            generator_max_variable_length_depth=generator_max_variable_length_depth,
            structured_source=structured_source,
            semantic_request=semantic_request,
            semantic_config=semantic_config,
            vector_store=vector_store,
            saved_query_vector=saved_query_vector,
            embedding_client=embedding_client,
            llm_ops=llm_ops,
        )

    # Structured selection abstention / failure without RetrievalResult
    if result is None:
        sel = (trace.get("structured_selection") or {}) if isinstance(trace, dict) else {}
        if sel:
            st = StructuredSelectionTrace(
                question=question,
                status=sel.get("status") or SelectionStatus.UNSUPPORTED,
                operation=sel.get("operation"),
                parameters=sel.get("parameters") or {},
                selected_entity_ids=sel.get("selected_entity_ids") or [],
                assumptions=sel.get("assumptions") or [],
                entity_candidates=sel.get("entity_candidates") or [],
                known_entities=sel.get("known_entities") or [],
                model_output=sel.get("model_output"),
                validation_errors=sel.get("validation_errors") or [],
                notes=sel.get("notes") or [],
                source=sel.get("source") or "simulated",
            )
            rendered = render_from_selection_failure(st)
        else:
            rendered = render_non_answer(
                status=AnswerStatus.RETRIEVAL_FAILED,
                message="Retrieval returned no result for the selected strategy.",
            )
        return QuestionAnsweringResult(
            question=question,
            strategy=strat,
            retrieval_trace=trace,
            retrieval_result=None,
            rendered=rendered,
            diagnostics=diagnostics,
            usage=usage,
        )

    assembled, registry = assemble_from_retrieval(
        result,
        question=question,
        strategy=strat.value,
        context_config=context_config,
    )
    diagnostics["assembly"] = assembled.diagnostics

    if skip_generation:
        rendered = render_answer(None, None, assembled, registry)
        return QuestionAnsweringResult(
            question=question,
            strategy=strat,
            retrieval_trace=trace,
            retrieval_result=result,
            assembled_context=assembled,
            reference_registry=registry,
            rendered=rendered,
            diagnostics=diagnostics,
            usage=usage,
        )

    # Deterministic non-answer when retrieval execution clearly failed (T2C)
    cov = result.coverage
    if cov.execution_outcome in {"failed", "error"} or (
        cov.validation_outcome
        in {"rejected_policy", "rejected_schema", "rejected_security"}
        and not result.answer.found
    ):
        rendered = render_non_answer(
            status=AnswerStatus.RETRIEVAL_FAILED,
            message=(
                f"Retrieval did not produce an executable answer "
                f"(validation={cov.validation_outcome}, execution={cov.execution_outcome}). "
                "No alternate retrieval strategy was attempted."
            ),
            qualifications=list(result.answer.qualifications or []),
        )
        return QuestionAnsweringResult(
            question=question,
            strategy=strat,
            retrieval_trace=trace,
            retrieval_result=result,
            assembled_context=assembled,
            reference_registry=registry,
            rendered=rendered,
            diagnostics=diagnostics,
            usage=usage,
        )

    if qa_llm_ops is not None and simulated_answer is None and simulated_generator is None:
        generation, gen_diag = qa_llm_ops.generate_answer(question, assembled, registry)
    else:
        generation, gen_diag = generate_from_context(
            question,
            assembled,
            registry,
            generation_config=generation_config,
            simulated_answer=simulated_answer,
            simulated_generator=simulated_generator,
        )
    diagnostics["generation"] = gen_diag
    validation, rendered = validate_and_render(generation, assembled, registry)
    diagnostics["validation"] = validation.to_dict()

    # Size diagnostics
    try:
        diagnostics["serialized_qa_result_bytes_estimate"] = len(
            json.dumps(
                {
                    "retrieval_bytes": assembled.diagnostics.get(
                        "original_retrieval_result_bytes"
                    ),
                    "assembled_bytes": assembled.diagnostics.get("assembled_context_bytes"),
                }
            )
        )
    except Exception:  # noqa: BLE001
        pass

    return QuestionAnsweringResult(
        question=question,
        strategy=strat,
        retrieval_trace=trace,
        retrieval_result=result,
        assembled_context=assembled,
        reference_registry=registry,
        generation=generation,
        validation=validation,
        rendered=rendered,
        diagnostics=diagnostics,
        usage=usage,
    )
