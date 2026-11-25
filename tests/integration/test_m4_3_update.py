"""M4.3 authorized incident-status update — T1–T3 demo and focused checks."""

from __future__ import annotations

from copy import deepcopy
from datetime import date

import pytest
from neo4j import Session

from supply_chain_kg import queries
from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.ingestion import IncidentStatusMutationError, ingest_dataset
from supply_chain_kg.knowledge_construction.models import (
    AcceptedCanonicalFact,
    CanonicalCandidateAssertion,
    ConstructionRunResult,
    EndpointResolution,
    PromotionDecision,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.models import (
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    SupplierRecord,
)
from supply_chain_kg.provenance.documentary import build_documentary_provenance
from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_relationship_provenance,
)
from supply_chain_kg.provenance.update import (
    IncidentStatusUpdateError,
    StatusUpdateEvidence,
    UpdateAuthorization,
    get_update_decision,
    update_incident_status,
)
from supply_chain_kg.provenance.write import ingest_dataset_with_provenance

pytestmark = pytest.mark.integration

INC_ID = "INC-M43-001"
FAC_ID = "FAC-M43-001"
SUP_ID = "SUP-M43-001"
ITM_ID = "ITM-M43-001"


@pytest.fixture
def cleared_session(neo4j_available):
    from supply_chain_kg.database import create_driver, ensure_constraints
    from supply_chain_kg.safety import clear_test_graph

    settings = neo4j_available
    driver = create_driver(settings)
    session = driver.session(database=settings.neo4j_database)
    try:
        clear_test_graph(session, settings, require_docker_identity=True)
        ensure_constraints(session)
        yield session
    finally:
        session.close()
        driver.close()


def _base_graph(*, status: IncidentStatus | None = None) -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id=SUP_ID, name="M43 Supplier")],
        facilities=[
            FacilityRecord(
                id=FAC_ID,
                name="M43 Plant",
                country="DE",
                city="Munich",
                supplier_id=SUP_ID,
            )
        ],
        items=[ItemRecord(id=ITM_ID, name="M43 Item", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        incidents=[
            IncidentRecord(
                id=INC_ID,
                type=IncidentType.OUTAGE,
                start_date=date(2026, 5, 1),
                status=status,
                description="Controlled M4.3 demonstration incident",
            )
        ],
        produces=[],
        used_in=[],
        order_items=[],
        incident_facilities=[
            IncidentFacilityRecord(incident_id=INC_ID, facility_id=FAC_ID)
        ],
    )


def _doc(doc_id: str, text: str, title: str) -> Document:
    return Document(
        document_id=doc_id,
        document_type=DocumentType.INCIDENT_REPORT,
        title=title,
        publication_date=date(2026, 5, 2),
        source_name="m4.3-demo",
        text=text,
    )


def _t1_setup(session: Session) -> None:
    """T1: incident + AFFECTS with unknown status and documentary existence evidence."""
    dataset = _base_graph(status=None)
    fact_id = relational_fact_id("AFFECTS", INC_ID, FAC_ID)
    doc = _doc(
        "DOC-M43-T1",
        f"Incident {INC_ID} affected facility {FAC_ID}. Status not yet confirmed.",
        "Initial incident notice",
    )
    cand = CanonicalCandidateAssertion(
        candidate_id="DOC-M43-T1:A1",
        document_id="DOC-M43-T1",
        assertion_id="A1",
        predicate=Predicate.AFFECTS,
        subject=EndpointResolution(
            role="subject",
            entity_type="Incident",
            local_ref_kind="local_event",
            local_ref_id="EV1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id=INC_ID,
        ),
        object=EndpointResolution(
            role="object",
            entity_type="Facility",
            local_ref_kind="mention",
            local_ref_id="M1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id=FAC_ID,
        ),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[
            {
                "quote": f"Incident {INC_ID} affected facility {FAC_ID}",
                "start": 0,
                "end": 40,
            }
        ],
        publication_date=date(2026, 5, 2),
        incident_attributes={
            "type": "outage",
            "start_date": "2026-05-01",
            "status": None,
            "description": "Controlled M4.3 demonstration incident",
        },
        promotion=PromotionDecision(
            candidate_id="DOC-M43-T1:A1",
            primary_disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
            reason_codes=["eligible_novel_affects"],
            eligible_for_materialization=True,
            policy_version="m4.1-promotion-1.0.0",
        ),
        materialization_status="accepted",
    )
    run = ConstructionRunResult(
        run_id="m4.3-t1",
        partition="fixture",
        configuration_id="m4.3-demo",
        extraction_method="controlled",
        linking_method="explicit",
        document_ids=["DOC-M43-T1"],
        candidates=[cand],
        accepted_facts=[
            AcceptedCanonicalFact(
                fact_id=fact_id,
                predicate=Predicate.AFFECTS,
                subject_canonical_id=INC_ID,
                object_canonical_id=FAC_ID,
                incident_attributes={
                    "type": "outage",
                    "start_date": "2026-05-01",
                    "status": None,
                    "description": "Controlled M4.3 demonstration incident",
                },
                supporting_candidate_ids=["DOC-M43-T1:A1"],
            )
        ],
    )
    prov = build_documentary_provenance(run, [doc])
    ingest_dataset_with_provenance(session, dataset, prov)


def _status_evidence(
    *,
    doc_id: str,
    status: IncidentStatus,
    text: str,
) -> StatusUpdateEvidence:
    return StatusUpdateEvidence(
        document=_doc(doc_id, text, f"Status {status.value}"),
        local_assertion_id="A1",
        incident_id=INC_ID,
        asserted_status=status,
        evidence_spans=[{"quote": status.value, "start": text.find(status.value), "end": text.find(status.value) + len(status.value)}],
    )


def test_t1_t2_t3_authorized_status_lifecycle(cleared_session: Session) -> None:
    """Controlled demonstration: unknown → open → resolved with provenance."""
    _t1_setup(cleared_session)

    # T1 checks
    row = cleared_session.run(
        "MATCH (inc:Incident {id: $id}) RETURN inc.status AS status",
        id=INC_ID,
    ).single()
    assert row["status"] is None
    fact_id = relational_fact_id("AFFECTS", INC_ID, FAC_ID)
    rel = get_relationship_provenance(cleared_session, fact_id=fact_id)
    assert rel["found"]
    assert any(a["document_id"] == "DOC-M43-T1" for a in rel["supporting_assertions"])
    unknown = get_attribute_provenance(
        cleared_session, owner_kind="entity", owner_id=INC_ID, attribute_name="status"
    )
    assert unknown["canonical_value"] is None
    assert unknown["status"] == "unknown"

    # T2 enrichment unknown → open
    auth_open = UpdateAuthorization(
        authorization_id="auth-m43-open",
        authorized_by="owner",
        reason="Trusted closure of unknown status from DOC-M43-T2",
    )
    r2 = update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        evidence=_status_evidence(
            doc_id="DOC-M43-T2",
            status=IncidentStatus.OPEN,
            text=f"Incident {INC_ID} is open and ongoing.",
        ),
        authorization=auth_open,
    )
    assert r2.applied and not r2.idempotent_replay
    status_row = cleared_session.run(
        "MATCH (inc:Incident {id: $id}) RETURN inc.status AS status", id=INC_ID
    ).single()
    assert status_row["status"] == "open"
    open_prov = get_attribute_provenance(
        cleared_session, owner_kind="entity", owner_id=INC_ID, attribute_name="status"
    )
    assert open_prov["canonical_value"] == "open"
    assert len(open_prov["canonical_support"]) == 1
    assert open_prov["canonical_support"][0]["value"] == "open"
    assert any(
        e.get("document_id") == "DOC-M43-T2"
        for e in open_prov["canonical_support"][0]["decision_evidence"]
    )
    # Original relationship evidence preserved
    assert get_relationship_provenance(cleared_session, fact_id=fact_id)["found"]
    affects = cleared_session.run(
        """
        MATCH (:Incident {id: $inc})-[:AFFECTS]->(:Facility {id: $fac})
        RETURN count(*) AS c
        """,
        inc=INC_ID,
        fac=FAC_ID,
    ).single()["c"]
    assert affects == 1

    # T3 revision open → resolved
    auth_res = UpdateAuthorization(
        authorization_id="auth-m43-resolved",
        authorized_by="owner",
        reason="Trusted resolution notice DOC-M43-T3",
    )
    r3 = update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=IncidentStatus.OPEN,
        new_status=IncidentStatus.RESOLVED,
        evidence=_status_evidence(
            doc_id="DOC-M43-T3",
            status=IncidentStatus.RESOLVED,
            text=f"Incident {INC_ID} has been resolved.",
        ),
        authorization=auth_res,
    )
    assert r3.applied
    assert r3.previous_status == "open"
    assert r3.new_status == "resolved"
    decision = get_update_decision(cleared_session, r3.decision_uid)
    assert decision is not None
    assert decision["previous_value"] == "open"
    assert decision["new_value"] == "resolved"
    assert decision["update_attribute"] == "status"

    resolved_prov = get_attribute_provenance(
        cleared_session, owner_kind="entity", owner_id=INC_ID, attribute_name="status"
    )
    assert resolved_prov["canonical_value"] == "resolved"
    assert all(v["value"] == "resolved" for v in resolved_prov["canonical_support"])
    assert any(v["value"] == "open" for v in resolved_prov["alternate_claims"])
    # Open evidence must not appear in canonical_support
    for v in resolved_prov["canonical_support"]:
        docs = {e.get("document_id") for e in v["decision_evidence"]}
        assert "DOC-M43-T2" not in docs
        assert "DOC-M43-T3" in docs

    # Historical AFFECTS + structural query semantics
    assert (
        cleared_session.run(
            "MATCH (:Incident {id:$i})-[:AFFECTS]->(:Facility {id:$f}) RETURN count(*) AS c",
            i=INC_ID,
            f=FAC_ID,
        ).single()["c"]
        == 1
    )
    # Q4 still finds the incident structurally (no pending orders in this fixture).
    q4 = queries.order_exposure(cleared_session, INC_ID, max_depth=3)
    assert q4["found"] is True


def test_update_validation_failures_are_atomic(cleared_session: Session) -> None:
    _t1_setup(cleared_session)
    baseline = cleared_session.run(
        "MATCH (n) RETURN count(n) AS c"
    ).single()["c"]
    auth = UpdateAuthorization(
        authorization_id="auth-fail",
        authorized_by="owner",
        reason="attempt",
    )
    good_ev = _status_evidence(
        doc_id="DOC-M43-OK",
        status=IncidentStatus.OPEN,
        text=f"{INC_ID} is open.",
    )

    with pytest.raises(IncidentStatusUpdateError, match="unknown incident"):
        update_incident_status(
            cleared_session,
            incident_id="INC-DOES-NOT-EXIST",
            expected_status=None,
            new_status=IncidentStatus.OPEN,
            evidence=StatusUpdateEvidence(
                document=good_ev.document,
                local_assertion_id="A1",
                incident_id="INC-DOES-NOT-EXIST",
                asserted_status=IncidentStatus.OPEN,
                evidence_spans=good_ev.evidence_spans,
            ),
            authorization=auth,
        )

    with pytest.raises(IncidentStatusUpdateError, match="precondition"):
        update_incident_status(
            cleared_session,
            incident_id=INC_ID,
            expected_status=IncidentStatus.OPEN,  # actually unknown
            new_status=IncidentStatus.RESOLVED,
            evidence=_status_evidence(
                doc_id="DOC-M43-BAD-EXP",
                status=IncidentStatus.RESOLVED,
                text=f"{INC_ID} resolved.",
            ),
            authorization=auth,
        )

    with pytest.raises(IncidentStatusUpdateError, match="spans"):
        update_incident_status(
            cleared_session,
            incident_id=INC_ID,
            expected_status=None,
            new_status=IncidentStatus.OPEN,
            evidence=StatusUpdateEvidence(
                document=_doc("DOC-M43-NOEV", "x", "x"),
                local_assertion_id="A1",
                incident_id=INC_ID,
                asserted_status=IncidentStatus.OPEN,
                evidence_spans=[],
            ),
            authorization=auth,
        )

    with pytest.raises(IncidentStatusUpdateError, match="authorization"):
        UpdateAuthorization(authorization_id="", authorized_by="o", reason="r")

    after = cleared_session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
    assert after == baseline
    status = cleared_session.run(
        "MATCH (inc:Incident {id:$id}) RETURN inc.status AS status", id=INC_ID
    ).single()["status"]
    assert status is None


def test_idempotence_and_no_silent_revert(cleared_session: Session) -> None:
    _t1_setup(cleared_session)
    auth_open = UpdateAuthorization(
        authorization_id="auth-m43-open",
        authorized_by="owner",
        reason="open",
    )
    ev_open = _status_evidence(
        doc_id="DOC-M43-T2",
        status=IncidentStatus.OPEN,
        text=f"{INC_ID} is open.",
    )
    r1 = update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        evidence=ev_open,
        authorization=auth_open,
    )
    assert r1.applied
    r1b = update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        evidence=ev_open,
        authorization=auth_open,
    )
    assert r1b.idempotent_replay and not r1b.applied
    n_dec = cleared_session.run(
        "MATCH (d:ProvDecision {decision_uid: $uid}) RETURN count(d) AS c",
        uid=r1.decision_uid,
    ).single()["c"]
    assert n_dec == 1

    update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=IncidentStatus.OPEN,
        new_status=IncidentStatus.RESOLVED,
        evidence=_status_evidence(
            doc_id="DOC-M43-T3",
            status=IncidentStatus.RESOLVED,
            text=f"{INC_ID} resolved.",
        ),
        authorization=UpdateAuthorization(
            authorization_id="auth-m43-resolved",
            authorized_by="owner",
            reason="resolved",
        ),
    )
    # Reapply T2 after T3 — must not revert
    r_old = update_incident_status(
        cleared_session,
        incident_id=INC_ID,
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        evidence=ev_open,
        authorization=auth_open,
    )
    assert r_old.idempotent_replay
    assert (
        cleared_session.run(
            "MATCH (inc:Incident {id:$id}) RETURN inc.status AS status", id=INC_ID
        ).single()["status"]
        == "resolved"
    )


def test_ordinary_ingest_rejects_known_to_known_status_overwrite(
    cleared_session: Session,
) -> None:
    ingest_dataset(cleared_session, _base_graph(status=IncidentStatus.OPEN))
    bad = _base_graph(status=IncidentStatus.RESOLVED)
    with pytest.raises(IncidentStatusMutationError, match="refuses to overwrite"):
        ingest_dataset(cleared_session, bad)
    assert (
        cleared_session.run(
            "MATCH (inc:Incident {id:$id}) RETURN inc.status AS status", id=INC_ID
        ).single()["status"]
        == "open"
    )

    # Unknown→known still allowed via ordinary ingest
    cleared_session.run("MATCH (inc:Incident {id:$id}) REMOVE inc.status", id=INC_ID)
    ingest_dataset(cleared_session, _base_graph(status=IncidentStatus.OPEN))
    assert (
        cleared_session.run(
            "MATCH (inc:Incident {id:$id}) RETURN inc.status AS status", id=INC_ID
        ).single()["status"]
        == "open"
    )

    # Identical re-ingest allowed
    ingest_dataset(cleared_session, _base_graph(status=IncidentStatus.OPEN))

    # Missing incoming still preserves known
    incomplete = deepcopy(_base_graph(status=None))
    ingest_dataset(cleared_session, incomplete)
    assert (
        cleared_session.run(
            "MATCH (inc:Incident {id:$id}) RETURN inc.status AS status", id=INC_ID
        ).single()["status"]
        == "open"
    )


def test_construction_corroboration_does_not_revise_status(cleared_session: Session) -> None:
    """Documentary attribute corroboration alone does not mutate incident status."""
    from supply_chain_kg.knowledge_construction.catalogs import (
        existing_incident_ids,
        existing_operates_index,
        existing_produces_index,
    )
    from supply_chain_kg.knowledge_construction.dataset_build import (
        apply_delta,
        collect_accepted_facts,
    )
    from supply_chain_kg.knowledge_construction.promotion import (
        M4_1_PROMOTION_CONTROLS,
        evaluate_candidate,
    )

    base = _base_graph(status=IncidentStatus.OPEN)
    ingest_dataset(cleared_session, base)

    cand = CanonicalCandidateAssertion(
        candidate_id="DOC-CORR:A1",
        document_id="DOC-CORR",
        assertion_id="A1",
        predicate=Predicate.AFFECTS,
        subject=EndpointResolution(
            role="subject",
            entity_type="Incident",
            local_ref_kind="local_event",
            local_ref_id="EV1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id=INC_ID,
        ),
        object=EndpointResolution(
            role="object",
            entity_type="Facility",
            local_ref_kind="mention",
            local_ref_id="M1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id=FAC_ID,
        ),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "resolved", "start": 0, "end": 8}],
        publication_date=date(2026, 6, 1),
        incident_attributes={
            "type": "outage",
            "start_date": "2026-05-01",
            "status": "resolved",
        },
    )
    # Existing incident id → collision / not an authorized update path
    promo = evaluate_candidate(
        cand,
        base_produces=existing_produces_index(base),
        base_operates=existing_operates_index(base),
        existing_incident_ids=existing_incident_ids(base),
        controls=M4_1_PROMOTION_CONTROLS,
    )
    cand.promotion = promo
    accepted, _ = collect_accepted_facts([cand])
    reconstructed = apply_delta(base, accepted)
    # apply_delta must not change existing incident status
    inc = next(i for i in reconstructed.incidents if i.id == INC_ID)
    assert inc.status == IncidentStatus.OPEN
