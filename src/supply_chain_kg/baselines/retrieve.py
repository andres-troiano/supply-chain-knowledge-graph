"""Shared A/B retrieval: exact-ID lexical boost + exact cosine top-k."""

from __future__ import annotations

import re
from typing import Any

from supply_chain_kg.semantic.models import ScoredCandidate
from supply_chain_kg.semantic.vectors import VectorCollection

_ID_RE = re.compile(
    r"\b(?:[A-Z]{1,6}-[A-Z0-9]+|[A-Z]{3,5}\d{3}|[A-Z]{1,4}\d{2,}[A-Z0-9\-:]*)\b"
)


def extract_query_ids(question: str) -> list[str]:
    found = _ID_RE.findall(question)
    # Preserve order, unique
    out: list[str] = []
    seen: set[str] = set()
    for tok in found:
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def lexical_id_hits(collection: VectorCollection, question: str) -> list[ScoredCandidate]:
    ids = extract_query_ids(question)
    if not ids:
        return []
    hits: list[ScoredCandidate] = []
    seen: set[str] = set()
    for uid in collection.unit_ids:
        unit = collection.units_by_id[uid]
        meta_ids = [str(x) for x in (unit.metadata.get("source_ids") or [])]
        hay = unit.embedding_text + " " + " ".join(meta_ids) + " " + uid
        matched = [tok for tok in ids if tok in hay]
        if not matched:
            continue
        if uid in seen:
            continue
        seen.add(uid)
        hits.append(
            ScoredCandidate(
                unit_id=uid,
                collection=collection.name,
                score=1.0,
                rank=len(hits) + 1,
                embedding_text=unit.embedding_text,
                metadata={**unit.metadata, "lexical_matched_ids": matched},
            )
        )
    return hits


def retrieve_units(
    collection: VectorCollection,
    *,
    question: str,
    query_vector: list[float],
    top_k: int,
    lexical_exact_id_boost: bool,
) -> tuple[list[ScoredCandidate], dict[str, Any]]:
    lexical = lexical_id_hits(collection, question) if lexical_exact_id_boost else []
    vector_hits = collection.search(query_vector, top_k=max(top_k, 1))
    merged: list[ScoredCandidate] = []
    seen: set[str] = set()
    for hit in lexical + vector_hits:
        if hit.unit_id in seen:
            continue
        seen.add(hit.unit_id)
        merged.append(
            ScoredCandidate(
                unit_id=hit.unit_id,
                collection=hit.collection,
                score=hit.score,
                rank=len(merged) + 1,
                embedding_text=hit.embedding_text,
                metadata=dict(hit.metadata or {}),
            )
        )
        if len(merged) >= top_k:
            break
    diagnostics = {
        "query_ids": extract_query_ids(question),
        "n_lexical": len(lexical),
        "n_vector": len(vector_hits),
        "n_merged": len(merged),
        "lexical_exact_id_boost": lexical_exact_id_boost,
        "top_k": top_k,
    }
    return merged, diagnostics
