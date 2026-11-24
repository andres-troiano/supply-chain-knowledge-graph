"""Canonical reconstruction and quarantine policy tests."""

from __future__ import annotations

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    MatchingConfiguration,
    MatchingMethod,
    ResolutionBundle,
    ResolutionDecision,
    SourceSystem,
)
from supply_chain_kg.evaluation.m1_fixture import (
    NO_MATCH_SITE,
    PROC_SITE,
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.validation import validate_dataset


def _empty_bundle(decisions: list[ResolutionDecision]) -> ResolutionBundle:
    return ResolutionBundle(
        method=MatchingMethod.EXACT,
        configuration=MatchingConfiguration(
            configuration_id="t", method=MatchingMethod.EXACT
        ),
        decisions=decisions,
    )


def test_oracle_reconstructs_m1_graph() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    records = extract_matching_records(sources)
    bundle = resolve_with_oracle(records, gt)
    result = reconstruct_canonical_dataset(sources, bundle)
    ref = gt.reference_dataset
    assert len(result.dataset.produces) == len(ref.produces)
    assert len(result.dataset.incident_facilities) == len(ref.incident_facilities)
    assert len(result.dataset.incidents) == len(ref.incidents)
    assert validate_dataset(result.dataset).ok


def test_unresolved_facility_quarantines_produces() -> None:
    sources = build_m1_heterogeneous_sources()
    # Accept nothing
    decisions = [
        ResolutionDecision(
            source_system=SourceSystem.PROCUREMENT,
            source_record_id=site.site_id,
            entity_type=EntityType.FACILITY,
            matching_method=MatchingMethod.EXACT,
            decision_status=DecisionStatus.UNRESOLVED,
            decision_reason="forced",
            matching_configuration_id="t",
        )
        for site in sources.procurement.sites
    ]
    # Also unresolved suppliers/risk to keep keys present
    for vendor in sources.procurement.vendors:
        decisions.append(
            ResolutionDecision(
                source_system=SourceSystem.PROCUREMENT,
                source_record_id=vendor.vendor_id,
                entity_type=EntityType.SUPPLIER,
                matching_method=MatchingMethod.EXACT,
                decision_status=DecisionStatus.UNRESOLVED,
                decision_reason="forced",
                matching_configuration_id="t",
            )
        )
    for org in sources.risk.organizations:
        decisions.append(
            ResolutionDecision(
                source_system=SourceSystem.RISK,
                source_record_id=org.org_id,
                entity_type=EntityType.SUPPLIER,
                matching_method=MatchingMethod.EXACT,
                decision_status=DecisionStatus.UNRESOLVED,
                decision_reason="forced",
                matching_configuration_id="t",
            )
        )
    for fac in sources.risk.facilities:
        decisions.append(
            ResolutionDecision(
                source_system=SourceSystem.RISK,
                source_record_id=fac.location_id,
                entity_type=EntityType.FACILITY,
                matching_method=MatchingMethod.EXACT,
                decision_status=DecisionStatus.UNRESOLVED,
                decision_reason="forced",
                matching_configuration_id="t",
            )
        )
    result = reconstruct_canonical_dataset(sources, _empty_bundle(decisions))
    assert result.dataset.produces == []
    assert result.dataset.incidents == []
    assert any(q.relationship_type == "PRODUCES" for q in result.quarantined)
    assert any(
        q.rejection_reason == "incident_without_resolved_facilities"
        for q in result.quarantined
    )


def test_partial_incident_resolution() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    records = extract_matching_records(sources)
    bundle = resolve_with_oracle(records, gt)
    # Force one of INC-003 facilities unresolved
    for d in bundle.decisions:
        if d.source_record_id == "RL-44202":  # FAC-002 risk location
            d.decision_status = DecisionStatus.UNRESOLVED
            d.accepted_canonical_id = None
            d.decision_reason = "forced_unresolved"
    result = reconstruct_canonical_dataset(sources, bundle)
    # INC-003 should still exist with FAC-001 only
    assert any(i.id == "INC-003" for i in result.dataset.incidents)
    affects = [
        r.facility_id
        for r in result.dataset.incident_facilities
        if r.incident_id == "INC-003"
    ]
    assert affects == ["FAC-001"]
    assert "INC-003" in result.incomplete_incidents


def test_many_to_one_linking_allowed() -> None:
    sources = build_m1_heterogeneous_sources()
    gt = build_m1_ground_truth()
    records = extract_matching_records(sources)
    bundle = resolve_with_oracle(records, gt)
    # Both procurement and risk may map to same FAC-001
    accepted = [
        d
        for d in bundle.decisions
        if d.accepted_canonical_id == "FAC-001" and d.decision_status == DecisionStatus.ACCEPTED
    ]
    assert len(accepted) >= 2


def test_no_match_site_not_in_produces() -> None:
    sources = build_m1_heterogeneous_sources()
    assert any(s.site_id == NO_MATCH_SITE for s in sources.procurement.sites)
    assert not any(s.site_id == NO_MATCH_SITE for s in sources.procurement.sourcing)
    # All real produces sites are mapped
    assert set(PROC_SITE.values()) == {
        s.site_id for s in sources.procurement.sourcing
    }
