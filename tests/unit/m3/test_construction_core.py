"""Independent unit tests for M3.3 construction components."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.conflicts import detect_batch_conflicts
from supply_chain_kg.knowledge_construction.incident_identity import (
    assign_canonical_incident_id,
    check_incident_id_collision,
)
from supply_chain_kg.knowledge_construction.item_linking import (
    ItemCatalogEntry,
    resolve_item,
)
from supply_chain_kg.knowledge_construction.local_grouping import group_document_mentions
from supply_chain_kg.knowledge_construction.models import (
    CanonicalCandidateAssertion,
    EndpointResolution,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_construction.promotion import evaluate_candidate
from supply_chain_kg.knowledge_extraction.evidence import make_span
from supply_chain_kg.knowledge_extraction.models import (
    EntityMention,
    MentionEntityType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)


CATALOG = [
    ItemCatalogEntry("ITM-1", "Drive Unit", "ITM-1", ("Unit",)),
    ItemCatalogEntry("ITM-2", "Logic Board", "ITM-2", ("Board",)),
    ItemCatalogEntry("ITM-3", "Spare Board", None, ("Board",)),
]


def test_item_explicit_code() -> None:
    r = resolve_item(surface_form="x", extracted_attributes={"item_code": "ITM-1"}, entries=CATALOG)
    assert r.status == ResolutionStatus.ACCEPTED
    assert r.canonical_id == "ITM-1"


def test_item_unique_name() -> None:
    r = resolve_item(surface_form="Drive Unit", entries=CATALOG)
    assert r.canonical_id == "ITM-1"


def test_item_ambiguous_alias() -> None:
    r = resolve_item(surface_form="Board", entries=CATALOG)
    assert r.status == ResolutionStatus.AMBIGUOUS


def test_item_conflicting_code_name() -> None:
    r = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={"item_code": "ITM-2", "name": "Drive Unit"},
        entries=CATALOG,
    )
    assert r.status == ResolutionStatus.UNRESOLVED
    assert r.reason == "conflicting_code_and_name"


def test_incident_identity_deterministic() -> None:
    a = assign_canonical_incident_id("M3DDOC001", "EV1")
    b = assign_canonical_incident_id("M3DDOC001", "EV1")
    assert a == b == "DOCINC-M3DDOC001-EV1"
    assert check_incident_id_collision(a, {a}) is not None
    assert check_incident_id_collision(a, set()) is None


def test_grouping_same_type_coref_only() -> None:
    text = "Salem Manufacturing Plant expanded. The plant hired staff."
    m1 = EntityMention(
        mention_id="M1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Salem Manufacturing Plant",
        evidence_spans=[make_span(text, "Salem Manufacturing Plant")],
    )
    m2 = EntityMention(
        mention_id="M2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="The plant",
        evidence_spans=[make_span(text, "The plant")],
        contextual_references=["M1"],
    )
    groups = group_document_mentions("D1", [m1, m2])
    assert len(groups) == 1
    assert set(groups[0].mention_ids) == {"M1", "M2"}


def test_grouping_refuses_city_conflict() -> None:
    from supply_chain_kg.knowledge_extraction.models import EvidenceSpan

    text = "Alpha Plant in Osaka. Alpha Plant in Turin."
    m1 = EntityMention(
        mention_id="M1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Alpha Plant",
        evidence_spans=[EvidenceSpan(quote="Alpha Plant", start=0, end=11)],
        extracted_attributes={"city": "Osaka"},
        contextual_references=["M2"],
    )
    m2 = EntityMention(
        mention_id="M2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Alpha Plant",
        evidence_spans=[EvidenceSpan(quote="Alpha Plant", start=22, end=33)],
        extracted_attributes={"city": "Turin"},
    )
    groups = group_document_mentions("D1", [m1, m2])
    assert len(groups) == 2


def test_grouping_does_not_merge_on_shared_supplier_or_city_alone() -> None:
    """Distinct compatible facilities must not merge without same-type coref refs."""
    from supply_chain_kg.knowledge_extraction.models import EvidenceSpan

    m1 = EntityMention(
        mention_id="M1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Horizon Osaka Plant",
        evidence_spans=[EvidenceSpan(quote="Horizon Osaka Plant", start=0, end=19)],
        extracted_attributes={
            "city": "Osaka",
            "country": "JP",
            "supplier_name": "Horizon Components GmbH",
        },
        contextual_references=[],
    )
    m2 = EntityMention(
        mention_id="M2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Horizon Munich Plant",
        evidence_spans=[EvidenceSpan(quote="Horizon Munich Plant", start=40, end=60)],
        extracted_attributes={
            "city": "Osaka",  # shared/compatible location signal must not force merge
            "country": "JP",
            "supplier_name": "Horizon Components GmbH",
        },
        contextual_references=[],
    )
    groups = group_document_mentions("D1", [m1, m2])
    assert len(groups) == 2
    assert sorted(g.mention_ids for g in groups) == [["M1"], ["M2"]]


def _endpoint(role: str, etype: str, cid: str | None, status: ResolutionStatus) -> EndpointResolution:
    return EndpointResolution(
        role=role,  # type: ignore[arg-type]
        entity_type=etype,
        local_ref_kind="mention",
        local_ref_id="M1",
        resolution_status=status,
        canonical_id=cid,
    )


def _cand(**kwargs) -> CanonicalCandidateAssertion:
    base = dict(
        candidate_id="C1",
        document_id="D1",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subject=_endpoint("subject", "Facility", "FAC-1", ResolutionStatus.ACCEPTED),
        object=_endpoint("object", "Item", "ITM-1", ResolutionStatus.ACCEPTED),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        relationship_attributes={"lead_time_days": 14, "lead_time_status": "stated"},
        evidence_refs=[{"quote": "x", "start": 0, "end": 1}],
        publication_date=date(2026, 1, 1),
    )
    base.update(kwargs)
    return CanonicalCandidateAssertion(**base)


def test_promote_eligible_novel_produces() -> None:
    d = evaluate_candidate(
        _cand(),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT
    assert d.eligible_for_materialization


def test_promote_missing_lead_time() -> None:
    d = evaluate_candidate(
        _cand(relationship_attributes={"lead_time_status": "missing"}),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE


def test_promote_possible_only() -> None:
    d = evaluate_candidate(
        _cand(modality=Modality.POSSIBLE),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.POSSIBLE_ONLY
    assert not d.eligible_for_materialization


def test_promote_corroboration_without_lead_time() -> None:
    d = evaluate_candidate(
        _cand(relationship_attributes={"lead_time_status": "missing"}),
        base_produces={("FAC-1", "ITM-1"): 21},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION


def test_promote_attribute_conflict() -> None:
    d = evaluate_candidate(
        _cand(relationship_attributes={"lead_time_days": 10, "lead_time_status": "stated"}),
        base_produces={("FAC-1", "ITM-1"): 21},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.ATTRIBUTE_CONFLICT


def test_promote_ownership_conflict() -> None:
    d = evaluate_candidate(
        _cand(
            predicate=Predicate.OPERATES,
            subject=_endpoint("subject", "Supplier", "SUP-X", ResolutionStatus.ACCEPTED),
            object=_endpoint("object", "Facility", "FAC-1", ResolutionStatus.ACCEPTED),
            relationship_attributes={},
        ),
        base_produces={},
        base_operates={"FAC-1": "SUP-ERP"},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE


def test_promote_affects_missing_status() -> None:
    d = evaluate_candidate(
        _cand(
            predicate=Predicate.AFFECTS,
            subject=EndpointResolution(
                role="subject",
                entity_type="Incident",
                local_ref_kind="local_event",
                local_ref_id="EV1",
                resolution_status=ResolutionStatus.NEW_INCIDENT,
                canonical_id="DOCINC-D1-EV1",
            ),
            object=_endpoint("object", "Facility", "FAC-1", ResolutionStatus.ACCEPTED),
            incident_attributes={
                "type": "outage",
                "start_date": "2026-01-01",
                "status": None,
            },
            relationship_attributes={},
        ),
        base_produces={},
        base_operates={},
        existing_incident_ids=set(),
    )
    assert d.primary_disposition == IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE
    assert "missing_incident_status" in d.reason_codes


def test_batch_conflicting_lead_times() -> None:
    a = _cand(candidate_id="C1", relationship_attributes={"lead_time_days": 10, "lead_time_status": "stated"})
    b = _cand(candidate_id="C2", assertion_id="A2", relationship_attributes={"lead_time_days": 20, "lead_time_status": "stated"})
    conflicts = detect_batch_conflicts([a, b])
    assert len(conflicts) == 1
    assert conflicts[0].reason == "conflicting_lead_times"


def test_order_independence_conflict_detection() -> None:
    a = _cand(candidate_id="C1", relationship_attributes={"lead_time_days": 10, "lead_time_status": "stated"})
    b = _cand(candidate_id="C2", assertion_id="A2", relationship_attributes={"lead_time_days": 20, "lead_time_status": "stated"})
    c1 = detect_batch_conflicts([a, b])
    c2 = detect_batch_conflicts([b, a])
    assert c1[0].reason == c2[0].reason
    assert set(c1[0].candidate_ids) == set(c2[0].candidate_ids)


def test_heldout_command_refuses(monkeypatch) -> None:
    from supply_chain_kg.evaluation.construction import benchmark as bench

    raised = False
    try:
        bench._refuse_heldout("heldout_test", allow=False)
    except SystemExit:
        raised = True
    assert raised
