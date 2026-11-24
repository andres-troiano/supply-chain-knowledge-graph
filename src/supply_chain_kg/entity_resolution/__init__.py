"""Entity linking against an ERP master catalog (M2)."""

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    MatchingMethod,
    ResolutionDecision,
)
from supply_chain_kg.entity_resolution.resolver import (
    ExactMatcher,
    FuzzyMatcher,
    MultiAttributeMatcher,
    RelationshipAwareMatcher,
    resolve_entities,
)

__all__ = [
    "DecisionStatus",
    "EntityType",
    "ExactMatcher",
    "FuzzyMatcher",
    "MatchingMethod",
    "MultiAttributeMatcher",
    "RelationshipAwareMatcher",
    "ResolutionDecision",
    "resolve_entities",
]
