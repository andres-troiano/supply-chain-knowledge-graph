"""Oracle entity resolution (E0) — evaluation infrastructure only.

Uses true source-to-canonical identity mappings. Must not be wired into the
normal integration CLI path.
"""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    ResolutionBundle,
    ResolutionDecision,
)
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth


ORACLE_CONFIGURATION = MatchingConfiguration(
    configuration_id="E0_oracle_v1",
    method=MatchingMethod.ORACLE,
    notes="Evaluation-only oracle using held-out identity mappings",
)


def resolve_with_oracle(
    records: list[MatchingRecord],
    ground_truth: EvaluationGroundTruth,
) -> ResolutionBundle:
    lookup = ground_truth.mapping_lookup()
    decisions: list[ResolutionDecision] = []
    for record in records:
        key = (record.source_system.value, record.entity_type.value, record.source_record_id)
        canonical = lookup.get(key, None)
        # Distinguish unknown keys (fixture bug) from explicit no-match
        if key not in lookup:
            decisions.append(
                ResolutionDecision(
                    source_system=record.source_system,
                    source_record_id=record.source_record_id,
                    entity_type=record.entity_type,
                    matching_method=MatchingMethod.ORACLE,
                    decision_status=DecisionStatus.UNRESOLVED,
                    decision_reason="missing_from_ground_truth_mappings",
                    matching_configuration_id=ORACLE_CONFIGURATION.configuration_id,
                )
            )
            continue
        if canonical is None:
            decisions.append(
                ResolutionDecision(
                    source_system=record.source_system,
                    source_record_id=record.source_record_id,
                    entity_type=record.entity_type,
                    matching_method=MatchingMethod.ORACLE,
                    decision_status=DecisionStatus.UNRESOLVED,
                    top_candidate_id=None,
                    top_candidate_score=0.0,
                    decision_reason="oracle_no_match",
                    matching_configuration_id=ORACLE_CONFIGURATION.configuration_id,
                )
            )
            continue
        decisions.append(
            ResolutionDecision(
                source_system=record.source_system,
                source_record_id=record.source_record_id,
                entity_type=record.entity_type,
                matching_method=MatchingMethod.ORACLE,
                decision_status=DecisionStatus.ACCEPTED,
                accepted_canonical_id=canonical,
                top_candidate_id=canonical,
                top_candidate_score=1.0,
                decision_reason="oracle_true_mapping",
                matching_configuration_id=ORACLE_CONFIGURATION.configuration_id,
            )
        )
    return ResolutionBundle(
        method=MatchingMethod.ORACLE,
        configuration=ORACLE_CONFIGURATION,
        decisions=decisions,
    )
