"""Set comparison metrics with explicit empty-set handling."""

from __future__ import annotations

from typing import Any


def compare_sets(expected: set[Any], observed: set[Any]) -> dict[str, Any]:
    missing = sorted(expected - observed, key=str)
    unexpected = sorted(observed - expected, key=str)
    tp = len(expected & observed)
    fp = len(unexpected)
    fn = len(missing)
    precision = None if (tp + fp) == 0 else tp / (tp + fp)
    recall = None if (tp + fn) == 0 else tp / (tp + fn)
    return {
        "expected": len(expected),
        "observed": len(observed),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "precision_defined": precision is not None,
        "recall_defined": recall is not None,
        "precision_denominator": "true_positives + false_positives",
        "recall_denominator": "true_positives + false_negatives",
        "exact_set_equality": fp == 0 and fn == 0,
        "missing": missing,
        "unexpected": unexpected,
    }
