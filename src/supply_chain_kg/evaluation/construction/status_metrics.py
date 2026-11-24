"""Aligned incident-status accuracy metrics for M3.3 diagnostics.

Equality treats absent gold and absent normalized prediction as a match.
Canonicalization that abstains on unsupported raw labels is intentional;
raw reporting/occurrence verbs must not be forced to ``open``.
"""

from __future__ import annotations

from typing import Any

from supply_chain_kg.knowledge_construction.status_normalize import (
    INCIDENT_STATUS_NORMALIZATION_VERSION,
    normalize_incident_status,
)
from supply_chain_kg.knowledge_extraction.models import ExtractedIncident


def gold_status_has_attribute_evidence(event: ExtractedIncident) -> bool:
    ae = event.attribute_evidence
    if ae is None:
        return False
    spans = ae.reported_status or []
    return len(spans) > 0


def aligned_status_row(
    *,
    gold_status: str | None,
    pred_raw: str | None,
    gold_has_status_evidence: bool,
) -> dict[str, Any]:
    """One aligned event pair with raw/normalized comparisons."""
    norm = normalize_incident_status(pred_raw)
    raw_eq = pred_raw == gold_status
    norm_eq = norm.normalized == gold_status
    return {
        "gold_status": gold_status,
        "pred_raw": pred_raw,
        "pred_normalized": norm.normalized,
        "normalization_status": norm.status,
        "gold_has_status_evidence": gold_has_status_evidence,
        "raw_correct": raw_eq,
        "normalized_correct": norm_eq,
        "correct_absent_match": gold_status is None and norm.normalized is None,
        "unsupported_or_incompatible_raw": norm.status
        in {"abstain_ambiguous", "abstain_unsupported", "missing"},
    }


def summarize_aligned_status_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate status metrics from :func:`aligned_status_row` outputs."""
    n = len(rows)
    raw_ok = sum(1 for r in rows if r["raw_correct"])
    norm_ok = sum(1 for r in rows if r["normalized_correct"])
    nonnull_gold = [r for r in rows if r["gold_status"] is not None]
    evidence_gold = [r for r in rows if r["gold_has_status_evidence"]]
    null_gold = [r for r in rows if r["gold_status"] is None]
    canonical_norm = [r for r in rows if r["normalization_status"] == "canonical"]
    correct_abstentions = sum(1 for r in null_gold if r["pred_normalized"] is None)
    unsupported_raw = sum(1 for r in rows if r["unsupported_or_incompatible_raw"])

    def _rate(num: int, den: int) -> float | None:
        return None if den == 0 else num / den

    return {
        "status_normalization_version": INCIDENT_STATUS_NORMALIZATION_VERSION,
        "aligned_events": n,
        "raw_correct": raw_ok,
        "raw_accuracy": _rate(raw_ok, n),
        "normalized_correct_including_absent": norm_ok,
        "normalized_accuracy_including_absent": _rate(norm_ok, n),
        "nonnull_gold_count": len(nonnull_gold),
        "normalized_correct_on_nonnull_gold": sum(
            1 for r in nonnull_gold if r["normalized_correct"]
        ),
        "normalized_accuracy_on_nonnull_gold": _rate(
            sum(1 for r in nonnull_gold if r["normalized_correct"]),
            len(nonnull_gold),
        ),
        "evidence_supported_gold_count": len(evidence_gold),
        "normalized_correct_on_evidence_supported_gold": sum(
            1 for r in evidence_gold if r["normalized_correct"]
        ),
        "normalized_accuracy_on_evidence_supported_gold": _rate(
            sum(1 for r in evidence_gold if r["normalized_correct"]),
            len(evidence_gold),
        ),
        "normalization_coverage_canonical": len(canonical_norm),
        "normalization_coverage_rate": _rate(len(canonical_norm), n),
        "correct_abstentions_on_null_gold": correct_abstentions,
        # Aligned-pair denominators (preferred for accuracy).
        "aligned_null_gold_count": len(null_gold),
        "null_gold_count": len(null_gold),  # alias retained for compatibility
        "unsupported_or_incompatible_raw_count": unsupported_raw,
        "denominator_labels": {
            "aligned_events": "Event pairs after frozen event alignment (accuracy denominator).",
            "aligned_null_gold_count": (
                "Aligned gold events whose gold_status is null "
                "(subset of aligned_events)."
            ),
            "all_gold_status_distribution": (
                "If reported elsewhere as gold_distribution, that counts ALL gold "
                "events in the partition/document set — not only aligned pairs. "
                "Do not treat all-gold null counts as the accuracy denominator."
            ),
        },
        "note": (
            "Normalized accuracy including absent counts gold=null with "
            "normalized=null as correct on ALIGNED pairs only. "
            "Non-null gold values are not assumed to be explicitly "
            "evidence-supported; use evidence_supported_* when "
            "attribute_evidence.reported_status is present. "
            "Do not confuse all-gold status distributions with aligned null-gold counts."
        ),
    }
