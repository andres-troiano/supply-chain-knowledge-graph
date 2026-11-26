"""Candidate retrieval: exact cosine + optional lexical baseline over index texts."""

from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

from supply_chain_kg.semantic.models import IndexCollection, ScoredCandidate
from supply_chain_kg.semantic.vectors import VectorStore

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_/]*")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def retrieve_vector_candidates(
    store: VectorStore,
    *,
    entity_query: list[float] | None,
    assertion_query: list[float] | None,
    top_k_entities: int = 8,
    top_k_assertions: int = 8,
    entity_filters: dict[str, Any] | None = None,
    assertion_filters: dict[str, Any] | None = None,
) -> dict[str, list[ScoredCandidate]]:
    """Exact cosine per collection. Scores are not merged across collections."""
    out: dict[str, list[ScoredCandidate]] = {
        IndexCollection.ENTITIES.value: [],
        IndexCollection.ASSERTIONS.value: [],
    }
    if entity_query is not None:
        out[IndexCollection.ENTITIES.value] = store.search_entities(
            entity_query, top_k=top_k_entities, metadata_filter=entity_filters
        )
    if assertion_query is not None:
        out[IndexCollection.ASSERTIONS.value] = store.search_assertions(
            assertion_query, top_k=top_k_assertions, metadata_filter=assertion_filters
        )
    return out


def retrieve_lexical_baseline(
    store: VectorStore,
    query_text: str,
    *,
    top_k_entities: int = 8,
    top_k_assertions: int = 8,
    entity_filters: dict[str, Any] | None = None,
    assertion_filters: dict[str, Any] | None = None,
) -> dict[str, list[ScoredCandidate]]:
    """Simple lexical baseline over the same index texts (not a complex search framework)."""
    q = _norm(query_text or "")
    tokens = [t for t in _TOKEN_RE.findall(query_text or "") if len(t) >= 3]

    def _score_unit(text: str, meta: dict[str, Any]) -> float:
        t = _norm(text)
        if not t or not q:
            return 0.0
        if q in t or t in q:
            return 95.0
        best = 0.0
        for tok in tokens:
            best = max(best, float(fuzz.partial_ratio(_norm(tok), t)))
        # Also compare against name/canonical fields when present
        for key in ("name", "canonical_name"):
            surface = meta.get(key)
            if surface:
                best = max(best, float(fuzz.token_sort_ratio(q, _norm(str(surface)))))
        return best

    def _rank(collection: IndexCollection, top_k: int, filters: dict[str, Any] | None) -> list[ScoredCandidate]:
        coll = store.entities if collection is IndexCollection.ENTITIES else store.assertions
        scored: list[tuple[float, str]] = []
        for uid in coll.unit_ids:
            unit = coll.units_by_id[uid]
            meta = unit.metadata
            if filters and not all(meta.get(k) == v for k, v in filters.items()):
                continue
            scored.append((_score_unit(unit.embedding_text, meta), uid))
        scored.sort(key=lambda x: (-x[0], x[1]))
        out: list[ScoredCandidate] = []
        for rank, (score, uid) in enumerate(scored[: max(0, top_k)], start=1):
            if score <= 0:
                continue
            unit = coll.units_by_id[uid]
            out.append(
                ScoredCandidate(
                    unit_id=uid,
                    collection=collection,
                    score=score / 100.0,  # keep on ~[0,1] scale for display; not calibrated
                    rank=rank,
                    embedding_text=unit.embedding_text,
                    metadata=dict(unit.metadata),
                    selection_reason="lexical_baseline",
                )
            )
        return out

    return {
        IndexCollection.ENTITIES.value: _rank(
            IndexCollection.ENTITIES, top_k_entities, entity_filters
        ),
        IndexCollection.ASSERTIONS.value: _rank(
            IndexCollection.ASSERTIONS, top_k_assertions, assertion_filters
        ),
    }
