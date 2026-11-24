"""Construct accepted canonical deltas and reconstructed M1 datasets."""

from __future__ import annotations

from copy import deepcopy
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
from supply_chain_kg.validation import validate_dataset


def collect_accepted_facts(
    candidates: list[CanonicalCandidateAssertion],
) -> tuple[list[AcceptedCanonicalFact], list[dict[str, Any]]]:
    """Deduplicate eligible novel facts; collect corroborations separately."""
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
                    "subject": c.subject.canonical_id,
                    "object": c.object.canonical_id,
                    "reason_codes": list(c.promotion.reason_codes),
                }
            )
            c.materialization_status = "corroboration_only"
            continue

        if not c.promotion.eligible_for_materialization:
            c.materialization_status = "withheld"
            continue

        if c.predicate == Predicate.AFFECTS:
            subj, obj = c.subject.canonical_id, c.object.canonical_id
            if not subj or not obj or not c.incident_attributes:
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
                        "type": c.incident_attributes.get("type"),
                        "start_date": c.incident_attributes.get("start_date"),
                        "status": c.incident_attributes.get("status"),
                    },
                    is_novel=True,
                    supporting_candidate_ids=[c.candidate_id],
                    lineage=[_lineage(c)],
                )
            else:
                novel[fact_id].supporting_candidate_ids.append(c.candidate_id)
                novel[fact_id].lineage.append(_lineage(c))
            c.materialization_status = "accepted"

        elif c.predicate == Predicate.PRODUCES:
            subj, obj = c.subject.canonical_id, c.object.canonical_id
            lt = (c.relationship_attributes or {}).get("lead_time_days")
            if not subj or not obj or not isinstance(lt, int):
                c.materialization_status = "withheld"
                continue
            fact_id = f"FACT-{subj}-{obj}-PRODUCES"
            if fact_id not in novel:
                novel[fact_id] = AcceptedCanonicalFact(
                    fact_id=fact_id,
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=subj,
                    object_canonical_id=obj,
                    relationship_attributes={"lead_time_days": lt},
                    is_novel=True,
                    supporting_candidate_ids=[c.candidate_id],
                    lineage=[_lineage(c)],
                )
            else:
                novel[fact_id].supporting_candidate_ids.append(c.candidate_id)
                novel[fact_id].lineage.append(_lineage(c))
            c.materialization_status = "accepted"
        else:
            c.materialization_status = "not_applicable"

    return list(novel.values()), corroborations


def _lineage(c: CanonicalCandidateAssertion) -> dict[str, Any]:
    return {
        "document_id": c.document_id,
        "document_content_hash": c.document_content_hash,
        "assertion_id": c.assertion_id,
        "candidate_id": c.candidate_id,
        "extraction_configuration_id": c.extraction_configuration_id,
        "evidence_refs": c.evidence_refs,
        "policy_version": c.promotion.policy_version if c.promotion else None,
    }


def apply_delta(base: Dataset, accepted: list[AcceptedCanonicalFact]) -> Dataset:
    """Return a deep-copied dataset with accepted novel facts applied."""
    out = deepcopy(base)
    incident_index = {i.id: i for i in out.incidents}
    produces_keys = {(p.facility_id, p.item_id) for p in out.produces}
    affects_keys = {(a.incident_id, a.facility_id) for a in out.incident_facilities}

    for fact in accepted:
        if fact.predicate == Predicate.PRODUCES:
            key = (fact.subject_canonical_id, fact.object_canonical_id)
            if key in produces_keys:
                continue  # do not overwrite existing lead times
            lt = int(fact.relationship_attributes["lead_time_days"])
            out.produces.append(
                ProducesRecord(
                    facility_id=fact.subject_canonical_id,
                    item_id=fact.object_canonical_id,
                    lead_time_days=lt,
                )
            )
            produces_keys.add(key)
        elif fact.predicate == Predicate.AFFECTS:
            inc_id = fact.subject_canonical_id
            fac_id = fact.object_canonical_id
            attrs = fact.incident_attributes or {}
            if inc_id not in incident_index:
                out.incidents.append(
                    IncidentRecord(
                        id=inc_id,
                        type=IncidentType(attrs["type"]),
                        start_date=date.fromisoformat(str(attrs["start_date"])),
                        status=IncidentStatus(attrs["status"]),
                    )
                )
                incident_index[inc_id] = out.incidents[-1]
            af_key = (inc_id, fac_id)
            if af_key not in affects_keys:
                out.incident_facilities.append(
                    IncidentFacilityRecord(incident_id=inc_id, facility_id=fac_id)
                )
                affects_keys.add(af_key)
    return out


def validate_reconstructed(dataset: Dataset) -> list[str]:
    result = validate_dataset(dataset)
    return [f"{i.code}: {i.message}" for i in result.errors]
