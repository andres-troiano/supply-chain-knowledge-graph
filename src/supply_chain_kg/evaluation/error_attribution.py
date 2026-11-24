"""Attribute E3 vs E4 facility decision differences without conflating causes.

Distinguishes:
- acceptance_policy: identical scores/margins; only thresholds differ
- ranking_or_score: top candidate score or ranking changed
- supplier_context_score_change: relational blend changed the score
"""

from __future__ import annotations

from typing import Any


def _scores_equal(a: float | None, b: float | None, eps: float = 1e-12) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(a - b) < eps


def attribute_facility_delta(
    e3: dict[str, Any],
    e4: dict[str, Any],
    *,
    true_id: str | None,
    e3_min_margin: float,
    e4_min_margin: float,
) -> dict[str, Any]:
    """Classify a facility decision difference between E3 and E4 pipelines."""
    e3_ok = e3.get("accepted_canonical_id") == true_id and true_id is not None
    e4_ok = e4.get("accepted_canonical_id") == true_id and true_id is not None
    score_same = _scores_equal(e3.get("top_candidate_score"), e4.get("top_candidate_score"))
    margin_same = _scores_equal(e3.get("score_margin"), e4.get("score_margin"))
    top_same = e3.get("top_candidate_id") == e4.get("top_candidate_id")

    if score_same and margin_same and top_same:
        cause = "acceptance_policy"
    elif not score_same:
        cause = "supplier_context_score_change"
    else:
        cause = "ranking_or_status_without_score_change"

    if e4_ok and not e3_ok:
        outcome = "context_or_policy_improved_correct_accept"
        if cause == "supplier_context_score_change":
            outcome = "context_improved_correct_accept"
        elif cause == "acceptance_policy":
            outcome = "policy_only_changed_accept"  # unexpected if E4 stricter
    elif e3_ok and not e4_ok:
        if cause == "acceptance_policy":
            outcome = "policy_only_lost_correct_accept"
        elif cause == "supplier_context_score_change":
            outcome = "context_degraded_correct_accept"
        else:
            outcome = "other_lost_correct_accept"
    else:
        outcome = "both_incorrect_or_status_only"

    return {
        "source_key": (
            e4["source_system"],
            e4["entity_type"],
            e4["source_record_id"],
        ),
        "true": true_id,
        "e3_accepted": e3.get("accepted_canonical_id"),
        "e4_accepted": e4.get("accepted_canonical_id"),
        "e3_status": e3["decision_status"],
        "e4_status": e4["decision_status"],
        "e3_top_score": e3.get("top_candidate_score"),
        "e4_top_score": e4.get("top_candidate_score"),
        "e3_margin": e3.get("score_margin"),
        "e4_margin": e4.get("score_margin"),
        "e3_min_margin": e3_min_margin,
        "e4_min_margin": e4_min_margin,
        "scores_identical": score_same,
        "margins_identical": margin_same,
        "attribution": cause,
        "outcome": outcome,
        # Deprecated coarse labels retained only as derived, never as primary
        "legacy_effect_label": (
            "helped"
            if e4_ok and not e3_ok
            else ("hurt" if e3_ok and not e4_ok else "unchanged_correctness")
        ),
    }
