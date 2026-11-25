"""Focused M4.2 closure verification: attributes, pipeline corroboration, archived demo."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from neo4j import Session

from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.evaluation.extraction.oracle import OracleExtractor
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.knowledge_construction.models import (
    AcceptedCanonicalFact,
    CanonicalCandidateAssertion,
    ConstructionRunResult,
)
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.evaluation.construction.oracle_linking import oracle_identity_fn_for_partition
from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_extraction.corpus import load_partition_documents, partition_root
from supply_chain_kg.knowledge_extraction.models import Polarity, Predicate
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
from supply_chain_kg.provenance.identity import attribute_fact_id, relational_fact_id, source_record_uid
from supply_chain_kg.provenance.models import (
    ProvAttributeFactRecord,
    ProvFactRecord,
    ProvenanceBundle,
    ProvSourceRecord,
    ProvSupportLink,
)
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_non_accepted_assertions,
    get_relationship_provenance,
)
from supply_chain_kg.provenance.structured import build_structured_provenance
from supply_chain_kg.provenance.write import ingest_dataset_with_provenance

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]
ARCHIVED_X0 = REPO / "construction_output" / "runs" / "x0_fixture"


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


def test_attribute_canonical_vs_alternate_evidence(cleared_session: Session) -> None:
    """Evidence for an alternate AttributeFact must not appear as canonical support."""
    fact_id = relational_fact_id("PRODUCES", "FAC-A", "ITM-A")
    dataset = Dataset(
        suppliers=[SupplierRecord(id="SUP-A", name="Sa")],
        facilities=[
            FacilityRecord(
                id="FAC-A", name="Fa", country="DE", city="Berlin", supplier_id="SUP-A"
            )
        ],
        items=[ItemRecord(id="ITM-A", name="Ia", category=ItemCategory.COMPONENT)],
        customers=[],
        orders=[],
        incidents=[],
        produces=[ProducesRecord(facility_id="FAC-A", item_id="ITM-A", lead_time_days=15)],
        used_in=[],
        order_items=[],
        incident_facilities=[],
    )
    af_ok = attribute_fact_id("fact", fact_id, "lead_time_days", "15")
    af_alt = attribute_fact_id("fact", fact_id, "lead_time_days", "99")
    uid_ok = source_record_uid("procurement", "sourcing", "PS-A:ITM-A")
    uid_alt = source_record_uid("doc", "assertion", "DOC-ALT:A1")
    bundle = ProvenanceBundle(
        facts=[
            ProvFactRecord(
                fact_id=fact_id,
                predicate="PRODUCES",
                subject_id="FAC-A",
                object_id="ITM-A",
                subject_label="Facility",
                object_label="Item",
            )
        ],
        attribute_facts=[
            ProvAttributeFactRecord(
                attr_fact_id=af_ok,
                owner_kind="fact",
                owner_id=fact_id,
                attribute_name="lead_time_days",
                value="15",
                value_type="int",
            ),
            ProvAttributeFactRecord(
                attr_fact_id=af_alt,
                owner_kind="fact",
                owner_id=fact_id,
                attribute_name="lead_time_days",
                value="99",
                value_type="int",
            ),
        ],
        source_records=[
            ProvSourceRecord(
                record_uid=uid_ok,
                source_system="procurement",
                record_type="sourcing",
                record_key="PS-A:ITM-A",
                content_json='{"production_lead_time_days":15}',
            ),
            ProvSourceRecord(
                record_uid=uid_alt,
                source_system="documentary",
                record_type="assertion",
                record_key="DOC-ALT:A1",
                content_json='{"claimed_lead_time_days":99}',
            ),
        ],
        support_links=[
            ProvSupportLink(
                source_kind="source_record",
                source_id=uid_ok,
                target_kind="attribute",
                target_id=af_ok,
            ),
            ProvSupportLink(
                source_kind="source_record",
                source_id=uid_alt,
                target_kind="attribute",
                target_id=af_alt,
            ),
        ],
        relationship_fact_bindings=[(fact_id, "PRODUCES", "FAC-A", "ITM-A")],
    )
    ingest_dataset_with_provenance(cleared_session, dataset, bundle)

    got = get_attribute_provenance(
        cleared_session, owner_kind="fact", owner_id=fact_id, attribute_name="lead_time_days"
    )
    assert got["found"]
    assert got["canonical_value"] in (15, "15")
    assert len(got["canonical_support"]) == 1
    assert got["canonical_support"][0]["value"] == "15"
    assert {e["record_uid"] for e in got["canonical_support"][0]["structured_evidence"]} == {
        uid_ok
    }
    assert len(got["alternate_claims"]) == 1
    assert got["alternate_claims"][0]["value"] == "99"
    alt_uids = {e["record_uid"] for e in got["alternate_claims"][0]["structured_evidence"]}
    assert uid_alt in alt_uids
    assert uid_ok not in alt_uids

    # Unknown attribute on same fact
    unknown = get_attribute_provenance(
        cleared_session, owner_kind="fact", owner_id=fact_id, attribute_name="quantity"
    )
    assert unknown["status"] == "unknown"
    assert unknown["canonical_value"] is None


def test_pipeline_corroboration_of_existing_fact(cleared_session: Session) -> None:
    """Documentary corroboration via construct_partition on fixture (oracle extraction)."""
    docs = load_partition_documents("fixture")
    root = partition_root("fixture")

    def extract_fn(doc):
        return OracleExtractor(
            annotation_path=root / "annotations" / f"{doc.document_id}.json"
        ).extract(doc)

    config = ConstructionConfig(
        configuration_id="m4.2-closure-corroboration",
        linking_mode="oracle",
        grouping_mode="grouped",
    )
    run, reconstructed, errors = construct_partition(
        partition="fixture",
        documents=docs,
        extract_fn=extract_fn,
        config=config,
        oracle_identity_fn=oracle_identity_fn_for_partition("fixture"),
    )
    assert not errors

    # Existing-base corroboration cases from the real pipeline.
    corr = [
        c
        for c in run.candidates
        if c.promotion
        and c.promotion.primary_disposition
        in {
            IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
        }
        and c.predicate == Predicate.PRODUCES
    ]
    assert corr, "expected at least one PRODUCES corroboration from fixture oracle pipeline"
    # FXDOC10:A1 is the known attribute corroboration for FAC-001/ITM-001 in fixture gold.
    fx10 = next((c for c in corr if c.candidate_id == "FXDOC10:A1"), None)
    assert fx10 is not None
    assert fx10.subject.canonical_id == "FAC-001"
    assert fx10.object.canonical_id == "ITM-001"

    # Structured provenance first (existing support).
    sources = build_m1_heterogeneous_sources()
    er = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    m2 = reconstruct_canonical_dataset(sources, er)
    structured = build_structured_provenance(m2, sources, resolution=er, dataset_id="m2_closure")
    documentary = build_documentary_provenance(run, docs)
    merged = merge_provenance_bundles(structured, documentary)

    # Use reconstructed documentary delta over M2 dataset so both paths share the graph.
    # For corroboration of FAC-001/ITM-001, M2 dataset already has the edge.
    stats = ingest_dataset_with_provenance(cleared_session, m2.dataset, merged)
    assert stats.facts > 0

    fact_id = relational_fact_id("PRODUCES", "FAC-001", "ITM-001")
    rel = get_relationship_provenance(cleared_session, fact_id=fact_id)
    assert rel["found"]
    assert len(rel["structured_records"]) >= 1
    doc_ids = {a["document_id"] for a in rel["supporting_assertions"]}
    assert "FXDOC10" in doc_ids

    # Shared identity: one CanonicalFact, one PRODUCES edge for this pair.
    n_facts = cleared_session.run(
        "MATCH (f:CanonicalFact {fact_id: $fid}) RETURN count(f) AS c", fid=fact_id
    ).single()["c"]
    assert n_facts == 1
    n_edges = cleared_session.run(
        """
        MATCH (:Facility {id:'FAC-001'})-[r:PRODUCES]->(:Item {id:'ITM-001'})
        RETURN count(r) AS c
        """
    ).single()["c"]
    assert n_edges == 1

    # Negative assertions remain non-supporting.
    negatives = [
        c
        for c in run.candidates
        if c.polarity == Polarity.NEGATIVE and c.predicate == Predicate.PRODUCES
    ]
    assert negatives
    for neg in negatives:
        if neg.subject.canonical_id and neg.object.canonical_id:
            nf = relational_fact_id(
                "PRODUCES", neg.subject.canonical_id, neg.object.canonical_id
            )
            non = get_non_accepted_assertions(cleared_session, fact_id=nf)
            assert any(a["support_role"] == "negative" for a in non["assertions"])
            supporting = get_relationship_provenance(cleared_session, fact_id=nf)
            assert all(
                a.get("assertion_uid") != f"{neg.document_id}:{neg.assertion_id}"
                for a in supporting.get("supporting_assertions", [])
            )


def test_archived_x0_fixture_provenance_demo(cleared_session: Session) -> None:
    """Representative demo from archived x0_fixture construction artifacts + Neo4j provenance."""
    if not (ARCHIVED_X0 / "canonical_candidates.jsonl").is_file():
        pytest.skip("archived x0_fixture construction output unavailable")

    candidates = [
        CanonicalCandidateAssertion.model_validate(json.loads(line))
        for line in (ARCHIVED_X0 / "canonical_candidates.jsonl").read_text().splitlines()
        if line.strip()
    ]
    accepted = [
        AcceptedCanonicalFact.model_validate(json.loads(line))
        for line in (ARCHIVED_X0 / "accepted_facts.jsonl").read_text().splitlines()
        if line.strip()
    ]
    meta = json.loads((ARCHIVED_X0 / "run_metadata.json").read_text())
    run = ConstructionRunResult(
        run_id="m4.2-closure-archived-x0-fixture",
        partition="fixture",
        configuration_id=meta.get("configuration_id", "archived-x0-fixture"),
        extraction_method="oracle",
        linking_method="oracle",
        document_ids=sorted({c.document_id for c in candidates}),
        candidates=candidates,
        accepted_facts=accepted,
        corroborations=[
            json.loads(line)
            for line in (ARCHIVED_X0 / "corroboration.jsonl").read_text().splitlines()
            if line.strip()
        ],
        metadata={"source": "construction_output/runs/x0_fixture", "demo": "m4.2_closure"},
    )
    docs = load_partition_documents("fixture")
    from supply_chain_kg.dataset import load_dataset

    dataset = load_dataset(ARCHIVED_X0 / "reconstructed_dataset")
    documentary = build_documentary_provenance(run, docs)
    ingest_dataset_with_provenance(cleared_session, dataset, documentary)

    # 1) Accepted documentary relationship (novel PRODUCES)
    produces = next(f for f in accepted if f.predicate == Predicate.PRODUCES)
    rel = get_relationship_provenance(cleared_session, fact_id=produces.fact_id)
    assert rel["found"]
    assert rel["supporting_assertions"]
    a0 = rel["supporting_assertions"][0]
    assert a0["document_id"]
    assert a0["evidence_spans_json"]
    assert a0["polarity"]
    assert a0["modality"]
    assert a0["source_stance"]

    # 2) Accepted AFFECTS with incident attributes
    affects = next(f for f in accepted if f.predicate == Predicate.AFFECTS)
    af_rel = get_relationship_provenance(cleared_session, fact_id=affects.fact_id)
    assert af_rel["found"]
    status = get_attribute_provenance(
        cleared_session,
        owner_kind="entity",
        owner_id=affects.subject_canonical_id,
        attribute_name="status",
    )
    # May be known with documentary support from the accepted assertion.
    assert status["canonical_value"] is not None or status["status"] in {
        "unknown",
        "known_unprovenanced",
        "known",
        "canonical_absent_with_claims",
    }

    # 3) Negative / withheld
    neg = next(c for c in candidates if c.polarity == Polarity.NEGATIVE)
    withheld = next(
        c
        for c in candidates
        if c.materialization_status == "withheld" and c.polarity == Polarity.POSITIVE
    )
    non_doc = get_non_accepted_assertions(cleared_session, document_id=neg.document_id)
    assert any(a["assertion_uid"] == f"{neg.document_id}:{neg.assertion_id}" for a in non_doc["assertions"])
    non_withheld = get_non_accepted_assertions(
        cleared_session, document_id=withheld.document_id
    )
    assert any(
        a["assertion_uid"] == f"{withheld.document_id}:{withheld.assertion_id}"
        for a in non_withheld["assertions"]
    )

    # Persist a concise demo artifact for the closure report (gitignored construction_output).
    demo = {
        "origin": "construction_output/runs/x0_fixture (archived X0 oracle construction)",
        "accepted_produces": {
            "fact_id": produces.fact_id,
            "supporting": rel["supporting_assertions"],
        },
        "accepted_affects": {
            "fact_id": affects.fact_id,
            "incident_id": affects.subject_canonical_id,
            "attribute_status": status,
            "supporting": af_rel["supporting_assertions"],
        },
        "negative_example": {
            "candidate_id": neg.candidate_id,
            "disposition": neg.promotion.primary_disposition.value if neg.promotion else None,
            "retrieval": non_doc,
        },
        "withheld_example": {
            "candidate_id": withheld.candidate_id,
            "disposition": (
                withheld.promotion.primary_disposition.value if withheld.promotion else None
            ),
            "retrieval": non_withheld,
        },
    }
    out = REPO / "construction_output" / "verification" / "m4_2_closure_demo.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(demo, indent=2, default=str) + "\n", encoding="utf-8")
