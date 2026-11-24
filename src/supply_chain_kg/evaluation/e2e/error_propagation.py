"""In-memory error-propagation interventions on X2 analytical graphs."""

from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Any

from supply_chain_kg.evaluation.e2e.downstream import QueryUniverse, evaluate_q4_q7
from supply_chain_kg.knowledge_extraction.models import Predicate
from supply_chain_kg.models import (
    Dataset,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ProducesRecord,
)


def _edge_key(predicate: str, subject: str, obj: str) -> tuple[str, str, str]:
    return (predicate, subject, obj)


def dataset_edges(dataset: Dataset) -> set[tuple[str, str, str]]:
    edges = set()
    for r in dataset.incident_facilities:
        edges.add(_edge_key("AFFECTS", r.incident_id, r.facility_id))
    for r in dataset.produces:
        edges.add(_edge_key("PRODUCES", r.facility_id, r.item_id))
    return edges


def add_fact_bundle(
    dataset: Dataset,
    edge: tuple[str, str, str],
    *,
    incident_attrs: dict[str, Any] | None = None,
    lead_time_days: int | None = None,
    label_oracle_attributes: bool = False,
) -> tuple[Dataset, dict[str, Any]]:
    """Dependency-closed add of one canonical fact (evaluation-only)."""
    out = deepcopy(dataset)
    meta = {"edge": list(edge), "oracle_attributes_supplied": label_oracle_attributes}
    pred, subj, obj = edge
    if pred == "AFFECTS":
        attrs = incident_attrs or {}
        if subj not in {i.id for i in out.incidents}:
            out.incidents.append(
                IncidentRecord(
                    id=subj,
                    type=IncidentType(attrs["type"]),
                    start_date=date.fromisoformat(str(attrs["start_date"])),
                    status=IncidentStatus(attrs["status"]),
                )
            )
            meta["added_incident_node"] = True
        key = (subj, obj)
        if key not in {(r.incident_id, r.facility_id) for r in out.incident_facilities}:
            out.incident_facilities.append(
                IncidentFacilityRecord(incident_id=subj, facility_id=obj)
            )
    elif pred == "PRODUCES":
        if lead_time_days is None:
            raise ValueError("lead_time_days required for PRODUCES intervention")
        key = (subj, obj)
        if key not in {(r.facility_id, r.item_id) for r in out.produces}:
            out.produces.append(
                ProducesRecord(facility_id=subj, item_id=obj, lead_time_days=lead_time_days)
            )
    else:
        raise ValueError(f"unsupported predicate {pred}")
    return out, meta


def remove_fact(dataset: Dataset, edge: tuple[str, str, str]) -> tuple[Dataset, dict[str, Any]]:
    out = deepcopy(dataset)
    pred, subj, obj = edge
    meta: dict[str, Any] = {"edge": list(edge)}
    if pred == "AFFECTS":
        out.incident_facilities = [
            r for r in out.incident_facilities if not (r.incident_id == subj and r.facility_id == obj)
        ]
        # Drop incident node only if no remaining AFFECTS
        remaining = {r.incident_id for r in out.incident_facilities}
        if subj not in remaining:
            # Only remove if not a base incident that might have been empty — keep if still referenced
            out.incidents = [i for i in out.incidents if i.id != subj or subj in remaining]
            # Actually if no affects remain, remove orphan novel incident
            out.incidents = [i for i in out.incidents if i.id != subj]
            meta["removed_incident_node"] = True
    elif pred == "PRODUCES":
        out.produces = [
            r for r in out.produces if not (r.facility_id == subj and r.item_id == obj)
        ]
    return out, meta


def intervention_downstream_delta(
    base_pred: Dataset,
    intervened: Dataset,
    reference: Dataset,
    universe: QueryUniverse,
) -> dict[str, Any]:
    before = evaluate_q4_q7(base_pred, reference, universe)
    after = evaluate_q4_q7(intervened, reference, universe)
    delta = {}
    for key in ("q4_micro", "q5_customers_micro", "q5_evidence_micro", "q6_micro", "q7"):
        b, a = before[key], after[key]
        delta[key] = {
            "before_f1": b.get("f1"),
            "after_f1": a.get("f1"),
            "delta_f1": None if b.get("f1") is None or a.get("f1") is None else a["f1"] - b["f1"],
            "delta_tp": a["tp"] - b["tp"],
            "delta_fp": a["fp"] - b["fp"],
            "delta_fn": a["fn"] - b["fn"],
        }
    delta["availability_before"] = before["incident_availability"]["availability_rate"]
    delta["availability_after"] = after["incident_availability"]["availability_rate"]
    return delta


def run_missing_fact_interventions(
    predicted: Dataset,
    reference: Dataset,
    missed_edges: list[tuple[str, str, str]],
    *,
    universe: QueryUniverse,
    gold_attrs: dict[tuple[str, str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    rows = []
    gold_attrs = gold_attrs or {}
    for edge in missed_edges:
        attrs = gold_attrs.get(edge, {})
        try:
            intervened, meta = add_fact_bundle(
                predicted,
                edge,
                incident_attrs=attrs.get("incident_attributes"),
                lead_time_days=attrs.get("lead_time_days"),
                label_oracle_attributes=bool(attrs),
            )
        except Exception as exc:
            rows.append({"edge": list(edge), "error": str(exc)})
            continue
        delta = intervention_downstream_delta(predicted, intervened, reference, universe)
        rows.append({"edge": list(edge), "meta": meta, "delta": delta})
    return {
        "kind": "individual_missing_fact",
        "n": len(rows),
        "note": "Marginal effects are not additive; interventions may use oracle attributes when labeled.",
        "interventions": rows,
    }


def run_false_fact_interventions(
    predicted: Dataset,
    reference: Dataset,
    false_edges: list[tuple[str, str, str]],
    *,
    universe: QueryUniverse,
) -> dict[str, Any]:
    rows = []
    for edge in false_edges:
        intervened, meta = remove_fact(predicted, edge)
        delta = intervention_downstream_delta(predicted, intervened, reference, universe)
        rows.append({"edge": list(edge), "meta": meta, "delta": delta})
    return {"kind": "individual_false_fact", "n": len(rows), "interventions": rows}


def run_grouped_interventions(
    predicted: Dataset,
    reference: Dataset,
    *,
    universe: QueryUniverse,
    missed_affects: list[tuple[str, str, str]],
    missed_produces: list[tuple[str, str, str]],
    gold_attrs: dict[tuple[str, str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    gold_attrs = gold_attrs or {}
    groups = {
        "all_missed_affects": missed_affects,
        "all_missed_produces": missed_produces,
    }
    out = {}
    for name, edges in groups.items():
        cur = deepcopy(predicted)
        applied = []
        for edge in edges:
            attrs = gold_attrs.get(edge, {})
            try:
                cur, meta = add_fact_bundle(
                    cur,
                    edge,
                    incident_attrs=attrs.get("incident_attributes"),
                    lead_time_days=attrs.get("lead_time_days"),
                    label_oracle_attributes=bool(attrs),
                )
                applied.append({"edge": list(edge), "meta": meta})
            except Exception as exc:
                applied.append({"edge": list(edge), "error": str(exc)})
        out[name] = {
            "applied": applied,
            "delta": intervention_downstream_delta(predicted, cur, reference, universe),
        }
    return {"kind": "grouped", "groups": out}
