"""Optional LLM relevance selection over retrieved candidates (simulated in M5.3a)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from supply_chain_kg.semantic.models import ScoredCandidate, SelectionMode


class ProviderRelevanceSelection(BaseModel):
    """Structured relevance output. Identities must come from the supplied set."""

    status: Literal[
        "selected",
        "ambiguous",
        "no_relevant_candidate",
    ] = "selected"
    relevant_unit_ids: list[str] = Field(default_factory=list)
    ambiguous_unit_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def apply_similarity_only(
    candidates_by_collection: dict[str, list[ScoredCandidate]],
) -> dict[str, Any]:
    """Mark all retrieved candidates as similarity-selected (not verified relevant)."""
    selected: list[ScoredCandidate] = []
    for coll, items in candidates_by_collection.items():
        for c in items:
            c.selected = True
            c.selection_reason = "similarity_only"
            selected.append(c)
    return {
        "mode": SelectionMode.SIMILARITY_ONLY.value,
        "status": "similarity_selected",
        "selected": selected,
        "notes": [
            "Candidates selected by exact cosine similarity only.",
            "Similarity does not establish independent semantic relevance.",
            "Scores are not calibrated probabilities.",
        ],
    }


def apply_relevance_selection(
    candidates_by_collection: dict[str, list[ScoredCandidate]],
    *,
    payload: dict[str, Any] | ProviderRelevanceSelection,
) -> dict[str, Any]:
    """Select relevant candidates from the supplied set; reject invented IDs."""
    if isinstance(payload, ProviderRelevanceSelection):
        data = payload.model_dump()
    else:
        data = ProviderRelevanceSelection.model_validate(payload).model_dump()

    allowed: dict[str, ScoredCandidate] = {}
    for items in candidates_by_collection.values():
        for c in items:
            allowed[c.unit_id] = c

    invented: list[str] = []
    selected_ids: list[str] = []
    for uid in data.get("relevant_unit_ids") or []:
        if uid not in allowed:
            invented.append(uid)
        else:
            selected_ids.append(uid)
    ambiguous_ids: list[str] = []
    for uid in data.get("ambiguous_unit_ids") or []:
        if uid not in allowed:
            invented.append(uid)
        else:
            ambiguous_ids.append(uid)

    status = data.get("status") or "selected"
    if invented:
        status = "rejected_invented_identities"
    elif status == "selected" and not selected_ids and not ambiguous_ids:
        status = "no_relevant_candidate"

    selected: list[ScoredCandidate] = []
    for uid in selected_ids:
        c = allowed[uid]
        c.selected = True
        c.selection_reason = "llm_relevance_selected"
        selected.append(c)
    ambiguous: list[ScoredCandidate] = []
    for uid in ambiguous_ids:
        c = allowed[uid]
        c.selected = False
        c.selection_reason = "llm_relevance_ambiguous"
        ambiguous.append(c)

    # Mark non-selected retrieved candidates
    selected_set = set(selected_ids) | set(ambiguous_ids)
    for c in allowed.values():
        if c.unit_id not in selected_set and c.selected is None:
            c.selected = False
            c.selection_reason = "llm_relevance_not_selected"

    return {
        "mode": SelectionMode.LLM_RELEVANCE.value,
        "status": status,
        "selected": selected,
        "ambiguous": ambiguous,
        "invented_rejected": invented,
        "notes": list(data.get("notes") or [])
        + [
            "Relevance selection cannot modify canonical identities or construction decisions.",
            "Semantic relevance is distinct from epistemic acceptance.",
        ],
    }
