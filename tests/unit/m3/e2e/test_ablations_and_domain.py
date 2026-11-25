"""Validation ablation and domain-counterfactual control tests."""

from __future__ import annotations

from datetime import date

import pytest

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.evaluation.e2e.ablations import ABLATION_CONTROLS
from supply_chain_kg.evaluation.e2e.analytical import (
    AnalyticalDataset,
    apply_delta_analytical,
    collect_accepted_facts_analytical,
)
from supply_chain_kg.evaluation.e2e.domain_counterfactuals import DOMAIN_VARIANTS
from supply_chain_kg.knowledge_construction.models import (
    CanonicalCandidateAssertion,
    EndpointResolution,
    PromotionDecision,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_construction.promotion import (
    FROZEN_PROMOTION_CONTROLS,
    PromotionControls,
    evaluate_candidate,
)
from supply_chain_kg.knowledge_extraction.models import (
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.models import (
    Dataset,
    FacilityRecord,
    ItemCategory,
    ItemRecord,
    SupplierRecord,
)


def _cand(
    *,
    polarity=Polarity.POSITIVE,
    modality=Modality.ASSERTED,
    stance=SourceStance.ENDORSED,
    temporal=TemporalScope.CURRENT_AT_PUBLICATION,
    status="open",
    lead_time=5,
    predicate=Predicate.AFFECTS,
) -> CanonicalCandidateAssertion:
    if predicate == Predicate.AFFECTS:
        subj = EndpointResolution(
            role="subject",
            entity_type="Incident",
            local_ref_kind="local_event",
            local_ref_id="EV1",
            resolution_status=ResolutionStatus.NEW_INCIDENT,
            canonical_id="DOCINC-D1-EV1",
        )
        obj = EndpointResolution(
            role="object",
            entity_type="Facility",
            local_ref_kind="mention",
            local_ref_id="M1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id="FAC-1",
        )
        return CanonicalCandidateAssertion(
            candidate_id="C1",
            document_id="D1",
            assertion_id="A1",
            predicate=predicate,
            subject=subj,
            object=obj,
            polarity=polarity,
            modality=modality,
            temporal_scope=temporal,
            source_stance=stance,
            evidence_refs=[{"quote": "x", "start": 0, "end": 1}],
            publication_date=date(2025, 1, 1),
            incident_attributes={"type": "outage", "start_date": "2025-01-01", "status": status},
        )
    subj = EndpointResolution(
        role="subject",
        entity_type="Facility",
        local_ref_kind="mention",
        local_ref_id="M1",
        resolution_status=ResolutionStatus.ACCEPTED,
        canonical_id="FAC-1",
    )
    obj = EndpointResolution(
        role="object",
        entity_type="Item",
        local_ref_kind="mention",
        local_ref_id="M2",
        resolution_status=ResolutionStatus.ACCEPTED,
        canonical_id="ITM-1",
    )
    return CanonicalCandidateAssertion(
        candidate_id="C2",
        document_id="D1",
        assertion_id="A2",
        predicate=Predicate.PRODUCES,
        subject=subj,
        object=obj,
        polarity=polarity,
        modality=modality,
        temporal_scope=temporal,
        source_stance=stance,
        evidence_refs=[{"quote": "x", "start": 0, "end": 1}],
        publication_date=date(2025, 1, 1),
        relationship_attributes={"lead_time_days": lead_time, "lead_time_status": "explicit"},
    )


def test_ablation_controls_one_factor() -> None:
    assert ABLATION_CONTROLS["V0"] == FROZEN_PROMOTION_CONTROLS
    assert ABLATION_CONTROLS["V1"].enforce_modality is False
    assert ABLATION_CONTROLS["V1"].enforce_stance is True
    assert ABLATION_CONTROLS["V2"].enforce_stance is False
    assert ABLATION_CONTROLS["V3"].enforce_assertion_temporal is False
    assert ABLATION_CONTROLS["V4"].enforce_identity_abstention is False
    assert ABLATION_CONTROLS["V5"].enforce_polarity is False
    # Unrelated controls remain enforced (M3 frozen completeness gates)
    for v in ("V1", "V2", "V3", "V4", "V5"):
        c = ABLATION_CONTROLS[v]
        assert c.require_incident_type is True
        assert c.require_incident_start_date is True
        assert c.require_incident_status is True
        assert c.require_produces_lead_time is True


def test_v5_allows_negative_diagnostic() -> None:
    c = _cand(polarity=Polarity.NEGATIVE)
    blocked = evaluate_candidate(
        c,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=FROZEN_PROMOTION_CONTROLS,
    )
    assert blocked.eligible_for_materialization is False
    allowed = evaluate_candidate(
        c,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=ABLATION_CONTROLS["V5"],
    )
    assert allowed.eligible_for_materialization is True


def test_v1_modality_only() -> None:
    c = _cand(modality=Modality.POSSIBLE)
    frozen = evaluate_candidate(
        c, base_produces={}, base_operates={}, existing_incident_ids=set()
    )
    assert frozen.eligible_for_materialization is False
    ablated = evaluate_candidate(
        c,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=ABLATION_CONTROLS["V1"],
    )
    assert ablated.eligible_for_materialization is True


def test_d0_equals_frozen() -> None:
    assert DOMAIN_VARIANTS["D0"] == FROZEN_PROMOTION_CONTROLS


def test_d1_permits_missing_status_only() -> None:
    c = _cand(status=None)  # type: ignore[arg-type]
    c.incident_attributes = {"type": "outage", "start_date": "2025-01-01", "status": None}
    frozen = evaluate_candidate(
        c, base_produces={}, base_operates={}, existing_incident_ids=set()
    )
    assert frozen.eligible_for_materialization is False
    d1 = evaluate_candidate(
        c,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=DOMAIN_VARIANTS["D1"],
    )
    assert d1.eligible_for_materialization is True
    # lead time still required under D1
    p = _cand(predicate=Predicate.PRODUCES, lead_time=None)  # type: ignore[arg-type]
    p.relationship_attributes = {"lead_time_days": None, "lead_time_status": "missing"}
    still_blocked = evaluate_candidate(
        p,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=DOMAIN_VARIANTS["D1"],
    )
    assert still_blocked.eligible_for_materialization is False


def test_analytical_graph_not_materializable() -> None:
    base = Dataset(
        suppliers=[SupplierRecord(id="SUP-1", name="S")],
        facilities=[
            FacilityRecord(id="FAC-1", name="F", country="US", city="X", supplier_id="SUP-1")
        ],
        items=[ItemRecord(id="ITM-1", name="I", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        incidents=[],
        produces=[],
        used_in=[],
        order_items=[],
        incident_facilities=[],
    )
    c = _cand(status=None)  # type: ignore[arg-type]
    c.incident_attributes = {"type": "outage", "start_date": "2025-01-01", "status": None}
    c.promotion = PromotionDecision(
        candidate_id="C1",
        primary_disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
        eligible_for_materialization=True,
    )
    facts, _ = collect_accepted_facts_analytical(
        [c], require_incident_status=False, require_produces_lead_time=True
    )
    analytical = apply_delta_analytical(base, facts, variant="D1")
    assert isinstance(analytical, AnalyticalDataset)
    assert analytical.materializable is False
    with pytest.raises(PermissionError):
        analytical.assert_not_materializable()


def test_ambiguous_lead_time_not_accepted_as_optional() -> None:
    p = _cand(predicate=Predicate.PRODUCES)
    p.relationship_attributes = {"lead_time_days": 3, "lead_time_status": "ambiguous"}
    d2 = evaluate_candidate(
        p,
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=DOMAIN_VARIANTS["D2"],
    )
    assert d2.eligible_for_materialization is False
