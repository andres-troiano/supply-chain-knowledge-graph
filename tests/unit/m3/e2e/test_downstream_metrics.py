"""Downstream Q4–Q7 metric convention tests."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.evaluation.e2e.downstream import (
    QueryUniverse,
    business_value_delta,
    classify_incident_answer,
    evaluate_q4_q7,
    knowledge_sensitive_incidents,
)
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


def _tiny_world(*, with_incident: bool = True, with_produces: bool = True) -> Dataset:
    incidents = []
    affects = []
    if with_incident:
        incidents = [
            IncidentRecord(
                id="INC-1",
                type=IncidentType.OUTAGE,
                start_date=date(2025, 1, 1),
                status=IncidentStatus.OPEN,
            )
        ]
        affects = [IncidentFacilityRecord(incident_id="INC-1", facility_id="FAC-1")]
    produces = [ProducesRecord(facility_id="FAC-1", item_id="ITM-1", lead_time_days=5)] if with_produces else []
    produces.append(ProducesRecord(facility_id="FAC-2", item_id="ITM-1", lead_time_days=7))
    return Dataset(
        suppliers=[SupplierRecord(id="SUP-1", name="S"), SupplierRecord(id="SUP-2", name="T")],
        facilities=[
            FacilityRecord(id="FAC-1", name="F1", country="US", city="A", supplier_id="SUP-1"),
            FacilityRecord(id="FAC-2", name="F2", country="US", city="B", supplier_id="SUP-2"),
        ],
        items=[ItemRecord(id="ITM-1", name="Widget", category=ItemCategory.COMPONENT)],
        customers=[CustomerRecord(id="CUS-1", name="C")],
        orders=[OrderRecord(id="ORD-1", customer_id="CUS-1", status=OrderStatus.PENDING, due_date=date(2026, 1, 1))],
        incidents=incidents,
        produces=produces,
        used_in=[],
        order_items=[OrderItemRecord(order_id="ORD-1", item_id="ITM-1", quantity=1.0)],
        incident_facilities=affects,
    )


def test_missing_incident_versus_empty_answer() -> None:
    ref = _tiny_world()
    pred_missing = _tiny_world(with_incident=False)
    pred_empty = _tiny_world(with_produces=False)
    # empty answer still has incident but FAC-1 produces nothing ordered? remove FAC-1 produce only
    pred_empty.produces = [ProducesRecord(facility_id="FAC-2", item_id="ITM-1", lead_time_days=7)]
    assert classify_incident_answer(pred_missing, "INC-1", answer_nonempty=False) == "incident_not_found"
    assert classify_incident_answer(pred_empty, "INC-1", answer_nonempty=False) == "incident_found_empty_answer"


def test_unmatched_predicted_incident_counts_fp() -> None:
    ref = _tiny_world()
    pred = _tiny_world()
    pred.incidents.append(
        IncidentRecord(
            id="INC-EXTRA",
            type=IncidentType.OUTAGE,
            start_date=date(2025, 1, 1),
            status=IncidentStatus.OPEN,
        )
    )
    pred.incident_facilities.append(
        IncidentFacilityRecord(incident_id="INC-EXTRA", facility_id="FAC-1")
    )
    univ = QueryUniverse("A", base_incident_ids=[], novel_incident_ids=["INC-1"])
    m = evaluate_q4_q7(pred, ref, univ, unmatched_predicted_incidents=["INC-EXTRA"])
    assert m["unmatched_predicted_incidents"]
    assert m["unmatched_predicted_incidents"][0]["q4"]["fp"] >= 1


def test_q6_excludes_affected_facility() -> None:
    ref = _tiny_world()
    univ = QueryUniverse("A", [], ["INC-1"])
    m = evaluate_q4_q7(ref, ref, univ)
    # ITM-1 has FAC-2 as alternative (FAC-1 affected)
    row = m["q6_per_incident"][0]
    assert row["alt_pairs"]["tp"] == 1


def test_q7_exactly_one_source_not_zero() -> None:
    ref = _tiny_world()
    # ITM-1 has two producers → not single-source
    univ = QueryUniverse("A", [], ["INC-1"])
    m = evaluate_q4_q7(ref, ref, univ)
    assert "ITM-1" not in m["q7_membership_delta"]["shared"]
    # Add exclusive item
    ref.items.append(ItemRecord(id="ITM-2", name="Only", category=ItemCategory.COMPONENT))
    ref.produces.append(ProducesRecord(facility_id="FAC-2", item_id="ITM-2", lead_time_days=1))
    m2 = evaluate_q4_q7(ref, ref, univ)
    assert m2["q7"]["tp"] >= 1


def test_knowledge_sensitive_independent_of_prediction() -> None:
    base = _tiny_world(with_incident=False)
    ref = _tiny_world(with_incident=True)
    univ = QueryUniverse("A", [], ["INC-1"], all_incident_ids=["INC-1"])
    sens = knowledge_sensitive_incidents(base, ref, univ)
    assert "INC-1" in sens["availability"]
    assert "INC-1" in sens["q4"]


def test_business_value_delta() -> None:
    base = {"q4_micro": {"tp": 0, "fp": 0, "fn": 2, "f1": 0.0}}
    enriched = {"q4_micro": {"tp": 1, "fp": 0, "fn": 1, "f1": 0.6666666667}}
    # Fill required keys
    for d in (base, enriched):
        for k in ("q5_customers_micro", "q5_evidence_micro", "q6_micro", "q7"):
            d[k] = {"tp": 0, "fp": 0, "fn": 0, "f1": None}
        d["incident_availability"] = {"availability_rate": 0.0 if d is base else 1.0}
    delta = business_value_delta(base, enriched)
    assert delta["q4_micro"]["delta_f1"] is not None
    assert delta["q4_micro"]["fraction_f1_gap_closed"] is not None
