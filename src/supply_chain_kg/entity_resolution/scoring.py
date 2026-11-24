"""Attribute-level similarity functions for entity matching.

Scores are ranking / acceptance signals in [0, 1], not calibrated probabilities.
Missing attributes yield ``None`` and are excluded from weighted combinations
rather than treated as contradictions.
"""

from __future__ import annotations

from rapidfuzz import fuzz

from supply_chain_kg.entity_resolution.models import MasterCandidate, MatchingRecord
from supply_chain_kg.entity_resolution.normalization import (
    normalize_country,
    normalize_name,
    normalize_optional,
    normalize_postal_code,
)

SIMILARITY_FUNCTIONS = {
    "ratio": fuzz.ratio,
    "partial_ratio": fuzz.partial_ratio,
    "token_sort_ratio": fuzz.token_sort_ratio,
    "token_set_ratio": fuzz.token_set_ratio,
    "WRatio": fuzz.WRatio,
}


def string_similarity(
    left: str | None,
    right: str | None,
    *,
    function_name: str = "token_sort_ratio",
) -> float | None:
    """Return similarity in [0, 1], or None if either value is missing."""
    if left is None or right is None:
        return None
    if left == "" or right == "":
        return None
    fn = SIMILARITY_FUNCTIONS.get(function_name)
    if fn is None:
        raise ValueError(f"Unknown similarity function: {function_name}")
    return float(fn(left, right)) / 100.0


def exact_normalized_equal(left: str | None, right: str | None) -> bool | None:
    if left is None or right is None:
        return None
    return left == right


def country_agreement(left: str | None, right: str | None) -> float | None:
    a = normalize_country(left)
    b = normalize_country(right)
    if a is None or b is None:
        return None
    return 1.0 if a == b else 0.0


def postal_agreement(left: str | None, right: str | None) -> float | None:
    a = normalize_postal_code(left)
    b = normalize_postal_code(right)
    if a is None or b is None:
        return None
    return 1.0 if a == b else 0.0


def name_feature(
    record: MatchingRecord,
    candidate: MasterCandidate,
    *,
    function_name: str = "token_sort_ratio",
    expand_abbreviations: bool = True,
) -> float | None:
    left = normalize_name(record.name, expand_abbreviations=expand_abbreviations)
    right = normalize_name(candidate.name, expand_abbreviations=expand_abbreviations)
    return string_similarity(left, right, function_name=function_name)


def city_feature(
    record: MatchingRecord,
    candidate: MasterCandidate,
    *,
    function_name: str = "token_sort_ratio",
) -> float | None:
    left = normalize_optional(record.city)
    right = normalize_optional(candidate.city)
    return string_similarity(left, right, function_name=function_name)


def address_feature(
    record: MatchingRecord,
    candidate: MasterCandidate,
    *,
    function_name: str = "token_set_ratio",
) -> float | None:
    left = normalize_optional(record.address)
    right = normalize_optional(candidate.address)
    return string_similarity(left, right, function_name=function_name)


def compute_attribute_features(
    record: MatchingRecord,
    candidate: MasterCandidate,
    *,
    similarity_function: str = "token_sort_ratio",
) -> dict[str, float | None]:
    """Compute available attribute similarities (None = missing)."""
    country_left = record.country
    country_right = candidate.registration_country or candidate.country
    return {
        "name": name_feature(record, candidate, function_name=similarity_function),
        "city": city_feature(record, candidate, function_name=similarity_function),
        "country": country_agreement(country_left, country_right),
        "address": address_feature(record, candidate),
        "postal_code": postal_agreement(record.postal_code, candidate.postal_code),
    }


DEFAULT_SUPPLIER_WEIGHTS: dict[str, float] = {
    "name": 0.70,
    "country": 0.30,
}

DEFAULT_FACILITY_WEIGHTS: dict[str, float] = {
    "name": 0.45,
    "city": 0.25,
    "country": 0.15,
    "address": 0.10,
    "postal_code": 0.05,
}


def weighted_score(
    features: dict[str, float | None],
    weights: dict[str, float],
    *,
    contradiction_penalty: float = 0.15,
) -> tuple[float, dict[str, float], int]:
    """Combine available features into a score.

    Missing features are skipped (not treated as contradictions). Present
    contradictory signals (score == 0 for agreement features country/postal)
    reduce the combined score via a penalty proportional to their weight.

    Returns (score, available_feature_scores, evidence_count).
    When no features are available, score is 0.0 with evidence_count 0.
    """
    available: dict[str, float] = {}
    weighted_sum = 0.0
    weight_total = 0.0
    penalty = 0.0

    for name, weight in weights.items():
        if weight <= 0:
            continue
        value = features.get(name)
        if value is None:
            continue
        available[name] = value
        weighted_sum += weight * value
        weight_total += weight
        if name in {"country", "postal_code"} and value == 0.0:
            penalty += contradiction_penalty * weight

    if weight_total <= 0:
        return 0.0, available, 0

    # Renormalize over available attributes so missing data does not inflate
    # scores from a weak subset beyond the evidence they provide. We still
    # scale down slightly when evidence is sparse via evidence_factor.
    raw = weighted_sum / weight_total
    evidence_count = len(available)
    # Soft evidence factor: with only 1 feature, cap influence; with 3+, full.
    evidence_factor = min(1.0, 0.55 + 0.15 * evidence_count)
    score = max(0.0, min(1.0, (raw - penalty) * evidence_factor))
    return score, available, evidence_count
