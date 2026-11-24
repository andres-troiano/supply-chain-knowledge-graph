"""Incident-type normalization diagnostic (no taxonomy extension)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.extraction.alignment import align_events
from supply_chain_kg.knowledge_construction.models import ConstructionRunResult
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, partition_root
from supply_chain_kg.knowledge_extraction.incident_type_normalize import normalize_incident_type
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult


def incident_taxonomy_diagnostic(
    extraction_by_doc: dict[str, ExtractionResult],
    run: ConstructionRunResult | None,
    partition: str,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    root = root or DOCUMENTS_ROOT
    raw_types: Counter = Counter()
    norm_types: Counter = Counter()
    abstentions = 0
    accepted_maps: Counter = Counter()
    aligned_missing_norm = 0
    blocked_solely_by_type = 0
    concurrent_type_blockers = 0

    for did, result in extraction_by_doc.items():
        if result.grounded is None:
            continue
        gold = load_annotation_bundle(
            partition_root(partition, root) / "annotations" / f"{did}.json"
        ).extraction
        for ev in result.grounded.events:
            raw = ev.event_type
            raw_types[str(raw)] += 1
            mapped = normalize_incident_type(raw)
            if mapped.normalized is None:
                abstentions += 1
                norm_types["__abstain__"] += 1
            else:
                norm_types[str(mapped.normalized)] += 1
                accepted_maps[f"{raw}->{mapped.normalized}"] += 1
        al = align_events(result.grounded.events, gold.events)
        pred_by = {e.local_event_id: e for e in result.grounded.events}
        for pid, gid in al.pred_to_gold.items():
            pe = pred_by[pid]
            if normalize_incident_type(pe.event_type).normalized is None:
                aligned_missing_norm += 1

    if run is not None:
        for c in run.candidates:
            if c.promotion is None:
                continue
            codes = c.promotion.reason_codes or []
            if "missing_incident_type" in codes:
                concurrent_type_blockers += 1
                others = [
                    x
                    for x in codes
                    if x
                    not in {
                        "missing_incident_type",
                        "eligible_novel_affects",
                        "eligible_novel_produces",
                        "eligible_novel_fact",
                    }
                ]
                if not others:
                    blocked_solely_by_type += 1

    return {
        "partition": partition,
        "raw_predicted_type_distribution": dict(raw_types),
        "normalized_type_distribution": dict(norm_types),
        "accepted_normalization_mappings": dict(accepted_maps),
        "abstentions": abstentions,
        "aligned_events_missing_normalized_type": aligned_missing_norm,
        "facts_blocked_solely_by_type": blocked_solely_by_type,
        "concurrent_type_related_blockers": concurrent_type_blockers,
        "note": "No taxonomy extension; diagnostic only for Architecture Retrospective.",
    }
