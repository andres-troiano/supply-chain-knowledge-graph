"""Fact-evidence entry-path parity (fact_id vs relationship identity)."""

from __future__ import annotations

import pytest
from neo4j import Session

from supply_chain_kg.models import (
    Dataset,
    FacilityRecord,
    ItemCategory,
    ItemRecord,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.provenance.identity import (
    attribute_fact_id,
    relational_fact_id,
    source_record_uid,
)
from supply_chain_kg.provenance.models import (
    ProvAttributeFactRecord,
    ProvenanceBundle,
    ProvFactRecord,
    ProvSourceRecord,
    ProvSupportLink,
)
from supply_chain_kg.provenance.write import ingest_dataset_with_provenance
from supply_chain_kg.retrieval import retrieve_fact_evidence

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


def _ingest_sample(session: Session) -> dict[str, str]:
    produces_fid = relational_fact_id("PRODUCES", "FAC-A", "ITM-A")
    used_fid = relational_fact_id("USED_IN", "ITM-A", "ITM-B")
    unknown_fid = relational_fact_id("PRODUCES", "FAC-A", "ITM-C")
    # Provenance-only withheld fact (no positive edge).
    withheld_fid = relational_fact_id("PRODUCES", "FAC-A", "ITM-Z")

    dataset = Dataset(
        suppliers=[SupplierRecord(id="SUP-A", name="Sa")],
        facilities=[
            FacilityRecord(
                id="FAC-A", name="Fa", country="DE", city="Berlin", supplier_id="SUP-A"
            )
        ],
        items=[
            ItemRecord(id="ITM-A", name="Ia", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-B", name="Ib", category=ItemCategory.SUBASSEMBLY),
            ItemRecord(id="ITM-C", name="Ic", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-Z", name="Iz", category=ItemCategory.COMPONENT),
        ],
        customers=[],
        orders=[],
        incidents=[],
        produces=[
            ProducesRecord(facility_id="FAC-A", item_id="ITM-A", lead_time_days=23),
            ProducesRecord(facility_id="FAC-A", item_id="ITM-C", lead_time_days=None),
        ],
        used_in=[UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=2.0)],
        order_items=[],
        incident_facilities=[],
    )
    af_ok = attribute_fact_id("fact", produces_fid, "lead_time_days", "23")
    af_alt = attribute_fact_id("fact", produces_fid, "lead_time_days", "9")
    af_qty = attribute_fact_id("fact", used_fid, "quantity", "2.0")
    uid_ok = source_record_uid("procurement", "sourcing", "PS-A:ITM-A")
    uid_alt = source_record_uid("doc", "assertion", "DOC-ALT:A1")
    bundle = ProvenanceBundle(
        facts=[
            ProvFactRecord(
                fact_id=produces_fid,
                predicate="PRODUCES",
                subject_id="FAC-A",
                object_id="ITM-A",
                subject_label="Facility",
                object_label="Item",
            ),
            ProvFactRecord(
                fact_id=used_fid,
                predicate="USED_IN",
                subject_id="ITM-A",
                object_id="ITM-B",
                subject_label="Item",
                object_label="Item",
            ),
            ProvFactRecord(
                fact_id=unknown_fid,
                predicate="PRODUCES",
                subject_id="FAC-A",
                object_id="ITM-C",
                subject_label="Facility",
                object_label="Item",
            ),
            ProvFactRecord(
                fact_id=withheld_fid,
                predicate="PRODUCES",
                subject_id="FAC-A",
                object_id="ITM-Z",
                subject_label="Facility",
                object_label="Item",
            ),
        ],
        attribute_facts=[
            ProvAttributeFactRecord(
                attr_fact_id=af_ok,
                owner_kind="fact",
                owner_id=produces_fid,
                attribute_name="lead_time_days",
                value="23",
                value_type="int",
            ),
            ProvAttributeFactRecord(
                attr_fact_id=af_alt,
                owner_kind="fact",
                owner_id=produces_fid,
                attribute_name="lead_time_days",
                value="9",
                value_type="int",
            ),
            ProvAttributeFactRecord(
                attr_fact_id=af_qty,
                owner_kind="fact",
                owner_id=used_fid,
                attribute_name="quantity",
                value="2.0",
                value_type="float",
            ),
        ],
        source_records=[
            ProvSourceRecord(
                record_uid=uid_ok,
                source_system="procurement",
                record_type="sourcing",
                record_key="PS-A:ITM-A",
                content_json='{"production_lead_time_days":23}',
            ),
            ProvSourceRecord(
                record_uid=uid_alt,
                source_system="documentary",
                record_type="assertion",
                record_key="DOC-ALT:A1",
                content_json='{"claimed_lead_time_days":9}',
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
            ProvSupportLink(
                source_kind="source_record",
                source_id=uid_ok,
                target_kind="fact",
                target_id=produces_fid,
            ),
        ],
        relationship_fact_bindings=[
            (produces_fid, "PRODUCES", "FAC-A", "ITM-A"),
            (used_fid, "USED_IN", "ITM-A", "ITM-B"),
            (unknown_fid, "PRODUCES", "FAC-A", "ITM-C"),
            # withheld_fid intentionally has no binding / no positive edge
        ],
    )
    ingest_dataset_with_provenance(session, dataset, bundle)
    return {
        "produces": produces_fid,
        "used_in": used_fid,
        "unknown_lt": unknown_fid,
        "withheld": withheld_fid,
    }


def test_produces_lead_time_parity_both_paths(cleared_session: Session) -> None:
    ids = _ingest_sample(cleared_session)
    by_id = retrieve_fact_evidence(
        cleared_session, fact_id=ids["produces"], include_non_accepted=True
    )
    by_rel = retrieve_fact_evidence(
        cleared_session,
        predicate="PRODUCES",
        subject_id="FAC-A",
        object_id="ITM-A",
        include_non_accepted=True,
    )
    fact_id_payload = by_id["answer"]["payload"]["fact"]
    fact_rel_payload = by_rel["answer"]["payload"]["fact"]
    assert by_id["answer"]["payload"]["edge"]["exists"] is True
    assert by_rel["answer"]["payload"]["edge"]["exists"] is True
    assert fact_id_payload["relationship_exists"] is True
    assert fact_rel_payload["relationship_exists"] is True
    assert fact_id_payload["relationship_attributes"].get("lead_time_days") == 23
    assert fact_rel_payload["relationship_attributes"].get("lead_time_days") == 23
    assert fact_id_payload["relationship_attributes"] == fact_rel_payload["relationship_attributes"]
    # Attribute provenance / alternates still enriched
    assert by_id["answer"]["payload"]["n_evidence"] >= 1
    assert by_id["answer"]["payload"]["n_alternate_claims"] >= 1


def test_used_in_quantity_parity_both_paths(cleared_session: Session) -> None:
    ids = _ingest_sample(cleared_session)
    by_id = retrieve_fact_evidence(
        cleared_session,
        fact_id=ids["used_in"],
        include_non_accepted=False,
        attribute_name="quantity",
    )
    by_rel = retrieve_fact_evidence(
        cleared_session,
        predicate="USED_IN",
        subject_id="ITM-A",
        object_id="ITM-B",
        include_non_accepted=False,
        attribute_name="quantity",
    )
    assert by_id["answer"]["payload"]["edge"]["exists"] is True
    attrs = by_id["answer"]["payload"]["fact"]["relationship_attributes"]
    assert attrs.get("quantity") in (2.0, 2)
    assert (
        by_id["answer"]["payload"]["fact"]["relationship_attributes"]
        == by_rel["answer"]["payload"]["fact"]["relationship_attributes"]
    )


def test_unknown_optional_lead_time_still_has_edge(cleared_session: Session) -> None:
    ids = _ingest_sample(cleared_session)
    by_id = retrieve_fact_evidence(cleared_session, fact_id=ids["unknown_lt"])
    by_rel = retrieve_fact_evidence(
        cleared_session,
        predicate="PRODUCES",
        subject_id="FAC-A",
        object_id="ITM-C",
    )
    assert by_id["answer"]["payload"]["edge"]["exists"] is True
    assert by_rel["answer"]["payload"]["edge"]["exists"] is True
    # Unknown lead time is not inventing a value; attribute may be absent or null.
    lt = by_id["answer"]["payload"]["fact"]["relationship_attributes"].get("lead_time_days")
    assert lt in (None,)
    assert (
        by_id["answer"]["payload"]["fact"]["relationship_attributes"]
        == by_rel["answer"]["payload"]["fact"]["relationship_attributes"]
    )


def test_provenance_only_anchor_does_not_imply_relationship(cleared_session: Session) -> None:
    ids = _ingest_sample(cleared_session)
    by_id = retrieve_fact_evidence(cleared_session, fact_id=ids["withheld"])
    payload = by_id["answer"]["payload"]
    assert payload["edge"]["exists"] is False
    assert payload["edge"]["canonical_fact_node"] is True
    assert payload["fact"]["relationship_exists"] is False
    assert payload["fact"]["canonical_fact_node_exists"] is True
    assert payload["fact"]["relationship_attributes"] == {}
    # Looking up the missing positive edge by identity also reports non-existence.
    by_rel = retrieve_fact_evidence(
        cleared_session,
        predicate="PRODUCES",
        subject_id="FAC-A",
        object_id="ITM-Z",
    )
    assert by_rel["answer"]["payload"]["edge"]["exists"] is False


def test_missing_fact_identity(cleared_session: Session) -> None:
    _ingest_sample(cleared_session)
    missing = retrieve_fact_evidence(
        cleared_session, fact_id="FACT-DOES-NOT-EXIST-PRODUCES"
    )
    assert missing["answer"]["payload"]["edge"]["exists"] is False
    assert missing["answer"]["payload"]["edge"]["canonical_fact_node"] is False
    assert missing["answer"]["found"] is False
