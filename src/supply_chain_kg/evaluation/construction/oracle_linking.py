"""Evaluation-only oracle identity helpers for X0/X3/X4.

Must not be imported by ordinary runtime construction paths.
"""

from __future__ import annotations

from pathlib import Path

from supply_chain_kg.evaluation.document_corpus.annotations import IdentityStatus
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.knowledge_construction.models import ResolutionStatus
from supply_chain_kg.knowledge_extraction.corpus import partition_root


def load_oracle_identities(
    partition: str,
    document_id: str,
    *,
    root: Path | None = None,
) -> dict[str, tuple[str | None, ResolutionStatus]]:
    """Return mention_id → (canonical_id|None, status).

    Preserves abstention: ambiguous/no_match do not expose underlying_identity.
    """
    path = partition_root(partition, root) / "annotations" / f"{document_id}.json"
    bundle = load_annotation_bundle(path)
    out: dict[str, tuple[str | None, ResolutionStatus]] = {}
    for row in bundle.identities:
        if row.identity_status == IdentityStatus.MATCH and row.canonical_id:
            out[row.mention_id] = (row.canonical_id, ResolutionStatus.ORACLE)
        elif row.identity_status == IdentityStatus.AMBIGUOUS:
            out[row.mention_id] = (None, ResolutionStatus.AMBIGUOUS)
        else:
            out[row.mention_id] = (None, ResolutionStatus.UNRESOLVED)
    return out


def oracle_identity_fn_for_partition(partition: str, *, root: Path | None = None):
    def _fn(document_id: str) -> dict[str, tuple[str, ResolutionStatus]]:
        raw = load_oracle_identities(partition, document_id, root=root)
        # Filter to accepted oracle only for EndpointResolution.canonical_id typing;
        # ambiguous/unresolved still returned with None id via cast in candidates.
        return raw  # type: ignore[return-value]

    return _fn
