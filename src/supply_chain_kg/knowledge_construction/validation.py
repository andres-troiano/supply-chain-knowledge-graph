"""Deterministic structural/semantic validation independent of promotion."""

from __future__ import annotations

from datetime import date
from typing import Any

from supply_chain_kg.knowledge_construction.models import (
    BENCHMARK_AS_OF_DATE,
    CanonicalCandidateAssertion,
    ResolutionStatus,
    ValidationOutcome,
)
from supply_chain_kg.knowledge_extraction.models import (
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.models import IncidentStatus, IncidentType


def validate_candidate(
    candidate: CanonicalCandidateAssertion,
    *,
    as_of: date = BENCHMARK_AS_OF_DATE,
    existing_incident_ids: set[str] | None = None,
) -> list[ValidationOutcome]:
    outcomes: list[ValidationOutcome] = []

    outcomes.append(
        ValidationOutcome(
            check_id="supported_predicate",
            passed=candidate.predicate in {
                Predicate.OPERATES,
                Predicate.PRODUCES,
                Predicate.AFFECTS,
            },
            message=f"predicate={candidate.predicate.value}",
        )
    )

    # Evidence presence (structural)
    has_evidence = bool(candidate.evidence_refs)
    outcomes.append(
        ValidationOutcome(
            check_id="evidence_present",
            passed=has_evidence,
            message="candidate has evidence references" if has_evidence else "missing evidence",
        )
    )

    # Endpoint type / direction
    outcomes.extend(_endpoint_checks(candidate))

    # Semantic qualifiers
    outcomes.append(
        ValidationOutcome(
            check_id="polarity_positive_for_novel",
            passed=candidate.polarity == Polarity.POSITIVE,
            severity="info",
            message=f"polarity={candidate.polarity.value}",
        )
    )
    outcomes.append(
        ValidationOutcome(
            check_id="modality_asserted",
            passed=candidate.modality == Modality.ASSERTED,
            severity="info",
            message=f"modality={candidate.modality.value}",
        )
    )
    outcomes.append(
        ValidationOutcome(
            check_id="stance_endorsed",
            passed=candidate.source_stance == SourceStance.ENDORSED,
            severity="info",
            message=f"stance={candidate.source_stance.value}",
        )
    )

    # Temporal publication cutoff
    pub = candidate.publication_date
    pub_ok = pub is not None and pub <= as_of
    outcomes.append(
        ValidationOutcome(
            check_id="publication_before_as_of",
            passed=pub_ok,
            message=(
                f"publication_date={pub} as_of={as_of}"
                if pub is not None
                else "missing publication_date"
            ),
        )
    )

    if candidate.predicate == Predicate.AFFECTS:
        outcomes.extend(_affects_attribute_checks(candidate, existing_incident_ids or set()))
    if candidate.predicate == Predicate.PRODUCES:
        outcomes.extend(_produces_attribute_checks(candidate))

    return outcomes


def _endpoint_checks(candidate: CanonicalCandidateAssertion) -> list[ValidationOutcome]:
    out: list[ValidationOutcome] = []
    subj, obj = candidate.subject, candidate.object
    if candidate.predicate == Predicate.AFFECTS:
        ok = (
            subj.entity_type.lower() in {"incident"}
            and obj.entity_type.lower() in {"facility"}
        )
        out.append(
            ValidationOutcome(
                check_id="affects_endpoint_types",
                passed=ok,
                message=f"subject={subj.entity_type} object={obj.entity_type}",
            )
        )
    elif candidate.predicate == Predicate.PRODUCES:
        ok = (
            subj.entity_type.lower() in {"facility"}
            and obj.entity_type.lower() in {"item"}
        )
        out.append(
            ValidationOutcome(
                check_id="produces_endpoint_types",
                passed=ok,
                message=f"subject={subj.entity_type} object={obj.entity_type}",
            )
        )
    elif candidate.predicate == Predicate.OPERATES:
        ok = (
            subj.entity_type.lower() in {"supplier"}
            and obj.entity_type.lower() in {"facility"}
        )
        out.append(
            ValidationOutcome(
                check_id="operates_endpoint_types",
                passed=ok,
                message=f"subject={subj.entity_type} object={obj.entity_type}",
            )
        )
    return out


def _affects_attribute_checks(
    candidate: CanonicalCandidateAssertion,
    existing_incident_ids: set[str],
) -> list[ValidationOutcome]:
    out: list[ValidationOutcome] = []
    attrs = candidate.incident_attributes or {}
    itype = attrs.get("type")
    # Unknown (None) is valid under partial knowledge; non-null must be in vocabulary.
    type_ok = itype is None or itype in {t.value for t in IncidentType}
    out.append(
        ValidationOutcome(
            check_id="incident_type_valid",
            passed=type_ok,
            severity="block" if itype is not None and not type_ok else "info",
            message=f"type={itype}",
        )
    )
    out.append(
        ValidationOutcome(
            check_id="incident_type_present",
            passed=itype is not None,
            severity="info",
            message=f"type_present={itype is not None}",
        )
    )
    start = attrs.get("start_date")
    start_ok = True
    if start is not None:
        try:
            date.fromisoformat(str(start))
        except ValueError:
            start_ok = False
    out.append(
        ValidationOutcome(
            check_id="incident_start_date_present",
            passed=start_ok if start is not None else True,
            severity="block" if start is not None and not start_ok else "info",
            message=f"start_date={start}",
        )
    )
    out.append(
        ValidationOutcome(
            check_id="incident_start_date_known",
            passed=start is not None and start_ok,
            severity="info",
            message=f"start_date_known={start is not None and start_ok}",
        )
    )
    status = attrs.get("status")
    status_ok = status is None or status in {s.value for s in IncidentStatus}
    out.append(
        ValidationOutcome(
            check_id="incident_status_valid",
            passed=status_ok,
            severity="block" if status is not None and not status_ok else "info",
            message=f"status={status}",
        )
    )
    out.append(
        ValidationOutcome(
            check_id="incident_status_present",
            passed=status is not None,
            severity="info",
            message=f"status_present={status is not None}",
        )
    )
    incident_id = candidate.subject.canonical_id
    if incident_id and incident_id in existing_incident_ids:
        out.append(
            ValidationOutcome(
                check_id="incident_id_no_base_collision",
                passed=False,
                message=f"collision with base incident {incident_id}",
            )
        )
    else:
        out.append(
            ValidationOutcome(
                check_id="incident_id_no_base_collision",
                passed=True,
                message="no base collision",
            )
        )
    fac_resolved = (
        candidate.object.resolution_status
        in {ResolutionStatus.ACCEPTED, ResolutionStatus.ORACLE}
        and bool(candidate.object.canonical_id)
    )
    out.append(
        ValidationOutcome(
            check_id="affected_facility_resolved",
            passed=fac_resolved,
            message=f"facility_status={candidate.object.resolution_status.value}",
        )
    )
    return out


def _produces_attribute_checks(candidate: CanonicalCandidateAssertion) -> list[ValidationOutcome]:
    out: list[ValidationOutcome] = []
    attrs = candidate.relationship_attributes or {}
    lt = attrs.get("lead_time_days")
    status = attrs.get("lead_time_status", "missing")
    # Unknown lead time is informationally incomplete, not structurally invalid.
    if lt is None:
        lt_structurally_ok = True
        lt_known = False
    elif isinstance(lt, int) and lt >= 0:
        lt_structurally_ok = True
        lt_known = True
    else:
        lt_structurally_ok = False
        lt_known = False
    out.append(
        ValidationOutcome(
            check_id="lead_time_for_novel",
            passed=lt_known,
            severity="info",
            message=f"lead_time_days={lt} status={status}",
        )
    )
    out.append(
        ValidationOutcome(
            check_id="lead_time_structurally_valid",
            passed=lt_structurally_ok,
            severity="block" if not lt_structurally_ok else "info",
            message=f"lead_time_days={lt} status={status}",
        )
    )
    _ok = {ResolutionStatus.ACCEPTED, ResolutionStatus.ORACLE}
    fac_ok = (
        candidate.subject.resolution_status in _ok
        and bool(candidate.subject.canonical_id)
    )
    item_ok = (
        candidate.object.resolution_status in _ok
        and bool(candidate.object.canonical_id)
    )
    out.append(
        ValidationOutcome(
            check_id="produces_endpoints_resolved",
            passed=fac_ok and item_ok,
            message=f"facility={candidate.subject.resolution_status.value} item={candidate.object.resolution_status.value}",
        )
    )
    return out


def blocking_failures(outcomes: list[ValidationOutcome]) -> list[ValidationOutcome]:
    return [o for o in outcomes if o.severity == "block" and not o.passed]
