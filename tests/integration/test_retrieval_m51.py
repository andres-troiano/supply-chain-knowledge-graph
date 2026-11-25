"""M5.1 structured retrieval integration tests (isolated neo4j-test)."""

from __future__ import annotations

from datetime import date

import pytest
from neo4j import Session

from supply_chain_kg import queries
from supply_chain_kg.ingestion import ingest_dataset
from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    OrderStatus,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
from supply_chain_kg.retrieval import (
    ContextLimits,
    retrieve_direct_dependencies,
    retrieve_entity,
    retrieve_exposed_customers,
    retrieve_exposed_orders,
    retrieve_facility_production,
    retrieve_fact_evidence,
    retrieve_single_sourced_items,
    retrieve_transitive_dependencies,
    retrieve_alternative_sources,
)
from supply_chain_kg.retrieval.api import retrieve
from supply_chain_kg.retrieval.models import RetrievalOperation
from tests.fixtures import ground_truth as gt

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


def _diamond_dataset() -> Dataset:
    """Incident → FAC → leaf; diamond BOM leaf→L/R→root; root REQUIRED_BY one order."""
    return Dataset(
        suppliers=[SupplierRecord(id="DSUP-1", name="Diamond Supplier")],
        facilities=[
            FacilityRecord(
                id="DFAC-1",
                name="Diamond Plant",
                country="DE",
                city="Berlin",
                supplier_id="DSUP-1",
            ),
            FacilityRecord(
                id="DFAC-2",
                name="Alt Plant",
                country="DE",
                city="Hamburg",
                supplier_id="DSUP-1",
            ),
        ],
        items=[
            ItemRecord(id="DITM-LEAF", name="Leaf", category=ItemCategory.COMPONENT),
            ItemRecord(id="DITM-L", name="Left", category=ItemCategory.SUBASSEMBLY),
            ItemRecord(id="DITM-R", name="Right", category=ItemCategory.SUBASSEMBLY),
            ItemRecord(id="DITM-ROOT", name="Root", category=ItemCategory.FINISHED_PRODUCT),
            ItemRecord(id="DITM-SOLO", name="Solo", category=ItemCategory.COMPONENT),
        ],
        customers=[CustomerRecord(id="DCUS-1", name="Diamond Customer")],
        orders=[
            OrderRecord(
                id="DORD-1",
                customer_id="DCUS-1",
                status=OrderStatus.PENDING,
                due_date=date(2026, 6, 1),
            )
        ],
        incidents=[
            IncidentRecord(
                id="DINC-1",
                type=IncidentType.OUTAGE,
                start_date=date(2026, 1, 1),
                status=IncidentStatus.OPEN,
                description="Diamond fixture outage",
            )
        ],
        produces=[
            ProducesRecord(facility_id="DFAC-1", item_id="DITM-LEAF", lead_time_days=7),
            ProducesRecord(facility_id="DFAC-1", item_id="DITM-SOLO", lead_time_days=None),
            ProducesRecord(facility_id="DFAC-2", item_id="DITM-LEAF", lead_time_days=10),
        ],
        used_in=[
            UsedInRecord(constituent_item_id="DITM-LEAF", parent_item_id="DITM-L", quantity=1),
            UsedInRecord(constituent_item_id="DITM-LEAF", parent_item_id="DITM-R", quantity=1),
            UsedInRecord(constituent_item_id="DITM-L", parent_item_id="DITM-ROOT", quantity=1),
            UsedInRecord(constituent_item_id="DITM-R", parent_item_id="DITM-ROOT", quantity=1),
        ],
        order_items=[OrderItemRecord(order_id="DORD-1", item_id="DITM-ROOT", quantity=1)],
        incident_facilities=[IncidentFacilityRecord(incident_id="DINC-1", facility_id="DFAC-1")],
    )


def test_entity_retrieval_found_and_missing(neo4j_session: Session) -> None:
    found = retrieve_entity(neo4j_session, entity_type="Facility", entity_id="FAC-001")
    assert found.answer.found is True
    assert found.answer.payload["attributes"]["name"]
    missing = retrieve_entity(neo4j_session, entity_type="Facility", entity_id="FAC-MISSING")
    assert missing.answer.found is False
    assert missing.to_dict()["answer"]["found"] is False


def test_q1_q7_answers_match_domain_queries(neo4j_session: Session) -> None:
    q1 = retrieve_facility_production(neo4j_session, "FAC-001", context_limits=ContextLimits(include_provenance=False))
    assert [i["item_id"] for i in q1.answer.payload["items"]] == gt.FAC_001_PRODUCED_ITEMS

    q2 = retrieve_direct_dependencies(neo4j_session, "ITM-004", context_limits=ContextLimits(include_provenance=False))
    assert q2.answer.payload["parent_ids"] == gt.ITM_004_DIRECT_PARENTS

    q3 = retrieve_transitive_dependencies(
        neo4j_session, "ITM-004", max_bom_depth=10, context_limits=ContextLimits(include_paths=False)
    )
    assert q3.answer.payload["dependent_ids"] == gt.ITM_004_TRANSITIVE_DEPENDENTS

    q4 = retrieve_exposed_orders(
        neo4j_session, "INC-001", max_bom_depth=10, context_limits=ContextLimits(include_paths=False)
    )
    assert q4.answer.payload["order_ids"] == gt.INC_001_EXPOSED_PENDING_ORDERS

    q5 = retrieve_exposed_customers(
        neo4j_session, "INC-001", max_bom_depth=10, context_limits=ContextLimits(include_paths=False)
    )
    assert q5.answer.payload["unique_customer_ids"] == gt.INC_001_EXPOSED_CUSTOMERS
    assert q5.answer.payload["q4_order_ids_match"] is True

    q6 = retrieve_alternative_sources(neo4j_session, "INC-001", context_limits=ContextLimits(include_provenance=False))
    assert q6.answer.found is True
    domain = queries.alternative_sources(neo4j_session, "INC-001")
    assert len(q6.answer.payload["items"]) == len(domain["items"])

    q7 = retrieve_single_sourced_items(neo4j_session, context_limits=ContextLimits(include_provenance=False))
    domain7 = queries.single_source_items(neo4j_session)
    assert q7.answer.payload["item_ids"] == [i["item_id"] for i in domain7["items"]]


def test_answer_independent_of_context_limits(neo4j_session: Session) -> None:
    a = retrieve_exposed_orders(
        neo4j_session,
        "INC-001",
        max_bom_depth=10,
        context_limits=ContextLimits(include_paths=False, include_provenance=False),
    )
    b = retrieve_exposed_orders(
        neo4j_session,
        "INC-001",
        max_bom_depth=10,
        context_limits=ContextLimits(
            include_paths=True,
            include_provenance=False,
            max_explained_entities=1,
            max_paths_per_entity=2,
        ),
    )
    c = retrieve_exposed_orders(
        neo4j_session,
        "INC-001",
        max_bom_depth=10,
        context_limits=ContextLimits(
            include_paths=True,
            include_provenance=False,
            max_explained_entities=10,
            max_paths_per_entity=1,
        ),
    )
    assert a.answer.payload["order_ids"] == b.answer.payload["order_ids"] == c.answer.payload["order_ids"]
    assert a.answer.payload["distinct_order_count"] == b.answer.payload["distinct_order_count"]
    assert b.coverage.answer_entities_with_paths == 1
    assert b.coverage.context_truncated is True
    assert c.coverage.supporting_paths_returned >= 1
    assert b.coverage.supporting_paths_exhaustive is False


def test_depth_bound_changes_reachability_not_just_explanations(neo4j_session: Session) -> None:
    shallow = retrieve_exposed_orders(
        neo4j_session, "INC-001", max_bom_depth=0, context_limits=ContextLimits(include_paths=False)
    )
    deep = retrieve_exposed_orders(
        neo4j_session, "INC-001", max_bom_depth=10, context_limits=ContextLimits(include_paths=False)
    )
    assert "ORD-010" in shallow.answer.payload["order_ids"]
    assert "ORD-001" not in shallow.answer.payload["order_ids"]
    assert "ORD-001" in deep.answer.payload["order_ids"]
    assert shallow.coverage.max_bom_depth == 0
    assert deep.coverage.max_bom_depth == 10


def test_path_connectivity_and_determinism(neo4j_session: Session) -> None:
    r1 = retrieve_exposed_orders(
        neo4j_session,
        "INC-001",
        max_bom_depth=10,
        context_limits=ContextLimits(max_explained_entities=2, max_paths_per_entity=1, include_provenance=False),
    )
    r2 = retrieve_exposed_orders(
        neo4j_session,
        "INC-001",
        max_bom_depth=10,
        context_limits=ContextLimits(max_explained_entities=2, max_paths_per_entity=1, include_provenance=False),
    )
    assert [p.path_id for p in r1.context.paths] == [p.path_id for p in r2.context.paths]
    for path in r1.context.paths:
        assert len(path.node_ids) == len(path.hops) + 1
        for i, hop in enumerate(path.hops):
            assert hop.from_id == path.node_ids[i]
            assert hop.to_id == path.node_ids[i + 1]


def test_unprovenanced_relationship_still_retrievable(cleared_session: Session) -> None:
    from supply_chain_kg.dataset import load_dataset
    from supply_chain_kg.config import get_settings

    ds = load_dataset(get_settings().resolve_data_dir())
    ingest_dataset(cleared_session, ds)
    result = retrieve_facility_production(
        cleared_session, "FAC-001", context_limits=ContextLimits(include_provenance=True)
    )
    assert result.answer.found
    assert result.context.facts
    # Edges exist; CanonicalFact / provenance may be absent
    assert any(f.relationship_exists for f in result.context.facts.values())
    assert result.coverage.provenance_availability in {"none", "partial"}
    evid = retrieve_fact_evidence(
        cleared_session,
        predicate="PRODUCES",
        subject_id="FAC-001",
        object_id="ITM-001",
        include_non_accepted=False,
    )
    assert evid["answer"]["payload"]["edge"]["exists"] is True
    assert evid["coverage"]["provenance_availability"] in {"none", "partial", "not_applicable"}


def test_diamond_converging_paths(cleared_session: Session) -> None:
    ingest_dataset(cleared_session, _diamond_dataset())
    # Distinct order count is 1 despite two BOM routes
    domain = queries.order_exposure(cleared_session, "DINC-1", max_depth=5)
    assert [o["order_id"] for o in domain["orders"]] == ["DORD-1"]

    one = retrieve_exposed_orders(
        cleared_session,
        "DINC-1",
        max_bom_depth=5,
        context_limits=ContextLimits(max_explained_entities=1, max_paths_per_entity=1, include_provenance=False),
    )
    two = retrieve_exposed_orders(
        cleared_session,
        "DINC-1",
        max_bom_depth=5,
        context_limits=ContextLimits(max_explained_entities=1, max_paths_per_entity=2, include_provenance=False),
    )
    assert one.answer.payload["distinct_order_count"] == 1
    assert two.answer.payload["distinct_order_count"] == 1
    assert one.answer.payload["order_ids"] == two.answer.payload["order_ids"] == ["DORD-1"]
    assert len(one.context.paths) == 1
    assert len(two.context.paths) == 2
    path_keys = {tuple(p.node_ids) for p in two.context.paths}
    assert len(path_keys) == 2
    # Shared facts deduped in context
    assert len(two.context.facts) < sum(len(p.hops) for p in two.context.paths)

    # Zero-hop: order requiring produced leaf directly
    # (not in diamond; solo item not ordered) — depth still explicit
    assert one.coverage.max_bom_depth == 5
    assert one.coverage.supporting_paths_exhaustive is False
    assert "Structural exposure" in one.answer.qualifications[0] or one.coverage.structural_exposure_only


def test_dispatcher_and_empty_results(neo4j_session: Session) -> None:
    empty = retrieve(
        neo4j_session,
        RetrievalOperation.EXPOSED_ORDERS,
        incident_id="INC-999",
        include_paths=False,
    )
    assert empty.answer.found is False
    assert empty.answer.payload["distinct_order_count"] == 0
    assert empty.coverage.answer_entities_total == 0

    ent = retrieve(
        neo4j_session,
        "entity",
        entity_type="Incident",
        entity_id="INC-001",
    )
    assert ent.answer.found is True


def test_structured_provenance_enrichment(cleared_session: Session) -> None:
    from supply_chain_kg.evaluation.m1_fixture import (
        build_m1_ground_truth,
        build_m1_heterogeneous_sources,
    )
    from supply_chain_kg.evaluation.oracle import resolve_with_oracle
    from supply_chain_kg.integration.adapters import extract_matching_records
    from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
    from supply_chain_kg.provenance.structured import build_structured_provenance

    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    prov = build_structured_provenance(result, sources, resolution=bundle, dataset_id="m51_test")
    ingest_dataset_with_provenance(cleared_session, result.dataset, prov)

    prod = retrieve_facility_production(
        cleared_session, "FAC-001", context_limits=ContextLimits(include_provenance=True)
    )
    assert prod.coverage.provenance_availability in {"full", "partial"}
    assert any(e.kind == "structured_source" for e in prod.context.evidence.values())

    fid = relational_fact_id("PRODUCES", "FAC-001", "ITM-001")
    evid = retrieve_fact_evidence(cleared_session, fact_id=fid, include_non_accepted=True)
    assert evid["answer"]["payload"]["n_evidence"] >= 1

    q7 = retrieve_single_sourced_items(
        cleared_session, context_limits=ContextLimits(include_provenance=True, max_explained_entities=3)
    )
    assert "represented knowledge" in " ".join(q7.answer.qualifications).lower() or q7.coverage.knowledge_scope_qualification
