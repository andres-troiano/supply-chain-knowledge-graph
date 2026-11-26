"""End-to-end semantic GraphRAG pipeline (offline / controlled)."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from typing import Any

from neo4j import Session

from supply_chain_kg.retrieval.models import (
    OperationAnswer,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.candidates import retrieve_lexical_baseline, retrieve_vector_candidates
from supply_chain_kg.semantic.config import SemanticConfig
from supply_chain_kg.semantic.controlled import boost_query_toward_units, controlled_vector_from_text
from supply_chain_kg.semantic.expand import expand_seeds
from supply_chain_kg.semantic.interpret import resolve_interpretation
from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SelectionMode,
    SemanticRetrievalRequest,
    StructuralOperation,
)
from supply_chain_kg.semantic.relevance import apply_relevance_selection, apply_similarity_only
from supply_chain_kg.semantic.seed_mapping import map_candidates_to_seeds
from supply_chain_kg.semantic.vectors import VectorStore


def retrieve_semantic(
    session: Session | None,
    request: SemanticRetrievalRequest,
    *,
    store: VectorStore,
    config: SemanticConfig | None = None,
    run_lexical_baseline: bool = False,
    embedding_client: Any | None = None,
    llm_ops: Any | None = None,
    saved_query_vector: list[float] | None = None,
) -> RetrievalResult:
    """Execute semantic retrieval (+ optional typed expansion).

    ``session`` may be None for claim-only / discovery-without-graph paths in unit tests;
    structural expansion requires a live session.

    Query vectors (priority): controlled_query_vectors → saved_query_vector →
    embedding_client → controlled offline hash vector.
    """
    cfg = config or SemanticConfig()
    t_all = time.perf_counter()
    diagnostics: dict[str, Any] = {}

    if request.interpretation_mode is InterpretationMode.LLM and llm_ops is not None:
        interpretation, interp_diag = llm_ops.interpret_question(request.question)
        diagnostics["interpretation"] = interp_diag
    else:
        interpretation = resolve_interpretation(
            request.question,
            mode=request.interpretation_mode,
            explicit=request.interpretation,
            simulated_payload=request.simulated_interpretation,
        )
    op = interpretation.structural_operation
    top_k_e = interpretation.top_k_entities or cfg.top_k_entities
    top_k_a = interpretation.top_k_assertions or cfg.top_k_assertions

    # Query vectors: controlled override, saved vector, real embed, or offline controlled
    dims = store.entities.dimensions
    query_vector_source = "controlled_hash"
    if request.controlled_query_vectors:
        entity_q = request.controlled_query_vectors.get("entities")
        assertion_q = request.controlled_query_vectors.get("assertions")
        query_vector_source = "controlled_override"
    elif saved_query_vector is not None:
        entity_q = list(saved_query_vector)
        assertion_q = list(saved_query_vector)
        query_vector_source = "saved_query_vector"
    elif embedding_client is not None:
        t_emb = time.perf_counter()
        vecs, emb_diag = embedding_client.embed_texts(
            [interpretation.semantic_subquery], purpose="query"
        )
        diagnostics["query_embedding"] = emb_diag
        diagnostics["query_embedding_ms"] = round((time.perf_counter() - t_emb) * 1000, 3)
        entity_q = vecs[0]
        assertion_q = list(vecs[0])
        query_vector_source = "paid_or_cached_embedding"
    else:
        base = controlled_vector_from_text(
            interpretation.semantic_subquery, dimensions=dims, salt="m5.3a-query"
        )
        entity_q = base
        assertion_q = list(base)
    diagnostics["query_vector_source"] = query_vector_source
    diagnostics["query_vector"] = list(entity_q) if entity_q is not None else None

    t0 = time.perf_counter()
    candidates = retrieve_vector_candidates(
        store,
        entity_query=entity_q,
        assertion_query=assertion_q,
        top_k_entities=top_k_e,
        top_k_assertions=top_k_a,
        entity_filters=request.entity_filters or None,
        assertion_filters=request.assertion_filters or None,
    )
    diagnostics["candidate_ms"] = round((time.perf_counter() - t0) * 1000, 3)

    lexical = None
    if run_lexical_baseline:
        lexical = retrieve_lexical_baseline(
            store,
            interpretation.semantic_subquery,
            top_k_entities=top_k_e,
            top_k_assertions=top_k_a,
            entity_filters=request.entity_filters or None,
            assertion_filters=request.assertion_filters or None,
        )

    t1 = time.perf_counter()
    if request.selection_mode is SelectionMode.SIMILARITY_ONLY:
        selection = apply_similarity_only(candidates)
    elif request.selection_mode is SelectionMode.LLM_RELEVANCE:
        if request.simulated_relevance is not None:
            selection = apply_relevance_selection(
                candidates, payload=request.simulated_relevance
            )
        elif llm_ops is not None:
            selection, sel_diag = llm_ops.select_relevance(
                question=request.question,
                semantic_subquery=interpretation.semantic_subquery,
                candidates_by_collection=candidates,
            )
            diagnostics["relevance"] = sel_diag
        else:
            raise ValueError(
                "llm_relevance requires simulated_relevance or llm_ops"
            )
    else:
        raise ValueError(f"unknown selection mode: {request.selection_mode}")
    diagnostics["selection_ms"] = round((time.perf_counter() - t1) * 1000, 3)

    selected = list(selection.get("selected") or [])
    mapping = map_candidates_to_seeds(
        selected,
        operation=op,
        requested_seed_type=interpretation.requested_seed_type,
        preserve_matched_fact_scope=True,
    )

    expansion: dict[str, Any] | None = None
    if op is StructuralOperation.CLAIM_RETRIEVAL or interpretation.unsupported:
        expansion = {
            "aggregated_answer": {
                "operation": op.value,
                "claim_retrieval_only": op is StructuralOperation.CLAIM_RETRIEVAL,
                "unsupported": interpretation.unsupported,
                "unsupported_constraints": interpretation.unsupported_constraints,
            },
            "per_seed_results": [],
            "context": None,
            "coverage": RetrievalCoverage(
                answer_complete_within_scope=True,
                notes=["no_structural_expansion"],
            ),
            "diagnostics": {},
        }
    else:
        if session is None:
            raise ValueError("Neo4j session required for structural expansion")
        if not mapping.seeds and op not in (
            StructuralOperation.SEMANTIC_ENTITY_DISCOVERY,
            StructuralOperation.CLAIM_RETRIEVAL,
        ):
            expansion = {
                "aggregated_answer": {
                    "operation": op.value,
                    "empty_seeds": True,
                    "note": "No positive canonical seeds after epistemic filtering.",
                },
                "per_seed_results": [],
                "context": None,
                "coverage": RetrievalCoverage(
                    answer_complete_within_scope=True,
                    notes=["no_positive_seeds"],
                ),
                "diagnostics": {},
            }
        else:
            expansion = expand_seeds(
                session,
                mapping.seeds,
                op,
                max_bom_depth=interpretation.max_bom_depth,
                include_paths=request.include_paths,
                include_provenance=request.include_provenance,
                include_non_accepted=request.include_non_accepted,
                max_explained_entities=request.max_explained_entities,
                max_paths_per_entity=request.max_paths_per_entity,
            )

    diagnostics["expand"] = (expansion or {}).get("diagnostics") or {}
    diagnostics["total_ms"] = round((time.perf_counter() - t_all) * 1000, 3)

    agg = (expansion or {}).get("aggregated_answer") or {}
    context = (expansion or {}).get("context")
    cov: RetrievalCoverage = (expansion or {}).get("coverage") or RetrievalCoverage()

    # Coverage honesty for semantic layer
    cov.vector_search_mode = "exact_cosine"
    cov.semantic_seed_recall = "unknown"
    cov.global_semantic_completeness = "not_established"
    if request.selection_mode is SelectionMode.SIMILARITY_ONLY:
        cov.semantic_relevance = "similarity_only"
    elif selection.get("status") == "ambiguous":
        cov.semantic_relevance = "ambiguous"
    elif selection.get("status") in {"selected", "similarity_selected"}:
        cov.semantic_relevance = "selector_selected"
    elif selection.get("status") == "no_relevant_candidate":
        cov.semantic_relevance = "none"
    else:
        cov.semantic_relevance = "not_assessed"
    if op is not StructuralOperation.CLAIM_RETRIEVAL and mapping.seeds:
        cov.structural_complete_for_selected_seeds = True
    cov.notes = list(cov.notes or [])
    cov.notes.extend(
        [
            "vector_search=exact_cosine_over_indexed_collection",
            "semantic_relevance=not_established_by_similarity_alone"
            if request.selection_mode is SelectionMode.SIMILARITY_ONLY
            else f"relevance_selection_status={selection.get('status')}",
            "semantic_seed_recall=unknown",
            "global_semantic_answer_completeness=not_established",
            "real_world_knowledge_completeness=unknown",
        ]
    )
    if interpretation.unsupported_constraints:
        cov.notes.append(
            "unsupported_constraints=" + ",".join(interpretation.unsupported_constraints)
        )

    answer_payload = {
        "strategy": "semantic_graphrag",
        "interpretation": asdict(interpretation),
        "candidates": {
            coll: [asdict(c) for c in items] for coll, items in candidates.items()
        },
        "selection": {
            "mode": selection.get("mode"),
            "status": selection.get("status"),
            "notes": selection.get("notes"),
            "invented_rejected": selection.get("invented_rejected"),
            "selected_unit_ids": [c.unit_id for c in selected],
            "ambiguous_unit_ids": [
                c.unit_id for c in (selection.get("ambiguous") or [])
            ],
        },
        "seeds": [asdict(s) for s in mapping.seeds],
        "matched_assertions": mapping.matched_assertions,
        "excluded_claims": [asdict(c) for c in mapping.excluded_claims],
        "unsupported_mapping_cases": mapping.unsupported_cases,
        "seed_mapping_notes": mapping.notes,
        "aggregated_answer": agg,
        "per_seed_results": (expansion or {}).get("per_seed_results") or [],
        "diagnostics": diagnostics,
        "lexical_baseline": (
            {k: [asdict(c) for c in v] for k, v in lexical.items()} if lexical else None
        ),
        "index": {
            "embedding_model": store.entities.embedding_model,
            "dimensions": store.entities.dimensions,
            "freeze": store.freeze,
            "entity_units": len(store.entities.unit_ids),
            "assertion_units": len(store.assertions.unit_ids),
        },
    }

    query = RetrievalRequest(
        operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
        strategy="semantic_graphrag",
        question=request.question,
        generation_status=interpretation.source.value,
        generation_trace={
            "interpretation": asdict(interpretation),
            "selection_mode": request.selection_mode.value,
        },
        max_bom_depth=interpretation.max_bom_depth,
        effective_max_bom_depth=interpretation.max_bom_depth,
    )

    answer = OperationAnswer(
        operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
        found=bool(mapping.seeds)
        or bool(mapping.matched_assertions)
        or bool(mapping.excluded_claims)
        or bool(selected),
        payload=answer_payload,
        qualifications=[
            "Exact vector search ≠ exhaustive semantic discovery.",
            "Similarity scores are not calibrated probabilities.",
            "Excluded claims remain available without creating positive expansion seeds.",
            "Structural completeness is conditional on selected seeds and traversal scope.",
        ],
    )

    from supply_chain_kg.retrieval.models import RetrievedContext

    result = RetrievalResult(
        query=query,
        answer=answer,
        context=context if context is not None else RetrievedContext(),
        coverage=cov,
    )
    # Attach serialized size diagnostic
    try:
        serialized = json.dumps(to_jsonable(result.to_dict()))
        diagnostics["serialized_result_bytes"] = len(serialized.encode("utf-8"))
        answer.payload["diagnostics"] = diagnostics
    except Exception:  # noqa: BLE001
        pass
    return result


def make_controlled_queries_for_unit_ids(
    store: VectorStore,
    *,
    entity_unit_ids: list[str] | None = None,
    assertion_unit_ids: list[str] | None = None,
    weight: float = 0.9,
) -> dict[str, list[float]]:
    """Helper for demos/tests: build query vectors that rank given units highly."""
    from supply_chain_kg.semantic.controlled import unit_vector

    out: dict[str, list[float]] = {}
    if entity_unit_ids:
        base = controlled_vector_from_text("demo-entity-query", dimensions=store.entities.dimensions)
        targets = [unit_vector(store, uid) for uid in entity_unit_ids]
        out["entities"] = boost_query_toward_units(base, targets, weight=weight)
    if assertion_unit_ids:
        base = controlled_vector_from_text(
            "demo-assertion-query", dimensions=store.assertions.dimensions
        )
        targets = [unit_vector(store, uid) for uid in assertion_unit_ids]
        out["assertions"] = boost_query_toward_units(base, targets, weight=weight)
    return out
