"""M4.2 documentary provenance builder tests (controlled fixtures)."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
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
from supply_chain_kg.provenance.documentary import build_documentary_provenance
from supply_chain_kg.provenance.identity import relational_fact_id


def _ep(role: str, etype: str, cid: str | None, status: ResolutionStatus) -> EndpointResolution:
    return EndpointResolution(
        role=role,  # type: ignore[arg-type]
        entity_type=etype,
        local_ref_kind="mention" if etype != "Incident" else "local_event",
        local_ref_id="M1" if etype != "Incident" else "EV1",
        resolution_status=status,
        canonical_id=cid,
    )


def _doc(doc_id: str = "DOC-P1") -> Document:
    return Document(
        document_id=doc_id,
        document_type=DocumentType.INCIDENT_REPORT,
        title="Provenance fixture",
        publication_date=date(2026, 1, 1),
        source_name="fixture",
        text="FAC-1 produces ITM-1 with lead time 15 days. FAC-1 produces ITM-1.",
    )


def _cand(
    *,
    doc_id: str,
    assertion_id: str,
    predicate: Predicate,
    subj: EndpointResolution,
    obj: EndpointResolution,
    disposition: IntegrationDisposition,
    eligible: bool,
    status: str = "accepted",
    polarity: Polarity = Polarity.POSITIVE,
    rel_attrs: dict | None = None,
    incident_attrs: dict | None = None,
) -> CanonicalCandidateAssertion:
    return CanonicalCandidateAssertion(
        candidate_id=f"{doc_id}:{assertion_id}",
        document_id=doc_id,
        assertion_id=assertion_id,
        predicate=predicate,
        subject=subj,
        object=obj,
        polarity=polarity,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "produces", "start": 0, "end": 8}],
        publication_date=date(2026, 1, 1),
        relationship_attributes=rel_attrs or {},
        incident_attributes=incident_attrs,
        promotion=PromotionDecision(
            candidate_id=f"{doc_id}:{assertion_id}",
            primary_disposition=disposition,
            reason_codes=["test"],
            eligible_for_materialization=eligible,
            policy_version="m4.1-promotion-1.0.0",
        ),
        materialization_status=status,  # type: ignore[arg-type]
    )


def test_attribute_vs_relationship_evidence_split() -> None:
    """Doc A supports PRODUCES without LT; Doc B supports PRODUCES + LT=15."""
    fac = _ep("subject", "Facility", "FAC-1", ResolutionStatus.ACCEPTED)
    item = _ep("object", "Item", "ITM-1", ResolutionStatus.ACCEPTED)
    a_no_lt = _cand(
        doc_id="DOC-A",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
        eligible=True,
        rel_attrs={"lead_time_days": None, "lead_time_status": "missing"},
    )
    b_with_lt = _cand(
        doc_id="DOC-B",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
        eligible=True,
        rel_attrs={"lead_time_days": 15, "lead_time_status": "stated"},
    )
    fact_id = relational_fact_id("PRODUCES", "FAC-1", "ITM-1")
    run = ConstructionRunResult(
        run_id="t",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        document_ids=["DOC-A", "DOC-B"],
        candidates=[a_no_lt, b_with_lt],
        accepted_facts=[
            AcceptedCanonicalFact(
                fact_id=fact_id,
                predicate=Predicate.PRODUCES,
                subject_canonical_id="FAC-1",
                object_canonical_id="ITM-1",
                relationship_attributes={"lead_time_days": 15},
                supporting_candidate_ids=["DOC-A:A1", "DOC-B:A1"],
            )
        ],
    )
    docs = [
        _doc("DOC-A"),
        Document(
            document_id="DOC-B",
            document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
            title="LT",
            publication_date=date(2026, 1, 2),
            source_name="fixture",
            text="FAC-1 produces ITM-1 with lead time 15 days.",
        ),
    ]
    bundle = build_documentary_provenance(run, docs)
    assert len([f for f in bundle.facts if f.fact_id == fact_id]) == 1
    rel_support = [
        l
        for l in bundle.support_links
        if l.target_kind == "fact" and l.target_id == fact_id and l.role == "supports"
    ]
    assert len(rel_support) == 2
    lt_links = [
        l
        for l in bundle.support_links
        if l.target_kind == "attribute" and "lead_time_days" in l.contributed_attributes_json
    ]
    assert len(lt_links) == 1
    assert lt_links[0].source_id == "DEC-DOC-B:A1"


def test_negative_assertion_is_non_supporting() -> None:
    fac = _ep("subject", "Facility", "FAC-1", ResolutionStatus.ACCEPTED)
    item = _ep("object", "Item", "ITM-1", ResolutionStatus.ACCEPTED)
    neg = _cand(
        doc_id="DOC-N",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.NEGATIVE_ASSERTION,
        eligible=False,
        status="withheld",
        polarity=Polarity.NEGATIVE,
        rel_attrs={"lead_time_status": "missing"},
    )
    run = ConstructionRunResult(
        run_id="t",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        candidates=[neg],
    )
    bundle = build_documentary_provenance(run, [_doc("DOC-N")])
    assert bundle.decisions[0].support_role == "negative"
    assert any(l.role == "negative" for l in bundle.support_links)


def test_unresolved_assertion_preserved_without_fact_link() -> None:
    subj = _ep("subject", "Facility", None, ResolutionStatus.UNRESOLVED)
    obj = _ep("object", "Item", None, ResolutionStatus.UNRESOLVED)
    c = _cand(
        doc_id="DOC-U",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=subj,
        obj=obj,
        disposition=IntegrationDisposition.UNRESOLVED_ENTITY,
        eligible=False,
        status="withheld",
        rel_attrs={"lead_time_status": "missing"},
    )
    run = ConstructionRunResult(
        run_id="t",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        candidates=[c],
    )
    bundle = build_documentary_provenance(run, [_doc("DOC-U")])
    assert len(bundle.assertions) == 1
    assert len(bundle.decisions) == 1
    assert bundle.decisions[0].support_role == "unresolved"
    assert not any(l.target_kind == "fact" for l in bundle.support_links)


def test_attribute_conflict_does_not_support_canonical_value() -> None:
    """Conflicting LT claim is non-supporting; no AttributeFact evidence for wrong value."""
    fac = _ep("subject", "Facility", "FAC-1", ResolutionStatus.ACCEPTED)
    item = _ep("object", "Item", "ITM-1", ResolutionStatus.ACCEPTED)
    conflict = _cand(
        doc_id="DOC-CF",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.ATTRIBUTE_CONFLICT,
        eligible=False,
        status="withheld",
        rel_attrs={"lead_time_days": 99, "lead_time_status": "stated"},
    )
    support = _cand(
        doc_id="DOC-OK",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
        eligible=False,
        status="corroboration_only",
        rel_attrs={"lead_time_days": 15, "lead_time_status": "stated"},
    )
    fact_id = relational_fact_id("PRODUCES", "FAC-1", "ITM-1")
    run = ConstructionRunResult(
        run_id="t",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        candidates=[conflict, support],
        accepted_facts=[
            AcceptedCanonicalFact(
                fact_id=fact_id,
                predicate=Predicate.PRODUCES,
                subject_canonical_id="FAC-1",
                object_canonical_id="ITM-1",
                relationship_attributes={"lead_time_days": 15},
            )
        ],
    )
    docs = [_doc("DOC-CF"), _doc("DOC-OK")]
    docs[0] = Document(
        document_id="DOC-CF",
        document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
        title="conflict",
        publication_date=date(2026, 1, 1),
        source_name="fixture",
        text="lead time 99",
    )
    docs[1] = Document(
        document_id="DOC-OK",
        document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
        title="ok",
        publication_date=date(2026, 1, 2),
        source_name="fixture",
        text="lead time 15",
    )
    bundle = build_documentary_provenance(run, docs)
    lt_attrs = [a for a in bundle.attribute_facts if a.attribute_name == "lead_time_days"]
    assert len(lt_attrs) == 1
    assert lt_attrs[0].value == "15"
    assert not any(
        l.target_kind == "attribute" and "99" in l.target_id for l in bundle.support_links
    )
    conflict_dec = next(d for d in bundle.decisions if d.document_id == "DOC-CF")
    assert conflict_dec.support_role == "relates_non_supporting"
    assert '"lead_time_days": 99' in conflict_dec.relationship_attributes_json or (
        '"lead_time_days":99' in conflict_dec.relationship_attributes_json.replace(" ", "")
    )


def test_corroboration_supports_existing_fact() -> None:
    fac = _ep("subject", "Facility", "FAC-1", ResolutionStatus.ACCEPTED)
    item = _ep("object", "Item", "ITM-1", ResolutionStatus.ACCEPTED)
    c = _cand(
        doc_id="DOC-C",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subj=fac,
        obj=item,
        disposition=IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
        eligible=False,
        status="corroboration_only",
        rel_attrs={"lead_time_status": "missing"},
    )
    run = ConstructionRunResult(
        run_id="t",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        candidates=[c],
    )
    bundle = build_documentary_provenance(run, [_doc("DOC-C")])
    fact_id = relational_fact_id("PRODUCES", "FAC-1", "ITM-1")
    assert any(
        l.target_id == fact_id and l.role == "supports" for l in bundle.support_links
    )
