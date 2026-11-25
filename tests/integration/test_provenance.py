"""Neo4j provenance persistence and retrieval integration tests."""

from __future__ import annotations

from datetime import date

import pytest
from neo4j import Session

from supply_chain_kg import queries
from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.knowledge_construction.models import (
    AcceptedCanonicalFact,
    CanonicalCandidateAssertion,
    ConstructionRunResult,
    EndpointResolution,
    PromotionDecision,
    ResolutionStatus,
)
from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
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
    ItemCategory,
    ItemRecord,
    ProducesRecord,
    SupplierRecord,
)
from supply_chain_kg.provenance.documentary import (
    build_documentary_provenance,
    merge_provenance_bundles,
)
from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_non_accepted_assertions,
    get_path_provenance,
    get_relationship_provenance,
)
from supply_chain_kg.provenance.structured import build_structured_provenance
from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
from supply_chain_kg.ingestion import ingest_dataset

pytestmark = pytest.mark.integration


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


def test_structured_provenance_all_relationship_types(cleared_session: Session) -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    prov = build_structured_provenance(
        result, sources, resolution=bundle, dataset_id="m2_test"
    )
    stats = ingest_dataset_with_provenance(cleared_session, result.dataset, prov)
    assert stats.facts > 0
    assert stats.source_records > 0

    # PRODUCES with complete key
    prod = get_relationship_provenance(
        cleared_session, predicate="PRODUCES", subject_id="FAC-001", object_id="ITM-001"
    )
    assert prod["found"]
    keys = {r["record_key"] for r in prod["structured_records"]}
    assert "PS-77101:ITM-001" in keys

    # Multi-facility AFFECTS
    af1 = get_relationship_provenance(
        cleared_session, predicate="AFFECTS", subject_id="INC-003", object_id="FAC-001"
    )
    af2 = get_relationship_provenance(
        cleared_session, predicate="AFFECTS", subject_id="INC-003", object_id="FAC-002"
    )
    assert af1["found"] and af2["found"]
    assert any("INC-003:" in r["record_key"] for r in af1["structured_records"])

    # ERP natural keys
    for pred, subj, obj in (
        ("OPERATES", "SUP-001", "FAC-001"),
        ("USED_IN", "ITM-004", "ITM-008"),
        ("REQUIRED_BY", "ITM-012", "ORD-001"),
        ("PLACES", "CUS-001", "ORD-001"),
    ):
        # CUS id may differ - look up from dataset
        if pred == "PLACES":
            order = next(o for o in result.dataset.orders if o.id == "ORD-001")
            subj = order.customer_id
        got = get_relationship_provenance(
            cleared_session, predicate=pred, subject_id=subj, object_id=obj
        )
        assert got["found"], (pred, subj, obj)

    # Lead time attribute from procurement
    fact_id = relational_fact_id("PRODUCES", "FAC-001", "ITM-001")
    lt = get_attribute_provenance(
        cleared_session, owner_kind="fact", owner_id=fact_id, attribute_name="lead_time_days"
    )
    assert lt["found"]
    assert lt["values"][0]["value"] == "14"
    assert lt["values"][0]["structured_evidence"]

    # Incident attributes from risk incident record
    status = get_attribute_provenance(
        cleared_session, owner_kind="entity", owner_id="INC-001", attribute_name="status"
    )
    assert status["found"]
    assert status["values"][0]["value"] == "open"

    # Domain queries unaffected
    q1 = queries.facility_production(cleared_session, "FAC-001")
    assert q1["found"]
    assert any(i["item_id"] == "ITM-001" for i in q1["items"])


def test_m1_synthetic_has_no_structured_provenance(cleared_session: Session) -> None:
    from supply_chain_kg.dataset import load_dataset
    from supply_chain_kg.config import get_settings

    settings = get_settings()
    ds = load_dataset(settings.resolve_data_dir())
    ingest_dataset(cleared_session, ds)
    # No CanonicalFact nodes from synthetic-only ingest
    count = cleared_session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
    assert count == 0
    # Relationships exist without fact_id
    row = cleared_session.run(
        """
        MATCH (:Facility {id: 'FAC-001'})-[r:PRODUCES]->(:Item {id: 'ITM-001'})
        RETURN r.fact_id AS fact_id
        """
    ).single()
    assert row is not None
    assert row["fact_id"] is None


def test_cross_source_and_attribute_split(cleared_session: Session) -> None:
    """Structured + documentary support same PRODUCES; LT only from one doc."""
    # Minimal canonical graph
    dataset = Dataset(
        suppliers=[SupplierRecord(id="SUP-X", name="Sx")],
        facilities=[
            FacilityRecord(
                id="FAC-X", name="Fx", country="DE", city="Berlin", supplier_id="SUP-X"
            )
        ],
        items=[ItemRecord(id="ITM-X", name="Ix", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        incidents=[],
        produces=[ProducesRecord(facility_id="FAC-X", item_id="ITM-X", lead_time_days=15)],
        used_in=[],
        order_items=[],
        incident_facilities=[],
    )
    # Structured-like source record via documentary+manual structured merge:
    from supply_chain_kg.provenance.models import (
        ProvFactRecord,
        ProvenanceBundle,
        ProvSourceRecord,
        ProvSupportLink,
        ProvAttributeFactRecord,
    )
    from supply_chain_kg.provenance.identity import attribute_fact_id, source_record_uid

    fact_id = relational_fact_id("PRODUCES", "FAC-X", "ITM-X")
    structured = ProvenanceBundle(
        facts=[
            ProvFactRecord(
                fact_id=fact_id,
                predicate="PRODUCES",
                subject_id="FAC-X",
                object_id="ITM-X",
                subject_label="Facility",
                object_label="Item",
            )
        ],
        source_records=[
            ProvSourceRecord(
                record_uid=source_record_uid("procurement", "sourcing", "PS-X:ITM-X"),
                source_system="procurement",
                record_type="sourcing",
                record_key="PS-X:ITM-X",
                content_json='{"site_id":"PS-X","item_code":"ITM-X","production_lead_time_days":15}',
            )
        ],
        attribute_facts=[
            ProvAttributeFactRecord(
                attr_fact_id=attribute_fact_id("fact", fact_id, "lead_time_days", "15"),
                owner_kind="fact",
                owner_id=fact_id,
                attribute_name="lead_time_days",
                value="15",
                value_type="int",
            )
        ],
        support_links=[
            ProvSupportLink(
                source_kind="source_record",
                source_id=source_record_uid("procurement", "sourcing", "PS-X:ITM-X"),
                target_kind="fact",
                target_id=fact_id,
            ),
            ProvSupportLink(
                source_kind="source_record",
                source_id=source_record_uid("procurement", "sourcing", "PS-X:ITM-X"),
                target_kind="attribute",
                target_id=attribute_fact_id("fact", fact_id, "lead_time_days", "15"),
                contributed_attributes_json='["lead_time_days"]',
            ),
        ],
        relationship_fact_bindings=[(fact_id, "PRODUCES", "FAC-X", "ITM-X")],
    )

    def _ep(role, etype, cid):
        return EndpointResolution(
            role=role,
            entity_type=etype,
            local_ref_kind="mention",
            local_ref_id="M1",
            resolution_status=ResolutionStatus.ACCEPTED,
            canonical_id=cid,
        )

    a_no_lt = CanonicalCandidateAssertion(
        candidate_id="DOC-A:A1",
        document_id="DOC-A",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subject=_ep("subject", "Facility", "FAC-X"),
        object=_ep("object", "Item", "ITM-X"),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "FAC-X produces ITM-X", "start": 0, "end": 18}],
        publication_date=date(2026, 1, 1),
        relationship_attributes={"lead_time_days": None, "lead_time_status": "missing"},
        promotion=PromotionDecision(
            candidate_id="DOC-A:A1",
            primary_disposition=IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
            eligible_for_materialization=False,
        ),
        materialization_status="corroboration_only",
    )
    b_lt = CanonicalCandidateAssertion(
        candidate_id="DOC-B:A1",
        document_id="DOC-B",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subject=_ep("subject", "Facility", "FAC-X"),
        object=_ep("object", "Item", "ITM-X"),
        polarity=Polarity.POSITIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "lead time 15 days", "start": 0, "end": 16}],
        publication_date=date(2026, 1, 2),
        relationship_attributes={"lead_time_days": 15, "lead_time_status": "stated"},
        promotion=PromotionDecision(
            candidate_id="DOC-B:A1",
            primary_disposition=IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
            eligible_for_materialization=False,
        ),
        materialization_status="corroboration_only",
    )
    neg = CanonicalCandidateAssertion(
        candidate_id="DOC-N:A1",
        document_id="DOC-N",
        assertion_id="A1",
        predicate=Predicate.PRODUCES,
        subject=_ep("subject", "Facility", "FAC-X"),
        object=_ep("object", "Item", "ITM-X"),
        polarity=Polarity.NEGATIVE,
        modality=Modality.ASSERTED,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        evidence_refs=[{"quote": "does not produce", "start": 0, "end": 16}],
        publication_date=date(2026, 1, 3),
        relationship_attributes={"lead_time_status": "missing"},
        promotion=PromotionDecision(
            candidate_id="DOC-N:A1",
            primary_disposition=IntegrationDisposition.NEGATIVE_ASSERTION,
            eligible_for_materialization=False,
        ),
        materialization_status="withheld",
    )
    run = ConstructionRunResult(
        run_id="cross",
        partition="fixture",
        configuration_id="test",
        extraction_method="fixture",
        linking_method="fixture",
        candidates=[a_no_lt, b_lt, neg],
        accepted_facts=[
            AcceptedCanonicalFact(
                fact_id=fact_id,
                predicate=Predicate.PRODUCES,
                subject_canonical_id="FAC-X",
                object_canonical_id="ITM-X",
                relationship_attributes={"lead_time_days": 15},
            )
        ],
    )
    docs = [
        Document(
            document_id="DOC-A",
            document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
            title="A",
            publication_date=date(2026, 1, 1),
            source_name="t",
            text="FAC-X produces ITM-X.",
        ),
        Document(
            document_id="DOC-B",
            document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
            title="B",
            publication_date=date(2026, 1, 2),
            source_name="t",
            text="FAC-X produces ITM-X with lead time 15 days.",
        ),
        Document(
            document_id="DOC-N",
            document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
            title="N",
            publication_date=date(2026, 1, 3),
            source_name="t",
            text="FAC-X does not produce ITM-X.",
        ),
    ]
    documentary = build_documentary_provenance(run, docs)
    merged = merge_provenance_bundles(structured, documentary)

    stats = ingest_dataset_with_provenance(cleared_session, dataset, merged)
    stats2 = ingest_dataset_with_provenance(cleared_session, dataset, merged)
    assert stats.facts == stats2.facts
    # One PRODUCES edge
    c = cleared_session.run(
        "MATCH ()-[r:PRODUCES]->() RETURN count(r) AS c"
    ).single()["c"]
    assert c == 1
    facts = cleared_session.run(
        "MATCH (f:CanonicalFact {fact_id: $fid}) RETURN count(f) AS c", fid=fact_id
    ).single()["c"]
    assert facts == 1

    rel = get_relationship_provenance(cleared_session, fact_id=fact_id)
    assert len(rel["supporting_assertions"]) == 2  # DOC-A and DOC-B
    assert len(rel["structured_records"]) == 1

    lt = get_attribute_provenance(
        cleared_session, owner_kind="fact", owner_id=fact_id, attribute_name="lead_time_days"
    )
    assert lt["found"]
    # Documentary LT support only from DOC-B; structured also supports 15
    decision_docs = {
        e.get("document_id")
        for e in lt["values"][0]["decision_evidence"]
        if e.get("document_id")
    }
    assert decision_docs == {"DOC-B"}
    assert lt["values"][0]["structured_evidence"]

    non = get_non_accepted_assertions(cleared_session, fact_id=fact_id)
    assert any(a["support_role"] == "negative" for a in non["assertions"])


def test_idempotent_provenance_and_path_helper(cleared_session: Session) -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    prov = build_structured_provenance(result, sources, resolution=bundle)
    ingest_dataset_with_provenance(cleared_session, result.dataset, prov)
    ingest_dataset_with_provenance(cleared_session, result.dataset, prov)
    n_facts = cleared_session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
    n_src = cleared_session.run("MATCH (s:ProvSourceRecord) RETURN count(s) AS c").single()["c"]
    ingest_dataset_with_provenance(cleared_session, result.dataset, prov)
    assert (
        cleared_session.run("MATCH (f:CanonicalFact) RETURN count(f) AS c").single()["c"]
        == n_facts
    )
    assert (
        cleared_session.run("MATCH (s:ProvSourceRecord) RETURN count(s) AS c").single()["c"]
        == n_src
    )
    # Provenance labels do not appear in domain Q1
    q1 = queries.facility_production(cleared_session, "FAC-001")
    assert q1["found"]
    path = get_path_provenance(cleared_session, incident_id="INC-001")
    assert path["path_count"] >= 1
    assert path["paths"][0]["affects_provenance"]["found"]
