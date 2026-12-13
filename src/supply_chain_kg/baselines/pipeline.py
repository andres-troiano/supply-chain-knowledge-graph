"""Shared A/B RAG pipeline: embed query, retrieve, assemble, generate, persist."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from supply_chain_kg.baselines.assemble import assemble_from_text_hits
from supply_chain_kg.baselines.config import BaselineConfig
from supply_chain_kg.baselines.generate import generate_rag_answer
from supply_chain_kg.baselines.index import load_collection
from supply_chain_kg.baselines.outcome import SystemOutcome
from supply_chain_kg.baselines.retrieve import retrieve_units
from supply_chain_kg.config import portable_repo_path
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.semantic.embeddings import EmbeddingClient


def embed_query(question: str, config: BaselineConfig) -> tuple[list[float], dict[str, Any]]:
    client = EmbeddingClient(
        model=config.embedding_model,
        dimensions=config.embedding_dimensions,
        representation_version=config.representation_version,
        cache=config.cache,
        ledger=config.ledger,
        limits=config.limits,
        allow_paid_api=config.allow_paid_api,
        component_id="M62RAG",
        batch_size=8,
    )
    vectors, diag = client.embed_texts([question], document_ids=["query"], purpose="query")
    return vectors[0], diag


def answer_question(
    *,
    question_id: str,
    question_text: str,
    system_id: str,
    index_dir: Path,
    config: BaselineConfig,
) -> SystemOutcome:
    t0 = time.perf_counter()
    collection, _meta = load_collection(index_dir)
    qvec, embed_diag = embed_query(question_text, config)
    hits, retrieve_diag = retrieve_units(
        collection,
        question=question_text,
        query_vector=qvec,
        top_k=config.top_k,
        lexical_exact_id_boost=config.lexical_exact_id_boost,
    )
    assembled, registry, assemble_diag = assemble_from_text_hits(
        question=question_text,
        system_id=system_id,
        collection=collection,
        hits=hits,
        max_context_tokens=config.max_context_tokens,
    )
    gen, gen_diag = generate_rag_answer(
        question_text, assembled, registry, config=config
    )
    # Final answer is the generated text; no computed-count injection.
    final_text = gen.answer or ""
    latency = (time.perf_counter() - t0) * 1000
    cost = float(embed_diag.get("cost_usd") or 0.0) + float(gen_diag.get("cost_usd") or 0.0)
    return SystemOutcome(
        question_id=question_id,
        system_id=system_id,
        question_text=question_text,
        retrieval={
            "hits": [
                {"unit_id": h.unit_id, "score": h.score, "rank": h.rank, "metadata": h.metadata}
                for h in hits
            ],
            "diagnostics": retrieve_diag,
            "embed": embed_diag,
        },
        context={
            "assembled": assembled.to_dict(),
            "registry": registry.to_dict(),
            "diagnostics": assemble_diag,
        },
        raw_generation=gen.to_dict(),
        final_answer_text=final_text,
        final_status=str(getattr(gen.status, "value", gen.status)),
        references=list(gen.references or []),
        qualifications=list(assembled.mandatory_qualifications or []),
        cost_usd=cost,
        latency_ms=round(latency, 3),
        artifacts={"index_dir": portable_repo_path(index_dir)},
        notes=[
            "No graph retrieval fallback.",
            "No authoritative computed-result injection.",
            "Raw generation preserved separately from final_answer_text.",
        ],
    )
