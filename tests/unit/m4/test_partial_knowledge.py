"""M4.1 partial-knowledge domain, promotion, and dataset-build tests."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.dataset_build import (
    apply_delta,
    collect_accepted_facts,
)
from supply_chain_kg.knowledge_construction.models import (
    CanonicalCandidateAssertion,
    EndpointResolution,
    PromotionDecision,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_construction.promotion import (
    FROZEN_PROMOTION_CONTROLS,
    M4_1_PROMOTION_CONTROLS,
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
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    ProducesRecord,
    SupplierRecord,
)
from supply_chain_kg.validation import validate_dataset


def _endpoint(
    role: str,
    entity_type: str,
    canonical_id: str,
    status: ResolutionStatus = ResolutionStatus.ACCEPTED,
) -> EndpointResolution:
    return EndpointResolution(
        role=role,  # type: ignore[arg-type]
        entity_type=entity_type,
        local_ref_kind="mention" if entity_type != "Incident" else "local_event",
        local_ref_id="M1" if entity_type != "Incident" else "EV1",
        resolution_status=status,
        canonical_id=canonical_id,
    )


def _affects_cand(
    *,
    itype: str | None = "outage",
    start: str | None = "2026-01-01",
    status: str | None = "open",
    description: str | None = "Transformer failure",
    polarity: Polarity = Polarity.POSITIVE,
    modality: Modality = Modality.ASSERTED,
    stance: SourceStance = SourceStance.ENDORSED,
) -> CanonicalCandidateAssertion:
    return CanonicalCandidateAssertion(
        candidate_id="C-AFFECTS",
        document_id="DOC1",
        assertion_id="A1",
        predicate=Predicate.AFFECTS,
        subject=_endpoint("subject", "Incident", "DOCINC-DOC1-EV1", ResolutionStatus.NEW_INCIDENT),
        object=_endpoint("object", "Facility", "FAC-1"),
        polarity=polarity,
        modality=modality,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=stance,
        evidence_refs=[{"quote": "affected", "start": 0, "end": 8}],
        publication_date=date(2026, 1, 1),
        incident_attributes={
            "type": itype,
            "type_original": "power outage" if itype is None else itype,
            "start_date": start,
            "status": status,
            "description": description,
        },
    )


def _produces_cand(
    *,
    lead_time: int | None = 14,
    lead_status: str = "stated",
) -> CanonicalCandidateAssertion:
    return CanonicalCandidateAssertion(
        candidate_id="C-PRODUCES",
        document_id="DOC1",
        assertion_id="A2",
        predicate=Predicate.PRODUCES,
        subject=_endpoint("subject", "Facility", "FAC-1"),
        object=_endpoint("object", "Item", "ITM-1"),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "produces", "start": 0, "end": 8}],
        publication_date=date(2026, 1, 1),
        relationship_attributes={
            "lead_time_days": lead_time,
            "lead_time_status": lead_status,
        },
    )


def _base_dataset() -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id="SUP-1", name="S")],
        facilities=[
            FacilityRecord(id="FAC-1", name="F", country="DE", city="X", supplier_id="SUP-1")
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


def test_fully_specified_incident_and_produces_remain_valid() -> None:
    inc = IncidentRecord(
        id="INC-1",
        type=IncidentType.OUTAGE,
        start_date=date(2026, 1, 1),
        status=IncidentStatus.OPEN,
        description="Outage at plant",
    )
    prod = ProducesRecord(facility_id="FAC-1", item_id="ITM-1", lead_time_days=5)
    assert inc.type == IncidentType.OUTAGE
    assert prod.lead_time_days == 5


def test_each_optional_attribute_can_be_absent_independently() -> None:
    assert IncidentRecord(id="INC-1", start_date=date(2026, 1, 1), status=IncidentStatus.OPEN).type is None
    assert IncidentRecord(id="INC-2", type=IncidentType.OUTAGE, status=IncidentStatus.OPEN).start_date is None
    assert IncidentRecord(id="INC-3", type=IncidentType.OUTAGE, start_date=date(2026, 1, 1)).status is None
    assert ProducesRecord(facility_id="FAC-1", item_id="ITM-1").lead_time_days is None


def test_multiple_unknown_descriptive_attributes() -> None:
    inc = IncidentRecord(id="INC-1", description="Flooding near the plant")
    assert inc.type is None and inc.start_date is None and inc.status is None
    assert inc.description == "Flooding near the plant"


def test_invalid_non_null_attributes_rejected() -> None:
    with pytest.raises(ValidationError):
        IncidentRecord(id="INC-1", type="not_a_type")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        IncidentRecord(id="INC-1", status="unknown")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ProducesRecord(facility_id="FAC-1", item_id="ITM-1", lead_time_days=-1)


def test_blank_csv_cells_become_none() -> None:
    inc = IncidentRecord.model_validate(
        {"id": "INC-1", "type": "", "start_date": "", "status": "", "description": ""}
    )
    assert inc.type is None and inc.start_date is None and inc.status is None
    assert inc.description is None
    prod = ProducesRecord.model_validate(
        {"facility_id": "FAC-1", "item_id": "ITM-1", "lead_time_days": ""}
    )
    assert prod.lead_time_days is None


def test_m4_1_promotes_incomplete_affects_and_produces() -> None:
    for kwargs in (
        {"itype": None},
        {"start": None},
        {"status": None},
        {"itype": None, "start": None, "status": None},
    ):
        d = evaluate_candidate(
            _affects_cand(**kwargs),
            base_produces={},
            base_operates={},
            existing_incident_ids=set(),
            controls=M4_1_PROMOTION_CONTROLS,
        )
        assert d.eligible_for_materialization, kwargs
        assert d.primary_disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT

    d = evaluate_candidate(
        _produces_cand(lead_time=None, lead_status="missing"),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=M4_1_PROMOTION_CONTROLS,
    )
    assert d.eligible_for_materialization
    assert d.primary_disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT


def test_frozen_policy_still_requires_completeness() -> None:
    d = evaluate_candidate(
        _affects_cand(status=None),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=FROZEN_PROMOTION_CONTROLS,
    )
    assert not d.eligible_for_materialization
    assert "missing_incident_status" in d.reason_codes

    d = evaluate_candidate(
        _produces_cand(lead_time=None, lead_status="missing"),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=FROZEN_PROMOTION_CONTROLS,
    )
    assert not d.eligible_for_materialization
    assert "missing_required_lead_time" in d.reason_codes


def test_invalid_known_values_still_rejected_under_m4_1() -> None:
    d = evaluate_candidate(
        _affects_cand(itype="not_in_taxonomy"),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=M4_1_PROMOTION_CONTROLS,
    )
    assert not d.eligible_for_materialization
    assert "invalid_incident_type" in d.reason_codes

    d = evaluate_candidate(
        _affects_cand(status="bogus"),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=M4_1_PROMOTION_CONTROLS,
    )
    assert not d.eligible_for_materialization
    assert "invalid_incident_status" in d.reason_codes

    d = evaluate_candidate(
        _produces_cand(lead_time=3, lead_status="ambiguous"),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
        controls=M4_1_PROMOTION_CONTROLS,
    )
    assert not d.eligible_for_materialization
    assert "ambiguous_lead_time_not_optional" in d.reason_codes


def test_semantic_rejection_cases_remain_rejected() -> None:
    for cand in (
        _affects_cand(polarity=Polarity.NEGATIVE),
        _affects_cand(modality=Modality.POSSIBLE),
        _affects_cand(stance=SourceStance.REPORTED),
    ):
        d = evaluate_candidate(
            cand,
            base_produces={},
            base_operates={},
            existing_incident_ids=set(),
            controls=M4_1_PROMOTION_CONTROLS,
        )
        assert not d.eligible_for_materialization


def test_description_preserved_through_materialization() -> None:
    cand = _affects_cand(itype=None, start=None, status=None, description="Flooding in Munich")
    cand.promotion = PromotionDecision(
        candidate_id=cand.candidate_id,
        primary_disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
        eligible_for_materialization=True,
        reason_codes=["eligible_novel_affects"],
    )
    facts, _ = collect_accepted_facts([cand])
    assert len(facts) == 1
    assert facts[0].incident_attributes is not None
    assert facts[0].incident_attributes["description"] == "Flooding in Munich"
    assert facts[0].incident_attributes["type"] is None

    reconstructed = apply_delta(_base_dataset(), facts)
    assert len(reconstructed.incidents) == 1
    assert reconstructed.incidents[0].description == "Flooding in Munich"
    assert reconstructed.incidents[0].type is None
    assert reconstructed.incidents[0].status is None
    assert len(reconstructed.incident_facilities) == 1
    result = validate_dataset(reconstructed)
    assert result.ok


def test_produces_without_lead_time_materializes() -> None:
    cand = _produces_cand(lead_time=None, lead_status="missing")
    cand.promotion = PromotionDecision(
        candidate_id=cand.candidate_id,
        primary_disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
        eligible_for_materialization=True,
    )
    facts, _ = collect_accepted_facts([cand])
    assert facts[0].relationship_attributes["lead_time_days"] is None
    reconstructed = apply_delta(_base_dataset(), facts)
    assert reconstructed.produces[0].lead_time_days is None
    assert validate_dataset(reconstructed).ok
