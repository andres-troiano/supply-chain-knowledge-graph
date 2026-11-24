"""X4: predicted extraction with alignment-mediated oracle partial linking.

For each predicted mention that aligns to a gold mention under the frozen
mention-alignment policy, assign the gold identity decision (MATCH → oracle id;
AMBIGUOUS/NO_MATCH → abstention). Unmatched predicted mentions retain runtime
E3 linking. Does not restore missing mentions/relations or rewrite incidents.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from supply_chain_kg.evaluation.construction.oracle_linking import load_oracle_identities
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.extraction.alignment import align_mentions
from supply_chain_kg.knowledge_construction.models import ResolutionStatus
from supply_chain_kg.knowledge_extraction.corpus import partition_root
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import Document


def aligned_oracle_identity_fn_for_partition(
    partition: str,
    extraction_by_doc: dict[str, ExtractionResult],
    *,
    root: Path | None = None,
) -> Callable[[str], dict[str, tuple[str | None, ResolutionStatus]]]:
    """Build mention_id → oracle decision map keyed by *predicted* mention ids."""

    cache: dict[str, dict[str, tuple[str | None, ResolutionStatus]]] = {}

    def _fn(document_id: str) -> dict[str, tuple[str | None, ResolutionStatus]]:
        if document_id in cache:
            return cache[document_id]
        result = extraction_by_doc.get(document_id)
        if result is None or result.grounded is None:
            cache[document_id] = {}
            return cache[document_id]

        gold_bundle = load_annotation_bundle(
            partition_root(partition, root) / "annotations" / f"{document_id}.json"
        )
        gold_ids = load_oracle_identities(partition, document_id, root=root)
        alignment = align_mentions(result.grounded.mentions, gold_bundle.extraction.mentions)
        # Prefer relaxed map (superset for evaluation identity intervention); overlay strict.
        pred_to_gold = dict(alignment.pred_to_gold_relaxed)
        for pid, gid in alignment.pred_to_gold_strict.items():
            pred_to_gold.setdefault(pid, gid)

        out: dict[str, tuple[str | None, ResolutionStatus]] = {}
        for pred_id, gold_id in pred_to_gold.items():
            if gold_id in gold_ids:
                out[pred_id] = gold_ids[gold_id]
        cache[document_id] = out
        return out

    return _fn


def build_extraction_cache(
    documents: list[Document],
    extract_fn: Callable[[Document], ExtractionResult],
) -> dict[str, ExtractionResult]:
    return {d.document_id: extract_fn(d) for d in documents}
