"""Assemble text-hit context for A/B without authoritative computed answers."""

from __future__ import annotations

from typing import Any

from supply_chain_kg.baselines.config import DEFAULT_CONTEXT_TOKENS
from supply_chain_kg.qa.models import (
    AssembledContext,
    ReferenceEntry,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
)
from supply_chain_kg.qa.tokens import estimate_json_tokens, estimate_tokens
from supply_chain_kg.semantic.models import ScoredCandidate
from supply_chain_kg.semantic.vectors import VectorCollection

DOMAIN_QUALIFICATIONS = [
    "Structural exposure does not imply actual production or delivery delays.",
    "Known alternative production does not imply available capacity.",
    "Unknown attribute values are not zero.",
    "Retrieved text is not an exhaustive structured computation.",
    "Non-accepted or conflicting claims must not be treated as accepted facts.",
]


def assemble_from_text_hits(
    *,
    question: str,
    system_id: str,
    collection: VectorCollection,
    hits: list[ScoredCandidate],
    max_context_tokens: int = DEFAULT_CONTEXT_TOKENS,
) -> tuple[AssembledContext, ReferenceRegistry, dict[str, Any]]:
    registry = ReferenceRegistry()
    evidence: list[dict[str, Any]] = []
    omitted = 0
    used_tokens = estimate_tokens(question)
    included_ids: list[str] = []

    for i, hit in enumerate(hits, start=1):
        unit = collection.units_by_id[hit.unit_id]
        ref_id = f"R{i}"
        block = {
            "ref_id": ref_id,
            "unit_id": hit.unit_id,
            "unit_type": unit.metadata.get("unit_type"),
            "score": hit.score,
            "text": unit.embedding_text,
            "epistemic_status": unit.metadata.get("epistemic_status")
            or unit.metadata.get("disposition"),
        }
        trial_tokens = used_tokens + estimate_json_tokens(block)
        if trial_tokens > max_context_tokens and evidence:
            omitted += 1
            continue
        used_tokens = trial_tokens
        included_ids.append(hit.unit_id)
        evidence.append(block)
        registry.entries[ref_id] = ReferenceEntry(
            ref_id=ref_id,
            kind=ReferenceKind.EVIDENCE,
            role=ReferenceRole.RELATED_CONTEXT,
            original_identity=hit.unit_id,
            summary=unit.embedding_text[:240],
            payload=block,
        )

    assembled = AssembledContext(
        strategy=f"rag_{system_id.lower()}",
        question=question,
        computed_results={},  # no fabricated authoritative computations
        supporting_facts=[],
        supporting_paths=[],
        supporting_evidence=evidence,
        alternate_claims=[],
        non_accepted_claims=[
            e for e in evidence if e.get("epistemic_status") in {"non_accepted"}
        ],
        qualifications=list(DOMAIN_QUALIFICATIONS),
        mandatory_qualifications=list(DOMAIN_QUALIFICATIONS),
        truncation={"omitted_hits": omitted, "max_context_tokens": max_context_tokens},
        included_result_ids=[],
        omitted_result_ids=[],
        omitted_units={"hits": omitted},
        budget={
            "estimator": "chars_div_4",
            "used_tokens": used_tokens,
            "max_context_tokens": max_context_tokens,
        },
        answerability={"computed_results_present": False},
        diagnostics={"system_id": system_id, "n_hits_included": len(evidence)},
    )
    diagnostics = {
        "used_tokens": used_tokens,
        "omitted_hits": omitted,
        "n_included": len(evidence),
        "computed_results_empty": assembled.computed_results == {},
        "max_context_tokens": max_context_tokens,
    }
    return assembled, registry, diagnostics
