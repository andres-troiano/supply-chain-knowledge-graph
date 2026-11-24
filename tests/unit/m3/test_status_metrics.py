"""Regression: normalized status accuracy must count absent/absent as correct."""

from __future__ import annotations

from supply_chain_kg.evaluation.construction.status_metrics import (
    aligned_status_row,
    summarize_aligned_status_rows,
)


def test_normalized_accuracy_includes_absent_matches() -> None:
    rows = [
        aligned_status_row(
            gold_status="resolved",
            pred_raw="resolved",
            gold_has_status_evidence=False,
        ),
        aligned_status_row(
            gold_status="resolved",
            pred_raw="resolved",
            gold_has_status_evidence=False,
        ),
        aligned_status_row(
            gold_status=None,
            pred_raw="under review",
            gold_has_status_evidence=False,
        ),
        aligned_status_row(
            gold_status=None,
            pred_raw="under review",
            gold_has_status_evidence=False,
        ),
        # Incorrect abstention against non-null gold
        aligned_status_row(
            gold_status="open",
            pred_raw="reported",
            gold_has_status_evidence=False,
        ),
    ]
    # Two resolved matches + two null/null matches = 4/5 normalized
    summary = summarize_aligned_status_rows(rows)
    assert summary["raw_correct"] == 2
    assert summary["raw_accuracy"] == 0.4
    assert summary["normalized_correct_including_absent"] == 4
    assert summary["normalized_accuracy_including_absent"] == 0.8
    assert summary["nonnull_gold_count"] == 3
    assert summary["normalized_correct_on_nonnull_gold"] == 2
    assert summary["evidence_supported_gold_count"] == 0
    assert summary["correct_abstentions_on_null_gold"] == 2
    assert summary["normalization_coverage_canonical"] == 2


def test_evidence_supported_subset_is_distinct_from_nonnull() -> None:
    rows = [
        aligned_status_row(
            gold_status="open",
            pred_raw="open",
            gold_has_status_evidence=True,
        ),
        aligned_status_row(
            gold_status="open",
            pred_raw="reported",
            gold_has_status_evidence=False,
        ),
    ]
    summary = summarize_aligned_status_rows(rows)
    assert summary["nonnull_gold_count"] == 2
    assert summary["evidence_supported_gold_count"] == 1
    assert summary["normalized_correct_on_evidence_supported_gold"] == 1
    assert summary["normalized_accuracy_on_evidence_supported_gold"] == 1.0
