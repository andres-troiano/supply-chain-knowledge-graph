"""Deterministic promotion policy for canonical candidate assertions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.models import (
    BENCHMARK_AS_OF_DATE,
    CONSTRUCTION_POLICY_VERSION,
    M3_CONSTRUCTION_POLICY_VERSION,
    CanonicalCandidateAssertion,
    EndpointResolution,
    PromotionDecision,
    ResolutionStatus,
    ValidationOutcome,
)
from supply_chain_kg.knowledge_construction.validation import validate_candidate
from supply_chain_kg.knowledge_extraction.models import (
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)


@dataclass(frozen=True)
class PromotionControls:
    """Policy controls; ablation/counterfactual variants flip one factor.

    Completeness gates (``require_incident_*`` / ``require_produces_lead_time``)
    control whether *missing* descriptive attributes block novel acceptance.
    Invalid non-null values are always rejected regardless of these flags.
    """

    enforce_modality: bool = True
    enforce_stance: bool = True
    enforce_assertion_temporal: bool = True
    enforce_identity_abstention: bool = True
    enforce_polarity: bool = True
    require_incident_type: bool = True
    require_incident_start_date: bool = True
    require_incident_status: bool = True
    require_produces_lead_time: bool = True
    # Diagnostic only: never materialize when True without explicit analytical path.
    analytical_partial_knowledge: bool = False
    policy_version: str = M3_CONSTRUCTION_POLICY_VERSION


# Historical M3 frozen policy (completeness required). Used by M3.4 matrix / ablations.
FROZEN_PROMOTION_CONTROLS = PromotionControls()

# M4.1 default: descriptive incompleteness does not block semantic acceptance.
M4_1_PROMOTION_CONTROLS = PromotionControls(
    require_incident_type=False,
    require_incident_start_date=False,
    require_incident_status=False,
    require_produces_lead_time=False,
    policy_version=CONSTRUCTION_POLICY_VERSION,
)


def _force_accept_top_candidate(ep: EndpointResolution) -> EndpointResolution:
    """V4 diagnostic: accept top legitimate candidate when abstaining on ambiguity."""
    if ep.resolution_status != ResolutionStatus.AMBIGUOUS:
        return ep
    cands = list(ep.candidates or [])
    if not cands:
        return ep
    scored: list[tuple[float, str]] = []
    for c in cands:
        cid = c.get("canonical_id") or c.get("id")
        if not cid:
            continue
        score = float(c.get("score", c.get("similarity", 0.0)) or 0.0)
        scored.append((score, str(cid)))
    if not scored:
        return ep
    scored.sort(key=lambda t: (-t[0], t[1]))
    chosen = scored[0][1]
    return ep.model_copy(
        update={
            "resolution_status": ResolutionStatus.ACCEPTED,
            "canonical_id": chosen,
            "reason": (ep.reason or "") + "|ablation_v4_force_accept_top",
        }
    )


def _safe_primary(candidates: list[IntegrationDisposition]) -> IntegrationDisposition:
    """Pick primary disposition; map unknown INVALID if structural failure."""
    # IntegrationDisposition may not have INVALID — use OUTSIDE_MATERIALIZATION_SCOPE
    order = [
        IntegrationDisposition.REJECTED_OR_UNENDORSED,
        IntegrationDisposition.POSSIBLE_ONLY,
        IntegrationDisposition.PLANNED_OR_CONDITIONAL,
        IntegrationDisposition.NEGATIVE_ASSERTION,
        IntegrationDisposition.HISTORICAL_NOT_CURRENT,
        IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE,
        IntegrationDisposition.ATTRIBUTE_CONFLICT,
        IntegrationDisposition.UNRESOLVED_ENTITY,
        IntegrationDisposition.AMBIGUOUS_ENTITY,
        IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE,
        IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE,
        IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
        IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
        IntegrationDisposition.ELIGIBLE_CORROBORATION,
        IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
    ]
    for d in order:
        if d in candidates:
            return d
    return candidates[0] if candidates else IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE


def evaluate_candidate(
    candidate: CanonicalCandidateAssertion,
    *,
    base_produces: dict[tuple[str, str], int | None],
    base_operates: dict[str, str],
    existing_incident_ids: set[str],
    batch_conflict_group_id: str | None = None,
    as_of: date = BENCHMARK_AS_OF_DATE,
    controls: PromotionControls | None = None,
) -> PromotionDecision:
    """Evaluate promotion without accessing gold eligibility labels.

    When ``controls`` is omitted, the historical M3 frozen policy is applied so
    M3 evaluation helpers remain reproducible. Live construction defaults to
    :data:`M4_1_PROMOTION_CONTROLS` via :class:`ConstructionConfig`.
    """
    ctrl = controls or FROZEN_PROMOTION_CONTROLS

    # V4: optionally force-accept ambiguous endpoints with legitimate candidates.
    if not ctrl.enforce_identity_abstention:
        candidate = candidate.model_copy(
            update={
                "subject": _force_accept_top_candidate(candidate.subject),
                "object": _force_accept_top_candidate(candidate.object),
            }
        )

    outcomes = validate_candidate(
        candidate,
        as_of=as_of,
        existing_incident_ids=existing_incident_ids,
    )
    reasons: list[str] = []
    dispositions: list[IntegrationDisposition] = []

    # Structural invalidity
    for o in outcomes:
        if o.check_id.endswith("_endpoint_types") and not o.passed:
            reasons.append("invalid_endpoint_types")
            dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
        if o.check_id == "evidence_present" and not o.passed:
            reasons.append("missing_evidence")
            dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
        if o.check_id == "publication_before_as_of" and not o.passed:
            reasons.append("temporal_cutoff")
            dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
        if o.check_id == "incident_id_no_base_collision" and not o.passed:
            reasons.append("incident_id_collision")
            dispositions.append(IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE)

    if ctrl.enforce_stance:
        if candidate.source_stance in {SourceStance.REJECTED, SourceStance.UNCLEAR}:
            reasons.append("rejected_or_unendorsed_stance")
            dispositions.append(IntegrationDisposition.REJECTED_OR_UNENDORSED)
        elif candidate.source_stance == SourceStance.REPORTED:
            reasons.append("reported_not_endorsed")
            dispositions.append(IntegrationDisposition.REJECTED_OR_UNENDORSED)

    if ctrl.enforce_modality:
        if candidate.modality == Modality.POSSIBLE:
            reasons.append("possible_only")
            dispositions.append(IntegrationDisposition.POSSIBLE_ONLY)
        elif candidate.modality in {Modality.PLANNED, Modality.CONDITIONAL}:
            reasons.append("planned_or_conditional")
            dispositions.append(IntegrationDisposition.PLANNED_OR_CONDITIONAL)

    if ctrl.enforce_polarity and candidate.polarity == Polarity.NEGATIVE:
        reasons.append("negative_assertion")
        dispositions.append(IntegrationDisposition.NEGATIVE_ASSERTION)

    # Endpoint resolution
    for ep, label in ((candidate.subject, "subject"), (candidate.object, "object")):
        if candidate.predicate == Predicate.OPERATES:
            # OPERATES never promotes novel ownership; resolution still informative
            continue
        if candidate.predicate == Predicate.AFFECTS and label == "subject":
            # Incident subject is newly assigned, not master-linked
            continue
        if ep.resolution_status == ResolutionStatus.AMBIGUOUS:
            reasons.append(f"ambiguous_{label}")
            dispositions.append(IntegrationDisposition.AMBIGUOUS_ENTITY)
        elif ep.resolution_status == ResolutionStatus.UNRESOLVED:
            reasons.append(f"unresolved_{label}")
            dispositions.append(IntegrationDisposition.UNRESOLVED_ENTITY)
        # ACCEPTED and ORACLE are successful resolutions; NEW_INCIDENT handled separately.

    if candidate.predicate == Predicate.PRODUCES:
        _evaluate_produces(
            candidate,
            base_produces=base_produces,
            reasons=reasons,
            dispositions=dispositions,
            as_of=as_of,
            controls=ctrl,
        )
    elif candidate.predicate == Predicate.AFFECTS:
        _evaluate_affects(
            candidate,
            outcomes=outcomes,
            reasons=reasons,
            dispositions=dispositions,
            controls=ctrl,
        )
    elif candidate.predicate == Predicate.OPERATES:
        _evaluate_operates(
            candidate,
            base_operates=base_operates,
            reasons=reasons,
            dispositions=dispositions,
        )

    if batch_conflict_group_id:
        reasons.append("batch_conflict")
        # Prefer attribute_conflict for lead-time clashes already tagged; else outside scope
        if IntegrationDisposition.ATTRIBUTE_CONFLICT not in dispositions:
            dispositions.append(IntegrationDisposition.ATTRIBUTE_CONFLICT)

    # Eligible novel / corroboration only if no blockers
    blockers = [
        d
        for d in dispositions
        if d
        not in {
            IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
            IntegrationDisposition.ELIGIBLE_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
        }
    ]
    if not blockers:
        # dispositions may already contain eligible_* from predicate helpers
        if not dispositions:
            dispositions.append(IntegrationDisposition.ELIGIBLE_NOVEL_FACT)
            reasons.append("eligible_novel_fact")
    else:
        # strip any eligible markers when blockers present
        dispositions = [d for d in dispositions if d not in {
            IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
            IntegrationDisposition.ELIGIBLE_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
            IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
        }] or blockers

    primary = _safe_primary(dispositions)
    eligible = primary in {
        IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
    }
    # Corroborations are not novel materializations
    return PromotionDecision(
        candidate_id=candidate.candidate_id,
        primary_disposition=primary,
        reason_codes=list(dict.fromkeys(reasons)),
        eligible_for_materialization=eligible,
        conflict_group_id=batch_conflict_group_id,
        policy_version=ctrl.policy_version,
        validation_outcomes=outcomes,
    )


def _evaluate_produces(
    candidate: CanonicalCandidateAssertion,
    *,
    base_produces: dict[tuple[str, str], int | None],
    reasons: list[str],
    dispositions: list[IntegrationDisposition],
    as_of: date,
    controls: PromotionControls = FROZEN_PROMOTION_CONTROLS,
) -> None:
    fac = candidate.subject.canonical_id
    item = candidate.object.canonical_id
    attrs = candidate.relationship_attributes or {}
    lt = attrs.get("lead_time_days")
    lt_status = attrs.get("lead_time_status", "missing")
    ceased = attrs.get("ceased_as_of")

    # Historical / ceased production is not current materialization
    if controls.enforce_assertion_temporal:
        if candidate.temporal_scope == TemporalScope.HISTORICAL or ceased:
            reasons.append("historical_not_current")
            dispositions.append(IntegrationDisposition.HISTORICAL_NOT_CURRENT)
            return
        if candidate.temporal_scope == TemporalScope.FUTURE:
            reasons.append("future_not_current")
            dispositions.append(IntegrationDisposition.PLANNED_OR_CONDITIONAL)
            return
        if candidate.temporal_scope == TemporalScope.UNSPECIFIED:
            reasons.append("unspecified_temporal_scope")
            dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
            return

    # Publication cutoff always preserved (never introduce future publications).
    if candidate.publication_date and candidate.publication_date > as_of:
        reasons.append("temporal_cutoff")
        dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
        return

    if not fac or not item:
        return  # unresolved already recorded

    key = (fac, item)
    if key in base_produces:
        existing_lt = base_produces[key]
        if lt is None or lt_status == "missing":
            reasons.append("relationship_corroboration")
            dispositions.append(IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION)
        elif existing_lt is None:
            # Incoming supplies a lead time for a known edge with unknown LT (completion
            # is not applied by apply_delta; M4.3 covers authorized attribute updates).
            reasons.append("attribute_corroboration")
            dispositions.append(IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION)
        elif isinstance(lt, int) and lt == existing_lt:
            reasons.append("attribute_corroboration")
            dispositions.append(IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION)
        else:
            reasons.append("attribute_conflict_lead_time")
            dispositions.append(IntegrationDisposition.ATTRIBUTE_CONFLICT)
        return

    # Novel PRODUCES: lead time optional under M4.1; ambiguous stated values never become unknown.
    lead_time_ok = isinstance(lt, int) and lt >= 0 and lt_status != "ambiguous"
    if controls.require_produces_lead_time and not lead_time_ok:
        reasons.append("missing_required_lead_time")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
        return
    if not controls.require_produces_lead_time and lt_status == "ambiguous":
        # Optionality does not convert invalid/ambiguous explicit values into missing.
        reasons.append("ambiguous_lead_time_not_optional")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
        return
    if lt is not None and not isinstance(lt, int):
        reasons.append("invalid_lead_time")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
        return
    if isinstance(lt, int) and lt < 0:
        reasons.append("invalid_lead_time")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
        return

    reasons.append("eligible_novel_produces")
    dispositions.append(IntegrationDisposition.ELIGIBLE_NOVEL_FACT)


def _outcome_failed(outcomes: list[ValidationOutcome], check_id: str) -> bool:
    return any(o.check_id == check_id and not o.passed for o in outcomes)


def _evaluate_affects(
    candidate: CanonicalCandidateAssertion,
    *,
    outcomes: list[ValidationOutcome],
    reasons: list[str],
    dispositions: list[IntegrationDisposition],
    controls: PromotionControls = FROZEN_PROMOTION_CONTROLS,
) -> None:
    # Historical incidents remain eligible (structural exposure questions).
    if controls.enforce_assertion_temporal:
        if candidate.temporal_scope == TemporalScope.FUTURE:
            reasons.append("future_incident")
            dispositions.append(IntegrationDisposition.PLANNED_OR_CONDITIONAL)
            return
        if candidate.temporal_scope == TemporalScope.UNSPECIFIED:
            reasons.append("unspecified_temporal_scope_info")

    attrs = candidate.incident_attributes or {}

    # Invalid known values always block; missing values block only when required.
    if _outcome_failed(outcomes, "incident_type_valid"):
        reasons.append(
            "invalid_incident_type" if attrs.get("type") is not None else "missing_incident_type"
        )
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
    elif controls.require_incident_type and not attrs.get("type"):
        reasons.append("missing_incident_type")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)

    if _outcome_failed(outcomes, "incident_start_date_present"):
        # Under M4.1 validation, this check fails only for malformed non-null dates.
        reasons.append(
            "invalid_incident_date" if attrs.get("start_date") is not None else "missing_incident_date"
        )
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
    elif controls.require_incident_start_date and not attrs.get("start_date"):
        reasons.append("missing_incident_date")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)

    if _outcome_failed(outcomes, "incident_status_valid"):
        reasons.append(
            "invalid_incident_status"
            if attrs.get("status") is not None
            else "missing_incident_status"
        )
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)
    elif controls.require_incident_status and not attrs.get("status"):
        reasons.append("missing_incident_status")
        dispositions.append(IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE)

    if _outcome_failed(outcomes, "affected_facility_resolved"):
        reasons.append("unresolved_facility")
        dispositions.append(IntegrationDisposition.UNRESOLVED_ENTITY)

    # If no blockers added beyond prior ones, mark eligible
    if not any(
        d
        in {
            IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE,
            IntegrationDisposition.UNRESOLVED_ENTITY,
            IntegrationDisposition.AMBIGUOUS_ENTITY,
            IntegrationDisposition.POSSIBLE_ONLY,
            IntegrationDisposition.PLANNED_OR_CONDITIONAL,
            IntegrationDisposition.NEGATIVE_ASSERTION,
            IntegrationDisposition.REJECTED_OR_UNENDORSED,
            IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE,
            IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE,
        }
        for d in dispositions
    ):
        polarity_ok = (not controls.enforce_polarity) or candidate.polarity == Polarity.POSITIVE
        modality_ok = (not controls.enforce_modality) or candidate.modality == Modality.ASSERTED
        if polarity_ok and modality_ok:
            fac_ok = candidate.object.resolution_status in {
                ResolutionStatus.ACCEPTED,
                ResolutionStatus.ORACLE,
            }
            if fac_ok and candidate.object.canonical_id:
                type_ok = bool(attrs.get("type")) if controls.require_incident_type else True
                date_ok = bool(attrs.get("start_date")) if controls.require_incident_start_date else True
                status_ok = bool(attrs.get("status")) if controls.require_incident_status else True
                if type_ok and date_ok and status_ok:
                    reasons.append("eligible_novel_affects")
                    dispositions.append(IntegrationDisposition.ELIGIBLE_NOVEL_FACT)


def _evaluate_operates(
    candidate: CanonicalCandidateAssertion,
    *,
    base_operates: dict[str, str],
    reasons: list[str],
    dispositions: list[IntegrationDisposition],
) -> None:
    """ERP remains authoritative — never promote novel ownership changes."""
    fac = candidate.object.canonical_id
    sup = candidate.subject.canonical_id
    if not fac or not sup:
        if candidate.object.resolution_status == ResolutionStatus.AMBIGUOUS:
            dispositions.append(IntegrationDisposition.AMBIGUOUS_ENTITY)
            reasons.append("ambiguous_facility")
        elif candidate.subject.resolution_status == ResolutionStatus.AMBIGUOUS:
            dispositions.append(IntegrationDisposition.AMBIGUOUS_ENTITY)
            reasons.append("ambiguous_supplier")
        else:
            dispositions.append(IntegrationDisposition.UNRESOLVED_ENTITY)
            reasons.append("unresolved_operates_endpoint")
        return

    authoritative = base_operates.get(fac)
    if authoritative == sup and candidate.polarity == Polarity.POSITIVE:
        reasons.append("ownership_corroboration")
        dispositions.append(IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION)
        return
    if authoritative is not None and authoritative != sup:
        reasons.append("ownership_conflict_with_erp")
        dispositions.append(IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE)
        return
    reasons.append("operates_outside_materialization_scope")
    dispositions.append(IntegrationDisposition.OUTSIDE_MATERIALIZATION_SCOPE)
