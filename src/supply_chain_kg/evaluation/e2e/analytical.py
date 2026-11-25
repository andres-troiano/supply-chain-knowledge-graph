"""Analytical partial-knowledge graphs (in-memory only; never Neo4j-materializable)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.models import (
    AcceptedCanonicalFact,
    CanonicalCandidateAssertion,
)
from supply_chain_kg.knowledge_extraction.models import Predicate
from supply_chain_kg.models import (
    Dataset,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ProducesRecord,
)


@dataclass
class AnalyticalIncident:
    id: str
    type: str | None
    start_date: date | None
    status: str | None  # genuinely unknown when None


@dataclass
class AnalyticalProduces:
    facility_id: str
    item_id: str
    lead_time_days: int | None  # genuinely unknown when None


@dataclass
class AnalyticalDataset:
    """Duck-typed dataset for structural Q4–Q7 when descriptive attrs may be absent."""

    suppliers: list[Any]
    facilities: list[Any]
    items: list[Any]
    customers: list[Any]
    orders: list[Any]
    incidents: list[Any]
    produces: list[Any]
    used_in: list[Any]
    order_items: list[Any]
    incident_facilities: list[Any]
    materializable: bool = False
    analytical_variant: str = "D?"
    unknown_incident_status_ids: list[str] = field(default_factory=list)
    unknown_lead_time_keys: list[tuple[str, str]] = field(default_factory=list)

    def assert_not_materializable(self) -> None:
        if self.materializable:
            raise RuntimeError("unexpected materializable analytical dataset")
        raise PermissionError(
            f"Analytical graph {self.analytical_variant} cannot be materialized into Neo4j"
        )


def collect_accepted_facts_analytical(
    candidates: list[CanonicalCandidateAssertion],
    *,
    require_incident_status: bool,
    require_produces_lead_time: bool,
) -> tuple[list[AcceptedCanonicalFact], list[dict[str, Any]]]:
    """Like collect_accepted_facts but allows missing optional descriptive attributes."""
    novel: dict[str, AcceptedCanonicalFact] = {}
    corroborations: list[dict[str, Any]] = []

    for c in candidates:
        if c.promotion is None:
            continue
        disp = c.promotion.primary_disposition
        if disp in {
            IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_CORROBORATION,
        }:
            corroborations.append(
                {
                    "candidate_id": c.candidate_id,
                    "disposition": disp.value,
                    "predicate": c.predicate.value,
                }
            )
            c.materialization_status = "corroboration_only"
            continue

        if not c.promotion.eligible_for_materialization:
            c.materialization_status = "withheld"
            continue

        if c.predicate == Predicate.AFFECTS:
            subj, obj = c.subject.canonical_id, c.object.canonical_id
            attrs = c.incident_attributes or {}
            if not subj or not obj:
                c.materialization_status = "withheld"
                continue
            # Historical D1/D2 analytical path still requires type + start_date;
            # only status/lead-time optionality varies by counterfactual controls.
            if not attrs.get("type") or not attrs.get("start_date"):
                c.materialization_status = "withheld"
                continue
            if require_incident_status and not attrs.get("status"):
                c.materialization_status = "withheld"
                continue
            fact_id = f"FACT-{subj}-{obj}"
            if fact_id not in novel:
                novel[fact_id] = AcceptedCanonicalFact(
                    fact_id=fact_id,
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=subj,
                    object_canonical_id=obj,
                    incident_attributes={
                        "type": attrs.get("type"),
                        "start_date": attrs.get("start_date"),
                        "status": attrs.get("status"),
                        "description": attrs.get("description"),
                    },
                    is_novel=True,
                    supporting_candidate_ids=[c.candidate_id],
                    lineage=[],
                )
            else:
                novel[fact_id].supporting_candidate_ids.append(c.candidate_id)
            c.materialization_status = "accepted"

        elif c.predicate == Predicate.PRODUCES:
            subj, obj = c.subject.canonical_id, c.object.canonical_id
            lt = (c.relationship_attributes or {}).get("lead_time_days")
            if not subj or not obj:
                c.materialization_status = "withheld"
                continue
            if require_produces_lead_time and not isinstance(lt, int):
                c.materialization_status = "withheld"
                continue
            fact_id = f"FACT-{subj}-{obj}-PRODUCES"
            rel_attrs: dict[str, Any] = {}
            if isinstance(lt, int):
                rel_attrs["lead_time_days"] = lt
            else:
                rel_attrs["lead_time_days"] = None
                rel_attrs["lead_time_unknown"] = True
            if fact_id not in novel:
                novel[fact_id] = AcceptedCanonicalFact(
                    fact_id=fact_id,
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=subj,
                    object_canonical_id=obj,
                    relationship_attributes=rel_attrs,
                    is_novel=True,
                    supporting_candidate_ids=[c.candidate_id],
                    lineage=[],
                )
            else:
                novel[fact_id].supporting_candidate_ids.append(c.candidate_id)
            c.materialization_status = "accepted"
        else:
            c.materialization_status = "not_applicable"

    return list(novel.values()), corroborations


def apply_delta_analytical(
    base: Dataset,
    accepted: list[AcceptedCanonicalFact],
    *,
    variant: str,
) -> AnalyticalDataset:
    """Apply accepted facts allowing unknown descriptive attributes."""
    out = AnalyticalDataset(
        suppliers=list(base.suppliers),
        facilities=list(base.facilities),
        items=list(base.items),
        customers=list(base.customers),
        orders=list(base.orders),
        incidents=list(base.incidents),
        produces=list(base.produces),
        used_in=list(base.used_in),
        order_items=list(base.order_items),
        incident_facilities=list(base.incident_facilities),
        materializable=False,
        analytical_variant=variant,
    )
    incident_index = {i.id: i for i in out.incidents}
    produces_keys = {(p.facility_id, p.item_id) for p in out.produces}
    affects_keys = {(a.incident_id, a.facility_id) for a in out.incident_facilities}

    for fact in accepted:
        if fact.predicate == Predicate.PRODUCES:
            key = (fact.subject_canonical_id, fact.object_canonical_id)
            if key in produces_keys:
                continue
            lt = fact.relationship_attributes.get("lead_time_days")
            if isinstance(lt, int):
                out.produces.append(
                    ProducesRecord(
                        facility_id=fact.subject_canonical_id,
                        item_id=fact.object_canonical_id,
                        lead_time_days=lt,
                    )
                )
            else:
                out.produces.append(
                    AnalyticalProduces(
                        facility_id=fact.subject_canonical_id,
                        item_id=fact.object_canonical_id,
                        lead_time_days=None,
                    )
                )
                out.unknown_lead_time_keys.append(key)
            produces_keys.add(key)
        elif fact.predicate == Predicate.AFFECTS:
            inc_id = fact.subject_canonical_id
            fac_id = fact.object_canonical_id
            attrs = fact.incident_attributes or {}
            if inc_id not in incident_index:
                status_raw = attrs.get("status")
                itype = attrs.get("type")
                start = attrs.get("start_date")
                if status_raw and itype and start:
                    rec = IncidentRecord(
                        id=inc_id,
                        type=IncidentType(itype),
                        start_date=date.fromisoformat(str(start)),
                        status=IncidentStatus(status_raw),
                    )
                else:
                    rec = AnalyticalIncident(
                        id=inc_id,
                        type=str(itype) if itype else None,
                        start_date=date.fromisoformat(str(start)) if start else None,
                        status=str(status_raw) if status_raw else None,
                    )
                    if status_raw is None:
                        out.unknown_incident_status_ids.append(inc_id)
                out.incidents.append(rec)
                incident_index[inc_id] = rec
            af_key = (inc_id, fac_id)
            if af_key not in affects_keys:
                out.incident_facilities.append(
                    IncidentFacilityRecord(incident_id=inc_id, facility_id=fac_id)
                )
                affects_keys.add(af_key)
    return out


def dataset_from_analytical_if_complete(analytical: AnalyticalDataset) -> Dataset | None:
    """Return a canonical Dataset only when every incident/produces row is fully typed."""
    if analytical.unknown_incident_status_ids or analytical.unknown_lead_time_keys:
        return None
    try:
        return Dataset(
            suppliers=list(analytical.suppliers),
            facilities=list(analytical.facilities),
            items=list(analytical.items),
            customers=list(analytical.customers),
            orders=list(analytical.orders),
            incidents=list(analytical.incidents),
            produces=list(analytical.produces),
            used_in=list(analytical.used_in),
            order_items=list(analytical.order_items),
            incident_facilities=list(analytical.incident_facilities),
        )
    except Exception:
        return None


def clone_dataset(dataset: Dataset) -> Dataset:
    return deepcopy(dataset)
