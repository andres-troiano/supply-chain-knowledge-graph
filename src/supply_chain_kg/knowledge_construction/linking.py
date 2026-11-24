"""Supplier/Facility linking via reused M2 E3/E4 matchers."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    MatchingConfiguration,
    MatchingMethod,
    MatchingRecord,
    MasterCandidate,
    ResolutionDecision,
)
from supply_chain_kg.entity_resolution.resolver import build_matcher, default_configurations
from supply_chain_kg.entity_resolution.scoring import (
    DEFAULT_FACILITY_WEIGHTS,
    DEFAULT_SUPPLIER_WEIGHTS,
)
from supply_chain_kg.knowledge_construction.mention_adapter import (
    DOCUMENT_SOURCE,
    local_entity_to_matching_record,
)
from supply_chain_kg.knowledge_construction.models import (
    EntityResolutionRecord,
    LocalEntityGroup,
    ResolutionStatus,
)

# Development-selected operating point for document mentions (does not mutate M2 defaults).
# Name-only facility mentions typically score ~0.70 under DEFAULT_FACILITY_WEIGHTS when
# city/country are absent; 0.70/0.08 favors abstention on near-ties while accepting
# clear top-1 name matches.
M33_E3_CONFIGURATION = MatchingConfiguration(
    configuration_id="M33_E3_multi_attr_doc_v1",
    method=MatchingMethod.MULTI_ATTRIBUTE,
    min_score=0.70,
    min_margin=0.08,
    weights=dict(DEFAULT_FACILITY_WEIGHTS),
    similarity_function="token_sort_ratio",
    notes="Document-mention linking; min_score aligned to name-only facility scores.",
)

M33_E4_CONFIGURATION = MatchingConfiguration(
    configuration_id="M33_E4_rel_aware_doc_v1",
    method=MatchingMethod.RELATIONSHIP_AWARE,
    min_score=0.70,
    min_margin=0.08,
    weights=dict(DEFAULT_FACILITY_WEIGHTS),
    similarity_function="token_sort_ratio",
    notes="E4 with soft supplier context; matched threshold/margin with M33 E3.",
)

# Matched-policy comparison baselines (same threshold/margin; isolate supplier context).
M33_MATCHED_E3 = MatchingConfiguration(
    configuration_id="M33_E3_matched_policy_v1",
    method=MatchingMethod.MULTI_ATTRIBUTE,
    min_score=0.70,
    min_margin=0.08,
    weights=dict(DEFAULT_FACILITY_WEIGHTS),
    similarity_function="token_sort_ratio",
    notes="Matched policy vs E4 (min_score=0.70, min_margin=0.08).",
)

M33_MATCHED_E4 = MatchingConfiguration(
    configuration_id="M33_E4_matched_policy_v1",
    method=MatchingMethod.RELATIONSHIP_AWARE,
    min_score=0.70,
    min_margin=0.08,
    weights=dict(DEFAULT_FACILITY_WEIGHTS),
    similarity_function="token_sort_ratio",
    notes="Matched policy vs E3 (min_score=0.70, min_margin=0.08).",
)


def m2_baseline_configurations() -> dict[str, MatchingConfiguration]:
    return default_configurations()


def resolve_local_entities(
    groups: list[LocalEntityGroup],
    catalog: list[MasterCandidate],
    *,
    configuration: MatchingConfiguration,
    supplier_local_to_canonical: dict[str, str] | None = None,
) -> list[EntityResolutionRecord]:
    """Resolve Supplier then Facility groups with optional soft supplier context."""
    supplier_groups = [g for g in groups if g.entity_type.lower() == "supplier"]
    facility_groups = [g for g in groups if g.entity_type.lower() == "facility"]

    records: list[EntityResolutionRecord] = []
    supplier_predictions: dict[tuple[str, str], str] = {}
    local_supplier_canon: dict[str, str] = dict(supplier_local_to_canonical or {})

    matcher = build_matcher(configuration)

    # Resolve suppliers first (E3/E4 both score suppliers without relational context).
    supplier_cfg = MatchingConfiguration(
        configuration_id=configuration.configuration_id + ":supplier",
        method=MatchingMethod.MULTI_ATTRIBUTE,
        min_score=configuration.min_score,
        min_margin=configuration.min_margin,
        weights=dict(DEFAULT_SUPPLIER_WEIGHTS),
        similarity_function=configuration.similarity_function,
        notes="Supplier leg of document linking",
    )
    supplier_matcher = build_matcher(supplier_cfg)

    for g in supplier_groups:
        rec = local_entity_to_matching_record(g)
        if rec is None:
            continue
        decision = supplier_matcher.resolve_record(rec, catalog)
        er = _to_record(g, decision, supplier_context_used=False)
        records.append(er)
        if decision.accepted_canonical_id:
            local_supplier_canon[g.local_entity_id] = decision.accepted_canonical_id
            supplier_predictions[
                (DOCUMENT_SOURCE.value, rec.source_record_id)
            ] = decision.accepted_canonical_id

    for g in facility_groups:
        # Soft supplier context: prefer a same-document supplier group if exactly one accepted.
        assoc = None
        if len(local_supplier_canon) == 1:
            assoc = next(iter(local_supplier_canon))
        elif len(supplier_groups) == 1:
            assoc = supplier_groups[0].local_entity_id
        rec = local_entity_to_matching_record(g, associated_supplier_local_id=assoc)
        if rec is None:
            continue
        # Build predictions map keyed as E4 expects: (source_system, supplier_source_record_id)
        preds: dict[tuple[str, str], str] = {}
        if assoc and assoc in local_supplier_canon:
            preds[(DOCUMENT_SOURCE.value, f"{g.document_id}:{assoc}")] = local_supplier_canon[assoc]
        decision = matcher.resolve_record(rec, catalog, supplier_predictions=preds or None)
        # Compare without supplier context for effect logging
        effect = None
        if configuration.method == MatchingMethod.RELATIONSHIP_AWARE and preds:
            bare = build_matcher(
                MatchingConfiguration(
                    configuration_id="diag_no_supplier",
                    method=MatchingMethod.MULTI_ATTRIBUTE,
                    min_score=configuration.min_score,
                    min_margin=configuration.min_margin,
                    weights=dict(DEFAULT_FACILITY_WEIGHTS),
                    similarity_function=configuration.similarity_function,
                )
            ).resolve_record(rec, catalog)
            if bare.accepted_canonical_id != decision.accepted_canonical_id:
                effect = (
                    f"changed_accept:{bare.accepted_canonical_id}->{decision.accepted_canonical_id}"
                )
            elif bare.decision_status != decision.decision_status:
                effect = f"changed_status:{bare.decision_status}->{decision.decision_status}"
            else:
                effect = "no_change"
        er = _to_record(
            g,
            decision,
            supplier_context_used=bool(preds),
            supplier_context_effect=effect,
        )
        records.append(er)

    return records


def _to_record(
    group: LocalEntityGroup,
    decision: ResolutionDecision,
    *,
    supplier_context_used: bool,
    supplier_context_effect: str | None = None,
) -> EntityResolutionRecord:
    status = {
        "accepted": ResolutionStatus.ACCEPTED,
        "ambiguous": ResolutionStatus.AMBIGUOUS,
        "unresolved": ResolutionStatus.UNRESOLVED,
    }[decision.decision_status.value]
    candidates = []
    if decision.top_candidate_id is not None:
        candidates.append(
            {
                "canonical_id": decision.top_candidate_id,
                "score": decision.top_candidate_score,
            }
        )
    if decision.second_candidate_id is not None:
        candidates.append(
            {
                "canonical_id": decision.second_candidate_id,
                "score": decision.second_candidate_score,
            }
        )
    return EntityResolutionRecord(
        document_id=group.document_id,
        local_entity_id=group.local_entity_id,
        entity_type=group.entity_type,
        mention_ids=list(group.mention_ids),
        attributes_supplied=dict(group.attributes),
        candidates=candidates,
        selected_canonical_id=decision.accepted_canonical_id,
        resolution_status=status,
        min_score=None,
        min_margin=None,
        top_score=decision.top_candidate_score,
        score_margin=decision.score_margin,
        decision_reason=decision.decision_reason,
        resolver_method=decision.matching_method.value,
        resolver_configuration_id=decision.matching_configuration_id,
        supplier_context_used=supplier_context_used,
        supplier_context_effect=supplier_context_effect,
    )
