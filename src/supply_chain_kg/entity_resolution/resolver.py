"""Entity linking matchers (E1–E4) and shared resolution orchestration.

Oracle linking (E0) lives in ``evaluation.oracle`` so the normal pipeline cannot
accidentally import true identity mappings.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from supply_chain_kg.entity_resolution.models import (
    CandidateScore,
    DecisionStatus,
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    MasterCandidate,
    ResolutionBundle,
    ResolutionDecision,
)
from supply_chain_kg.entity_resolution.normalization import normalize_name
from supply_chain_kg.entity_resolution.policy import decide, rank_candidates
from supply_chain_kg.entity_resolution.scoring import (
    DEFAULT_FACILITY_WEIGHTS,
    DEFAULT_SUPPLIER_WEIGHTS,
    compute_attribute_features,
    name_feature,
    weighted_score,
)


class BaseMatcher(ABC):
    method: MatchingMethod

    def __init__(self, configuration: MatchingConfiguration) -> None:
        self.configuration = configuration

    @abstractmethod
    def score_candidates(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> list[CandidateScore]:
        raise NotImplementedError

    def resolve_record(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> ResolutionDecision:
        type_candidates = [c for c in candidates if c.entity_type == record.entity_type]
        scores = self.score_candidates(
            record,
            type_candidates,
            supplier_predictions=supplier_predictions,
        )
        ranked = rank_candidates(scores)
        return decide(
            record,
            ranked,
            method=self.method,
            configuration=self.configuration,
            exact_mode=self.method == MatchingMethod.EXACT,
        )


class ExactMatcher(BaseMatcher):
    method = MatchingMethod.EXACT

    def score_candidates(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> list[CandidateScore]:
        left = normalize_name(record.name, expand_abbreviations=False)
        out: list[CandidateScore] = []
        for cand in candidates:
            right = normalize_name(cand.name, expand_abbreviations=False)
            score = 1.0 if left and right and left == right else 0.0
            out.append(
                CandidateScore(
                    canonical_id=cand.canonical_id,
                    score=score,
                    features={"exact_name": score},
                )
            )
        return out


class FuzzyMatcher(BaseMatcher):
    """Name-only fuzzy matching. Must not use city/country/address/relations."""

    method = MatchingMethod.FUZZY

    def score_candidates(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> list[CandidateScore]:
        fn = self.configuration.similarity_function or "token_sort_ratio"
        out: list[CandidateScore] = []
        for cand in candidates:
            sim = name_feature(record, cand, function_name=fn)
            score = 0.0 if sim is None else sim
            features = {"name": score, "_evidence_count": 1.0 if sim is not None else 0.0}
            out.append(CandidateScore(canonical_id=cand.canonical_id, score=score, features=features))
        return out


class MultiAttributeMatcher(BaseMatcher):
    method = MatchingMethod.MULTI_ATTRIBUTE

    def _weights_for(self, entity_type: EntityType) -> dict[str, float]:
        if self.configuration.weights:
            return dict(self.configuration.weights)
        if entity_type == EntityType.SUPPLIER:
            return dict(DEFAULT_SUPPLIER_WEIGHTS)
        return dict(DEFAULT_FACILITY_WEIGHTS)

    def score_candidates(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> list[CandidateScore]:
        fn = self.configuration.similarity_function or "token_sort_ratio"
        weights = self._weights_for(record.entity_type)
        out: list[CandidateScore] = []
        for cand in candidates:
            features = compute_attribute_features(record, cand, similarity_function=fn)
            score, available, evidence = weighted_score(features, weights)
            feature_scores = {**available, "_evidence_count": float(evidence)}
            out.append(
                CandidateScore(
                    canonical_id=cand.canonical_id,
                    score=score,
                    features=feature_scores,
                )
            )
        return out


class RelationshipAwareMatcher(MultiAttributeMatcher):
    """E3 features plus soft supplier-context agreement for facilities."""

    method = MatchingMethod.RELATIONSHIP_AWARE
    SUPPLIER_CONTEXT_WEIGHT = 0.25

    def score_candidates(
        self,
        record: MatchingRecord,
        candidates: list[MasterCandidate],
        *,
        supplier_predictions: dict[tuple[str, str], str] | None = None,
    ) -> list[CandidateScore]:
        base_scores = super().score_candidates(
            record, candidates, supplier_predictions=supplier_predictions
        )
        if record.entity_type != EntityType.FACILITY:
            return base_scores

        predicted_supplier: str | None = None
        if (
            supplier_predictions is not None
            and record.associated_supplier_source_id
            and record.associated_supplier_source_system
        ):
            key = (
                record.associated_supplier_source_system.value,
                record.associated_supplier_source_id,
            )
            predicted_supplier = supplier_predictions.get(key)

        cand_by_id = {c.canonical_id: c for c in candidates}
        out: list[CandidateScore] = []
        for scored in base_scores:
            cand = cand_by_id[scored.canonical_id]
            features = dict(scored.features)
            context_score: float | None = None
            if predicted_supplier is None:
                features["supplier_context"] = -1.0  # sentinel: missing context
                adjusted = scored.score
                reason_feature = "supplier_context_missing"
            elif cand.operator_supplier_id is None:
                features["supplier_context"] = -1.0
                adjusted = scored.score
                reason_feature = "operator_unknown"
            else:
                context_score = 1.0 if predicted_supplier == cand.operator_supplier_id else 0.0
                features["supplier_context"] = context_score
                # Soft blend: do not hard-filter on mismatch
                w = self.SUPPLIER_CONTEXT_WEIGHT
                adjusted = (1.0 - w) * scored.score + w * context_score
                reason_feature = "supplier_context_applied"
            features["_supplier_context_mode"] = 1.0 if reason_feature == "supplier_context_applied" else 0.0
            out.append(
                CandidateScore(
                    canonical_id=scored.canonical_id,
                    score=max(0.0, min(1.0, adjusted)),
                    features=features,
                )
            )
        return out


def build_matcher(configuration: MatchingConfiguration) -> BaseMatcher:
    mapping: dict[MatchingMethod, type[BaseMatcher]] = {
        MatchingMethod.EXACT: ExactMatcher,
        MatchingMethod.FUZZY: FuzzyMatcher,
        MatchingMethod.MULTI_ATTRIBUTE: MultiAttributeMatcher,
        MatchingMethod.RELATIONSHIP_AWARE: RelationshipAwareMatcher,
        MatchingMethod.RELATIONSHIP_AWARE_ORACLE_SUPPLIER: RelationshipAwareMatcher,
    }
    cls = mapping.get(configuration.method)
    if cls is None:
        raise ValueError(f"No deployable matcher for method {configuration.method}")
    matcher = cls(configuration)
    matcher.method = configuration.method
    return matcher


def resolve_entities(
    records: list[MatchingRecord],
    catalog: list[MasterCandidate],
    configuration: MatchingConfiguration,
    *,
    supplier_predictions: dict[tuple[str, str], str] | None = None,
    freeze_supplier_predictions: bool = False,
) -> ResolutionBundle:
    """Resolve suppliers first, then facilities (for relationship-aware methods).

    When ``freeze_supplier_predictions`` is True, supplier records are not
    re-scored; the provided ``supplier_predictions`` map is used as-is for
    facility context, and supplier decisions are emitted as accepted/unresolved
    according to that map (evaluation/diagnostic use).
    """
    matcher = build_matcher(configuration)
    supplier_records = [r for r in records if r.entity_type == EntityType.SUPPLIER]
    facility_records = [r for r in records if r.entity_type == EntityType.FACILITY]

    decisions: list[ResolutionDecision] = []
    predicted_suppliers: dict[tuple[str, str], str] = dict(supplier_predictions or {})

    if freeze_supplier_predictions:
        for record in supplier_records:
            key = (record.source_system.value, record.source_record_id)
            canonical = predicted_suppliers.get(key)
            if canonical is None:
                decisions.append(
                    ResolutionDecision(
                        source_system=record.source_system,
                        source_record_id=record.source_record_id,
                        entity_type=record.entity_type,
                        matching_method=configuration.method,
                        decision_status=DecisionStatus.UNRESOLVED,
                        decision_reason="frozen_supplier_map_unresolved",
                        matching_configuration_id=configuration.configuration_id,
                    )
                )
            else:
                decisions.append(
                    ResolutionDecision(
                        source_system=record.source_system,
                        source_record_id=record.source_record_id,
                        entity_type=record.entity_type,
                        matching_method=configuration.method,
                        decision_status=DecisionStatus.ACCEPTED,
                        accepted_canonical_id=canonical,
                        top_candidate_id=canonical,
                        top_candidate_score=1.0,
                        decision_reason="frozen_supplier_map",
                        matching_configuration_id=configuration.configuration_id,
                    )
                )
    else:
        for record in supplier_records:
            decision = matcher.resolve_record(record, catalog, supplier_predictions=None)
            decisions.append(decision)
            if decision.decision_status.value == "accepted" and decision.accepted_canonical_id:
                predicted_suppliers[(record.source_system.value, record.source_record_id)] = (
                    decision.accepted_canonical_id
                )

    use_supplier_context = configuration.method in {
        MatchingMethod.RELATIONSHIP_AWARE,
        MatchingMethod.RELATIONSHIP_AWARE_ORACLE_SUPPLIER,
    }
    for record in facility_records:
        decision = matcher.resolve_record(
            record,
            catalog,
            supplier_predictions=predicted_suppliers if use_supplier_context else None,
        )
        decisions.append(decision)

    return ResolutionBundle(
        method=configuration.method,
        configuration=configuration,
        decisions=decisions,
    )


def default_configurations() -> dict[str, MatchingConfiguration]:
    """Baseline configurations; approximate thresholds are overwritten by
    development-only selection in the benchmark entry point."""
    return {
        "E1": MatchingConfiguration(
            configuration_id="E1_exact_v1",
            method=MatchingMethod.EXACT,
            notes="Exact normalized-name match; ambiguous if multiple exact hits",
        ),
        "E2": MatchingConfiguration(
            configuration_id="E2_fuzzy_token_sort_v1",
            method=MatchingMethod.FUZZY,
            similarity_function="token_sort_ratio",
            min_score=0.88,
            min_margin=0.03,
            min_evidence_features=1,
        ),
        "E3": MatchingConfiguration(
            configuration_id="E3_multi_attr_v1",
            method=MatchingMethod.MULTI_ATTRIBUTE,
            similarity_function="token_sort_ratio",
            min_score=0.72,
            min_margin=0.04,
            min_evidence_features=1,
            weights={},  # filled per entity type at score time from defaults
        ),
        "E4": MatchingConfiguration(
            configuration_id="E4_rel_aware_v1",
            method=MatchingMethod.RELATIONSHIP_AWARE,
            similarity_function="token_sort_ratio",
            min_score=0.72,
            min_margin=0.04,
            min_evidence_features=1,
        ),
    }

