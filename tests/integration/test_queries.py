"""Competency question integration tests against independently defined ground truth."""

from __future__ import annotations

import pytest
from neo4j import Session

from supply_chain_kg import queries
from tests.fixtures import ground_truth as gt

pytestmark = pytest.mark.integration


def test_q1_facility_production(neo4j_session: Session) -> None:
    result = queries.facility_production(neo4j_session, "FAC-001")
    assert result["found"] is True
    ids = [i["item_id"] for i in result["items"]]
    assert ids == gt.FAC_001_PRODUCED_ITEMS
    assert all("lead_time_days" in i for i in result["items"])


def test_q1_unknown_facility(neo4j_session: Session) -> None:
    result = queries.facility_production(neo4j_session, "FAC-999")
    assert result["found"] is False
    assert result["items"] == []


def test_q1_known_facility_no_extra(neo4j_session: Session) -> None:
    result = queries.facility_production(neo4j_session, "FAC-002")
    assert result["found"] is True
    assert [i["item_id"] for i in result["items"]] == ["ITM-002"]


def test_q2_direct_dependencies(neo4j_session: Session) -> None:
    result = queries.direct_dependencies(neo4j_session, "ITM-004")
    assert result["found"] is True
    assert [p["item_id"] for p in result["parents"]] == gt.ITM_004_DIRECT_PARENTS


def test_q2_unknown_item(neo4j_session: Session) -> None:
    result = queries.direct_dependencies(neo4j_session, "ITM-999")
    assert result["found"] is False
    assert result["parents"] == []


def test_q3_transitive_dependencies(neo4j_session: Session) -> None:
    result = queries.transitive_dependencies(neo4j_session, "ITM-004", max_depth=10)
    assert result["found"] is True
    ids = [d["item_id"] for d in result["dependents"]]
    assert ids == gt.ITM_004_TRANSITIVE_DEPENDENTS


def test_q3_multiple_paths_to_same_entity(neo4j_session: Session) -> None:
    result = queries.transitive_dependencies(neo4j_session, "ITM-005", max_depth=10)
    flow = next(d for d in result["dependents"] if d["item_id"] == "ITM-011")
    path_ids = sorted(tuple(p["item_path"]) for p in flow["paths"])
    expected = sorted(tuple(p) for p in gt.ITM_005_PATHS_TO_ITM_011)
    assert path_ids == expected


def test_q3_unknown_item(neo4j_session: Session) -> None:
    result = queries.transitive_dependencies(neo4j_session, "ITM-999")
    assert result["found"] is False
    assert result["dependents"] == []


def test_q3_sufficient_depth_includes_depth3_path(neo4j_session: Session) -> None:
    result = queries.transitive_dependencies(neo4j_session, "ITM-004", max_depth=3)
    pump = next(d for d in result["dependents"] if d["item_id"] == "ITM-012")
    assert any(p["item_path"] == gt.ITM_004_DEPTH_3_PATH for p in pump["paths"])


def test_q3_truncated_depth_omits_deeper_dependent(neo4j_session: Session) -> None:
    result = queries.transitive_dependencies(neo4j_session, "ITM-004", max_depth=2)
    ids = [d["item_id"] for d in result["dependents"]]
    assert "ITM-008" in ids
    assert "ITM-011" in ids
    assert "ITM-012" not in ids


def test_q3_invalid_max_depth_rejected(neo4j_session: Session) -> None:
    with pytest.raises(ValueError, match="max_depth"):
        queries.transitive_dependencies(neo4j_session, "ITM-004", max_depth=0)


def test_q4_order_exposure(neo4j_session: Session) -> None:
    result = queries.order_exposure(neo4j_session, "INC-001", max_depth=10)
    assert result["found"] is True
    order_ids = [o["order_id"] for o in result["orders"]]
    assert order_ids == gt.INC_001_EXPOSED_PENDING_ORDERS
    for completed in gt.INC_001_COMPLETED_ORDERS:
        assert completed not in order_ids
    for pending in gt.INC_001_UNAFFECTED_PENDING_ORDERS:
        assert pending not in order_ids


def test_q4_direct_order_without_bom_hop(neo4j_session: Session) -> None:
    result = queries.order_exposure(neo4j_session, "INC-001", max_depth=0)
    assert "ORD-010" in [o["order_id"] for o in result["orders"]]
    # Depth 0 still finds direct lines; multi-hop pump order may be absent
    assert "ORD-001" not in [o["order_id"] for o in result["orders"]]


def test_q4_alternative_does_not_exclude_exposure(neo4j_session: Session) -> None:
    # ITM-002 has alternative FAC-002, but ORD lines depending on it remain exposed
    result = queries.order_exposure(neo4j_session, "INC-001")
    assert "ORD-001" in [o["order_id"] for o in result["orders"]]


def test_q4_unknown_incident(neo4j_session: Session) -> None:
    result = queries.order_exposure(neo4j_session, "INC-999")
    assert result["found"] is False
    assert result["orders"] == []


def test_q4_inc002_order_exposure(neo4j_session: Session) -> None:
    result = queries.order_exposure(neo4j_session, "INC-002", max_depth=10)
    assert result["found"] is True
    order_ids = [o["order_id"] for o in result["orders"]]
    assert order_ids == gt.INC_002_EXPOSED_PENDING_ORDERS
    for pending in gt.INC_002_UNAFFECTED_PENDING_ORDERS:
        assert pending not in order_ids


def test_q4_inc003_multi_facility_order_exposure(neo4j_session: Session) -> None:
    result = queries.order_exposure(neo4j_session, "INC-003", max_depth=10)
    order_ids = [o["order_id"] for o in result["orders"]]
    assert order_ids == gt.INC_003_EXPOSED_PENDING_ORDERS


def test_q4_truncated_depth_still_keeps_direct_line(neo4j_session: Session) -> None:
    # INC-002 depth 0: ORD-006 (ITM-015) and ORD-003 line ITM-011 are direct
    result = queries.order_exposure(neo4j_session, "INC-002", max_depth=0)
    order_ids = [o["order_id"] for o in result["orders"]]
    assert "ORD-006" in order_ids
    assert "ORD-001" not in order_ids  # requires multi-hop BOM


def test_q4_invalid_max_depth_rejected(neo4j_session: Session) -> None:
    with pytest.raises(ValueError, match="max_depth"):
        queries.order_exposure(neo4j_session, "INC-001", max_depth=-1)


def test_q5_customer_exposure_and_evidence(neo4j_session: Session) -> None:
    result = queries.customer_exposure(neo4j_session, "INC-001", max_depth=10)
    assert result["found"] is True
    assert result["unique_customer_ids"] == gt.INC_001_EXPOSED_CUSTOMERS
    assert result["unique_order_ids"] == gt.INC_001_EXPOSED_PENDING_ORDERS
    assert result["path_count"] >= len(result["unique_order_ids"])
    assert "CUS-004" not in result["unique_customer_ids"]

    # Representative multi-hop evidence path
    match = [
        p
        for p in result["evidence_paths"]
        if p["order_id"] == "ORD-001"
        and p["directly_affected_item_id"] == "ITM-001"
        and p["bom_path_item_ids"] == gt.INC_001_REPRESENTATIVE_PATH["bom_path_item_ids"]
    ]
    assert match, "Expected representative evidence path not found"
    path = match[0]
    assert path["customer_id"] == "CUS-001"
    assert path["facility_id"] == "FAC-001"
    assert path["bom_relationship_types"] == ["USED_IN", "USED_IN"]

    # Direct exposure evidence (no intermediate BOM items)
    direct = [
        p
        for p in result["evidence_paths"]
        if p["order_id"] == "ORD-010"
        and p["bom_path_item_ids"] == ["ITM-007"]
    ]
    assert direct


def test_q5_unaffected_customers(neo4j_session: Session) -> None:
    result = queries.customer_exposure(neo4j_session, "INC-001")
    for customer_id in gt.INC_001_UNAFFECTED_CUSTOMERS:
        assert customer_id not in result["unique_customer_ids"]


def test_q5_multiple_paths_increase_path_count(neo4j_session: Session) -> None:
    result = queries.customer_exposure(neo4j_session, "INC-001")
    # CUS-001 has multiple orders / paths
    cus1_paths = [p for p in result["evidence_paths"] if p["customer_id"] == "CUS-001"]
    assert len(cus1_paths) > 1
    assert len({p["order_id"] for p in cus1_paths}) >= 2


def test_q5_inc002_customer_exposure(neo4j_session: Session) -> None:
    result = queries.customer_exposure(neo4j_session, "INC-002", max_depth=10)
    assert result["unique_customer_ids"] == gt.INC_002_EXPOSED_CUSTOMERS
    assert result["unique_order_ids"] == gt.INC_002_EXPOSED_PENDING_ORDERS
    match = [
        p
        for p in result["evidence_paths"]
        if p["order_id"] == "ORD-001"
        and p["directly_affected_item_id"] == "ITM-004"
        and p["bom_path_item_ids"] == gt.INC_002_REPRESENTATIVE_PATH["bom_path_item_ids"]
    ]
    assert match


def test_q5_inc003_multi_facility_no_duplicate_entities(neo4j_session: Session) -> None:
    result = queries.customer_exposure(neo4j_session, "INC-003", max_depth=10)
    assert result["unique_customer_ids"] == gt.INC_003_EXPOSED_CUSTOMERS
    assert result["unique_order_ids"] == gt.INC_003_EXPOSED_PENDING_ORDERS
    assert result["path_count"] >= len(result["unique_order_ids"])
    # Multiple facilities may yield additional supporting paths for ITM-002,
    # but unique entity lists must stay deduplicated.
    assert len(result["unique_order_ids"]) == len(set(result["unique_order_ids"]))
    pump_paths = [
        p
        for p in result["evidence_paths"]
        if p["order_id"] == "ORD-001" and p["ordered_item_id"] == "ITM-012"
    ]
    assert len(pump_paths) >= 2
    assert {p["directly_affected_item_id"] for p in pump_paths} >= {"ITM-001", "ITM-002"}


def test_q5_truncated_depth_omits_deep_evidence(neo4j_session: Session) -> None:
    deep = queries.customer_exposure(neo4j_session, "INC-002", max_depth=10)
    zero = queries.customer_exposure(neo4j_session, "INC-002", max_depth=0)
    assert "ORD-001" in deep["unique_order_ids"]
    # ITM-012 is not produced at FAC-005; depth 0 cannot reach ORD-001
    assert "ORD-001" not in zero["unique_order_ids"]
    assert "ORD-006" in zero["unique_order_ids"]

    # The 3-edge ITM-004 path requires max_depth >= 3
    depth2 = queries.customer_exposure(neo4j_session, "INC-002", max_depth=2)
    depth3 = queries.customer_exposure(neo4j_session, "INC-002", max_depth=3)
    target = gt.INC_002_REPRESENTATIVE_PATH["bom_path_item_ids"]
    assert any(p["bom_path_item_ids"] == target for p in depth3["evidence_paths"])
    assert not any(p["bom_path_item_ids"] == target for p in depth2["evidence_paths"])


def test_q6_alternative_sources(neo4j_session: Session) -> None:
    result = queries.alternative_sources(neo4j_session, "INC-001")
    assert result["found"] is True
    by_item = {row["item_id"]: row for row in result["items"]}
    assert set(by_item) == set(gt.INC_001_DIRECTLY_EXPOSED_ITEMS)

    alt_facilities = {
        a["facility_id"] for a in by_item["ITM-002"]["alternatives"]
    }
    assert alt_facilities == {"FAC-002"}
    assert by_item["ITM-002"]["no_known_unaffected_alternative"] is False
    # Same supplier allowed
    assert by_item["ITM-002"]["alternatives"][0]["supplier_id"] == "SUP-001"

    for item_id in ("ITM-001", "ITM-007", "ITM-009"):
        assert by_item[item_id]["alternatives"] == []
        assert by_item[item_id]["no_known_unaffected_alternative"] is True


def test_q6_all_producers_affected(neo4j_session: Session) -> None:
    result = queries.alternative_sources(neo4j_session, "INC-002")
    by_item = {row["item_id"]: row for row in result["items"]}
    for item_id in gt.INC_002_ITEMS_WITH_NO_ALTERNATIVE:
        assert by_item[item_id]["no_known_unaffected_alternative"] is True


def test_q6_inc003_excludes_all_affected_facilities(neo4j_session: Session) -> None:
    result = queries.alternative_sources(neo4j_session, "INC-003")
    by_item = {row["item_id"]: row for row in result["items"]}
    assert set(by_item) == set(gt.INC_003_DIRECTLY_EXPOSED_ITEMS)
    for item_id, expected_alts in gt.INC_003_ALTERNATIVES.items():
        alt_ids = [a["facility_id"] for a in by_item[item_id]["alternatives"]]
        assert alt_ids == expected_alts
        assert by_item[item_id]["no_known_unaffected_alternative"] is (not expected_alts)
        for alt in by_item[item_id]["alternatives"]:
            assert alt["facility_id"] not in gt.INC_003_AFFECTED_FACILITIES


def test_q6_unknown_incident(neo4j_session: Session) -> None:
    result = queries.alternative_sources(neo4j_session, "INC-999")
    assert result["found"] is False


def test_q7_single_source_items(neo4j_session: Session) -> None:
    result = queries.single_source_items(neo4j_session)
    ids = [i["item_id"] for i in result["items"]]
    assert ids == gt.SINGLE_SOURCE_ITEM_IDS
    for multi in gt.MULTI_SOURCE_ITEM_IDS:
        assert multi not in ids


def test_incident_does_not_auto_affect_sibling_facility(neo4j_session: Session) -> None:
    # INC-001 affects FAC-001; FAC-002 is operated by same supplier but not affected
    affected = neo4j_session.run(
        """
        MATCH (inc:Incident {id: 'INC-001'})-[:AFFECTS]->(f:Facility)
        RETURN collect(f.id) AS facilities
        """
    ).single()["facilities"]
    assert affected == ["FAC-001"]
    assert "FAC-002" not in affected


def test_inc003_affects_multiple_facilities(neo4j_session: Session) -> None:
    affected = sorted(
        neo4j_session.run(
            """
            MATCH (inc:Incident {id: 'INC-003'})-[:AFFECTS]->(f:Facility)
            RETURN collect(f.id) AS facilities
            """
        ).single()["facilities"]
    )
    assert affected == gt.INC_003_AFFECTED_FACILITIES


def test_cancelled_and_completed_orders_excluded_from_pending_exposure(
    neo4j_session: Session,
) -> None:
    neo4j_session.run(
        "MATCH (o:Order {id: 'ORD-001'}) SET o.status = 'cancelled'"
    ).consume()
    neo4j_session.run(
        "MATCH (o:Order {id: 'ORD-002'}) SET o.status = 'completed'"
    ).consume()
    result = queries.order_exposure(neo4j_session, "INC-001", max_depth=10)
    order_ids = [o["order_id"] for o in result["orders"]]
    assert "ORD-001" not in order_ids
    assert "ORD-002" not in order_ids
    assert "ORD-003" in order_ids


def test_resolved_incident_still_returns_structural_exposure(
    neo4j_session: Session,
) -> None:
    neo4j_session.run(
        "MATCH (inc:Incident {id: 'INC-001'}) SET inc.status = 'resolved'"
    ).consume()
    result = queries.order_exposure(neo4j_session, "INC-001", max_depth=10)
    assert result["found"] is True
    assert [o["order_id"] for o in result["orders"]] == gt.INC_001_EXPOSED_PENDING_ORDERS
