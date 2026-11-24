"""Explicit resolution decision policy for entity linking.

Decision states: accepted, ambiguous, unresolved.
Ties are never broken by row order; equal top scores are ambiguous.
"""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    CandidateScore,
    DecisionStatus,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    ResolutionDecision,
)


def rank_candidates(scores: list[CandidateScore]) -> list[CandidateScore]:
    """Deterministic ranking: score desc, then canonical_id asc."""
    return sorted(scores, key=lambda c: (-c.score, c.canonical_id))


def decide(
    record: MatchingRecord,
    ranked: list[CandidateScore],
    *,
    method: MatchingMethod,
    configuration: MatchingConfiguration,
    exact_mode: bool = False,
) -> ResolutionDecision:
    """Apply acceptance policy to a ranked candidate list."""
    base = dict(
        source_system=record.source_system,
        source_record_id=record.source_record_id,
        entity_type=record.entity_type,
        matching_method=method,
        matching_configuration_id=configuration.configuration_id,
    )

    if not ranked:
        return ResolutionDecision(
            **base,
            decision_status=DecisionStatus.UNRESOLVED,
            decision_reason="no_candidates",
        )

    top = ranked[0]
    second = ranked[1] if len(ranked) > 1 else None
    margin = None if second is None else top.score - second.score
    feature_scores = dict(top.features)

    common = dict(
        **base,
        top_candidate_id=top.canonical_id,
        top_candidate_score=top.score,
        second_candidate_id=None if second is None else second.canonical_id,
        second_candidate_score=None if second is None else second.score,
        score_margin=margin,
        feature_scores=feature_scores,
    )

    if exact_mode:
        exact_hits = [c for c in ranked if c.score >= 1.0 - 1e-12]
        if len(exact_hits) == 1:
            return ResolutionDecision(
                **common,
                decision_status=DecisionStatus.ACCEPTED,
                accepted_canonical_id=exact_hits[0].canonical_id,
                decision_reason="exact_unique_match",
            )
        if len(exact_hits) > 1:
            return ResolutionDecision(
                **common,
                decision_status=DecisionStatus.AMBIGUOUS,
                decision_reason=f"exact_ambiguous_{len(exact_hits)}_matches",
            )
        return ResolutionDecision(
            **common,
            decision_status=DecisionStatus.UNRESOLVED,
            decision_reason="no_exact_match",
        )

    # Approximate methods
    if second is not None and abs(top.score - second.score) < 1e-12:
        return ResolutionDecision(
            **common,
            decision_status=DecisionStatus.AMBIGUOUS,
            decision_reason="tied_top_scores",
        )

    evidence_count = int(feature_scores.get("_evidence_count", len(feature_scores)))
    if evidence_count < configuration.min_evidence_features:
        return ResolutionDecision(
            **common,
            decision_status=DecisionStatus.UNRESOLVED,
            decision_reason=f"insufficient_evidence_{evidence_count}",
        )

    if top.score < configuration.min_score:
        return ResolutionDecision(
            **common,
            decision_status=DecisionStatus.UNRESOLVED,
            decision_reason="below_min_score",
        )

    if second is not None and margin is not None and margin < configuration.min_margin:
        return ResolutionDecision(
            **common,
            decision_status=DecisionStatus.AMBIGUOUS,
            decision_reason="insufficient_margin",
        )

    return ResolutionDecision(
        **common,
        decision_status=DecisionStatus.ACCEPTED,
        accepted_canonical_id=top.canonical_id,
        decision_reason="accepted_by_threshold_and_margin",
    )
