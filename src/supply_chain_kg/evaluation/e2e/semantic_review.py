"""Deterministic semantic-evidence review sample export (owner review)."""

from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

from supply_chain_kg.knowledge_construction.models import ConstructionRunResult
from supply_chain_kg.knowledge_extraction.corpus import partition_root
from supply_chain_kg.knowledge_extraction.models import Document


DEFAULT_SEED = 3401


def _stable_rng(seed: int, partition: str) -> random.Random:
    material = f"{seed}:{partition}".encode()
    digest = hashlib.sha256(material).hexdigest()
    return random.Random(int(digest[:16], 16))


def export_review_sample(
    run: ConstructionRunResult,
    partition: str,
    *,
    documents: list[Document],
    root: Path | None = None,
    seed: int = DEFAULT_SEED,
    domain_admitted_edges: list[tuple[str, str, str]] | None = None,
) -> dict[str, Any]:
    """Export a stratified owner-reviewable sample; does not claim human validation."""
    rng = _stable_rng(seed, partition)
    docs_by_id = {d.document_id: d for d in documents}

    promoted = [c for c in run.candidates if c.materialization_status == "accepted"]
    rejected = [
        c
        for c in run.candidates
        if c.promotion is not None and not c.promotion.eligible_for_materialization
    ]

    def _pick(pool: list, n: int) -> list:
        if not pool:
            return []
        idxs = list(range(len(pool)))
        rng.shuffle(idxs)
        return [pool[i] for i in idxs[: min(n, len(pool))]]

    sample_promoted = _pick(promoted, 6)
    sample_rejected = _pick(rejected, 4)

    claims = []
    for tag, cands in (("random_promoted_x2", sample_promoted), ("rejected_assertion", sample_rejected)):
        for c in cands:
            doc = docs_by_id.get(c.document_id)
            quotes = []
            if doc is not None:
                for ev in c.evidence_refs or []:
                    q = ev.get("quote") if isinstance(ev, dict) else getattr(ev, "quote", None)
                    if q:
                        quotes.append(q)
            claims.append(
                {
                    "stratum": tag,
                    "document_id": c.document_id,
                    "assertion_id": c.assertion_id,
                    "predicate": c.predicate.value,
                    "subject": c.subject.canonical_id,
                    "object": c.object.canonical_id,
                    "evidence_quotations": quotes,
                    "disposition": c.promotion.primary_disposition.value if c.promotion else None,
                    "reason_codes": list(c.promotion.reason_codes) if c.promotion else [],
                    "review_labels_suggested": [
                        "supported",
                        "partially_supported",
                        "unsupported",
                        "uncertain",
                        "possible_annotation_issue",
                    ],
                    "human_label": None,
                    "ai_assisted_inspection": None,
                }
            )

    for edge in (domain_admitted_edges or [])[:4]:
        claims.append(
            {
                "stratum": "domain_counterfactual_admitted",
                "edge": list(edge),
                "review_labels_suggested": [
                    "supported",
                    "partially_supported",
                    "unsupported",
                    "uncertain",
                    "possible_annotation_issue",
                ],
                "human_label": None,
                "note": "Fact admitted only under analytical attribute optionality",
            }
        )

    return {
        "partition": partition,
        "seed": seed,
        "sampling_procedure": {
            "random_promoted_x2": 6,
            "rejected_assertions": 4,
            "domain_counterfactual_admitted": 4,
            "note": "Targeted diagnostic examples (incorrect promotions) added post-metrics in Phase B",
        },
        "n_claims": len(claims),
        "claims": claims,
        "human_validation_completed": False,
        "disclaimer": (
            "This artifact prepares an owner review sample. "
            "It does not constitute independent human validation."
        ),
    }
