"""Error-propagation intervention tests."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.evaluation.e2e.downstream import QueryUniverse
from supply_chain_kg.evaluation.e2e.error_propagation import (
    add_fact_bundle,
    intervention_downstream_delta,
    remove_fact,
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
)


def _world() -> Dataset:
    return Dataset(
        suppliers=[SupplierRecord(id="SUP-1", name="S")],
        facilities=[
            FacilityRecord(id="FAC-1", name="F1", country="US", city="A", supplier_id="SUP-1"),
            FacilityRecord(id="FAC-2", name="F2", country="US", city="B", supplier_id="SUP-1"),
        ],
        items=[
            ItemRecord(id="ITM-1", name="A", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-2", name="B", category=ItemCategory.COMPONENT),
        ],
        customers=[CustomerRecord(id="CUS-1", name="C")],
        orders=[
            OrderRecord(id="ORD-1", customer_id="CUS-1", status=OrderStatus.PENDING, due_date=date(2026, 1, 1)),
            OrderRecord(id="ORD-2", customer_id="CUS-1", status=OrderStatus.PENDING, due_date=date(2026, 1, 2)),
        ],
        incidents=[
            IncidentRecord(
                id="INC-1",
                type=IncidentType.OUTAGE,
                start_date=date(2025, 1, 1),
                status=IncidentStatus.OPEN,
            )
        ],
        produces=[
            ProducesRecord(facility_id="FAC-1", item_id="ITM-1", lead_time_days=3),
            ProducesRecord(facility_id="FAC-2", item_id="ITM-2", lead_time_days=4),
        ],
        used_in=[],
        order_items=[
            OrderItemRecord(order_id="ORD-1", item_id="ITM-1", quantity=1.0),
            OrderItemRecord(order_id="ORD-2", item_id="ITM-1", quantity=1.0),
        ],
        incident_facilities=[IncidentFacilityRecord(incident_id="INC-1", facility_id="FAC-1")],
    )


def test_omitted_affects_causes_multiple_missed_orders() -> None:
    ref = _world()
    pred = _world()
    pred.incident_facilities = []
    pred.incidents = []
    univ = QueryUniverse("A", [], ["INC-1"])
    intervened, meta = add_fact_bundle(
        pred,
        ("AFFECTS", "INC-1", "FAC-1"),
        incident_attrs={"type": "outage", "start_date": "2025-01-01", "status": "open"},
        label_oracle_attributes=True,
    )
    assert meta["oracle_attributes_supplied"] is True
    delta = intervention_downstream_delta(pred, intervened, ref, univ)
    assert delta["q4_micro"]["delta_tp"] >= 1


def test_omitted_produces_affects_q6_q7() -> None:
    ref = _world()
    # Reference has FAC-2 producing ITM-2; predicted missing that PRODUCES
    pred = _world()
    pred.produces = [p for p in pred.produces if not (p.facility_id == "FAC-2" and p.item_id == "ITM-2")]
    univ = QueryUniverse("A", ["INC-1"], [])
    intervened, _ = add_fact_bundle(
        pred, ("PRODUCES", "FAC-2", "ITM-2"), lead_time_days=4, label_oracle_attributes=True
    )
    delta = intervention_downstream_delta(pred, intervened, ref, univ)
    # Q7 may change when ITM-2 becomes single-source / known
    assert "q7" in delta


def test_remove_false_fact() -> None:
    pred = _world()
    pred.incident_facilities.append(
        IncidentFacilityRecord(incident_id="INC-1", facility_id="FAC-2")
    )
    cleaned, meta = remove_fact(pred, ("AFFECTS", "INC-1", "FAC-2"))
    assert ("INC-1", "FAC-2") not in {
        (r.incident_id, r.facility_id) for r in cleaned.incident_facilities
    }
    assert meta["edge"][0] == "AFFECTS"
