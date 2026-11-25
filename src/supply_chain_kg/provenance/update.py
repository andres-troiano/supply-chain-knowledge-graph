"""M4.3 — narrowly scoped authorized incident-status updates.

This is an elementary knowledge-maintenance demonstration, not a general update
engine. Assumptions: single-writer / sequential processing; explicit canonical
incident identity; trusted-caller authorization (not automatic authority ranking).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from neo4j import Session

from supply_chain_kg.database import ensure_constraints
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
)
from supply_chain_kg.models import IncidentStatus
from supply_chain_kg.provenance.identity import (
    assertion_uid,
    attribute_fact_id,
)
from supply_chain_kg.provenance.models import (
    ProvAssertionRecord,
    ProvAttributeFactRecord,
    ProvDecisionRecord,
    ProvDocumentRecord,
    ProvenanceBundle,
    ProvSupportLink,
)
from supply_chain_kg.provenance.write import (
    ensure_provenance_constraints,
    _write_provenance_tx,
)

AUTHORIZED_ATTRIBUTE_UPDATE = "authorized_attribute_update"
UPDATE_POLICY_VERSION = "m4.3-incident-status-1.0.0"


class IncidentStatusUpdateError(ValueError):
    """Raised when an authorized status update is rejected (no partial writes)."""


@dataclass(frozen=True)
class UpdateAuthorization:
    """Explicit trusted-caller authorization for one update operation."""

    authorization_id: str
    authorized_by: str
    reason: str

    def __post_init__(self) -> None:
        if not self.authorization_id.strip():
            raise IncidentStatusUpdateError("authorization_id must be non-empty")
        if not self.authorized_by.strip():
            raise IncidentStatusUpdateError("authorized_by must be non-empty")
        if not self.reason.strip():
            raise IncidentStatusUpdateError("authorization reason must be non-empty")


@dataclass(frozen=True)
class StatusUpdateEvidence:
    """Documentary evidence package asserting a specific incident status."""

    document: Document
    local_assertion_id: str
    incident_id: str
    asserted_status: IncidentStatus
    evidence_spans: list[dict[str, Any]]
    polarity: Polarity = Polarity.POSITIVE
    modality: Modality = Modality.ASSERTED
    source_stance: SourceStance = SourceStance.ENDORSED
    temporal_scope: str = "current_at_publication"
    notes: str | None = None


@dataclass(frozen=True)
class IncidentStatusUpdateResult:
    incident_id: str
    previous_status: str | None
    new_status: str
    decision_uid: str
    applied: bool
    idempotent_replay: bool


def status_update_decision_uid(
    *,
    incident_id: str,
    expected_status: IncidentStatus | None,
    new_status: IncidentStatus,
    assertion_uid_value: str,
    authorization_id: str,
) -> str:
    """Stable identity for one authorized enrichment/revision operation."""
    prev = "unknown" if expected_status is None else expected_status.value
    return (
        f"DEC-UPD-{incident_id}-status-{prev}-{new_status.value}-"
        f"{assertion_uid_value}-{authorization_id}"
    )


def _normalize_graph_status(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw)
    return text if text else None


def _read_incident_status(tx, incident_id: str) -> str | None:
    row = tx.run(
        """
        MATCH (inc:Incident {id: $incident_id})
        RETURN inc.status AS status
        """,
        incident_id=incident_id,
    ).single()
    if row is None:
        raise IncidentStatusUpdateError(f"unknown incident id: {incident_id}")
    return _normalize_graph_status(row["status"])


def _decision_exists(tx, decision_uid: str) -> bool:
    row = tx.run(
        """
        MATCH (d:ProvDecision {decision_uid: $decision_uid})
        RETURN d.decision_uid AS decision_uid
        """,
        decision_uid=decision_uid,
    ).single()
    return row is not None


def _validate_evidence(
    evidence: StatusUpdateEvidence,
    *,
    incident_id: str,
    new_status: IncidentStatus,
) -> None:
    if evidence.incident_id != incident_id:
        raise IncidentStatusUpdateError(
            f"evidence incident_id {evidence.incident_id!r} does not match "
            f"target {incident_id!r}"
        )
    if evidence.asserted_status != new_status:
        raise IncidentStatusUpdateError(
            f"evidence asserted_status {evidence.asserted_status.value!r} does not "
            f"match new_status {new_status.value!r}"
        )
    if evidence.polarity != Polarity.POSITIVE:
        raise IncidentStatusUpdateError(
            "supporting evidence must be positive polarity; "
            "do not promote negative/withheld claims via authorization alone"
        )
    if evidence.modality != Modality.ASSERTED:
        raise IncidentStatusUpdateError("supporting evidence must have asserted modality")
    if evidence.source_stance != SourceStance.ENDORSED:
        raise IncidentStatusUpdateError("supporting evidence must be endorsed")
    if not evidence.evidence_spans:
        raise IncidentStatusUpdateError("supporting evidence spans are required")
    if not evidence.local_assertion_id.strip():
        raise IncidentStatusUpdateError("local_assertion_id must be non-empty")


def _build_update_bundle(
    *,
    incident_id: str,
    expected_status: IncidentStatus | None,
    new_status: IncidentStatus,
    evidence: StatusUpdateEvidence,
    authorization: UpdateAuthorization,
    decision_uid: str,
) -> ProvenanceBundle:
    auid = assertion_uid(evidence.document.document_id, evidence.local_assertion_id)
    prev = None if expected_status is None else expected_status.value
    afid = attribute_fact_id("entity", incident_id, "status", new_status.value)
    doc = evidence.document
    return ProvenanceBundle(
        metadata={
            "path": "authorized_incident_status_update",
            "policy_version": UPDATE_POLICY_VERSION,
        },
        documents=[
            ProvDocumentRecord(
                document_id=doc.document_id,
                content_hash=doc.content_hash,
                title=doc.title,
                publication_date=(
                    doc.publication_date.isoformat() if doc.publication_date else None
                ),
                text=doc.text,
                source_type=doc.document_type.value,
            )
        ],
        assertions=[
            ProvAssertionRecord(
                assertion_uid=auid,
                document_id=doc.document_id,
                local_assertion_id=evidence.local_assertion_id,
                predicate=Predicate.AFFECTS.value,
                polarity=evidence.polarity.value,
                modality=evidence.modality.value,
                temporal_scope=evidence.temporal_scope,
                source_stance=evidence.source_stance.value,
                subject_ref_json=json.dumps(
                    {
                        "entity_type": "Incident",
                        "canonical_id": incident_id,
                        "role": "subject",
                    },
                    sort_keys=True,
                ),
                object_ref_json="{}",
                relationship_attributes_json="{}",
                evidence_spans_json=json.dumps(evidence.evidence_spans, sort_keys=True),
                notes=evidence.notes,
            )
        ],
        decisions=[
            ProvDecisionRecord(
                decision_uid=decision_uid,
                candidate_id=f"UPD-{incident_id}:{evidence.local_assertion_id}",
                assertion_uid=auid,
                document_id=doc.document_id,
                predicate=Predicate.AFFECTS.value,
                disposition=AUTHORIZED_ATTRIBUTE_UPDATE,
                reason_codes_json=json.dumps(
                    ["authorized_incident_status_update", authorization.reason],
                    sort_keys=True,
                ),
                eligible_for_materialization=True,
                materialization_status="accepted",
                policy_version=UPDATE_POLICY_VERSION,
                subject_canonical_id=incident_id,
                subject_resolution_status="accepted",
                incident_attributes_json=json.dumps(
                    {"status": new_status.value}, sort_keys=True
                ),
                evidence_refs_json=json.dumps(evidence.evidence_spans, sort_keys=True),
                support_role="supports",
                update_attribute="status",
                previous_value=prev,
                new_value=new_status.value,
                authorization_json=json.dumps(
                    {
                        "authorization_id": authorization.authorization_id,
                        "authorized_by": authorization.authorized_by,
                        "reason": authorization.reason,
                    },
                    sort_keys=True,
                ),
            )
        ],
        attribute_facts=[
            ProvAttributeFactRecord(
                attr_fact_id=afid,
                owner_kind="entity",
                owner_id=incident_id,
                attribute_name="status",
                value=new_status.value,
            )
        ],
        support_links=[
            ProvSupportLink(
                source_kind="decision",
                source_id=decision_uid,
                target_kind="attribute",
                target_id=afid,
                role="supports",
                contributed_attributes_json=json.dumps(["status"]),
            )
        ],
    )


def _update_incident_status_tx(
    tx,
    *,
    incident_id: str,
    expected_status: IncidentStatus | None,
    new_status: IncidentStatus,
    evidence: StatusUpdateEvidence,
    authorization: UpdateAuthorization,
) -> IncidentStatusUpdateResult:
    _validate_evidence(evidence, incident_id=incident_id, new_status=new_status)
    auid = assertion_uid(evidence.document.document_id, evidence.local_assertion_id)
    decision_uid = status_update_decision_uid(
        incident_id=incident_id,
        expected_status=expected_status,
        new_status=new_status,
        assertion_uid_value=auid,
        authorization_id=authorization.authorization_id,
    )

    # Identical prior successful update → idempotent no-op (even if status later changed).
    if _decision_exists(tx, decision_uid):
        current = _read_incident_status(tx, incident_id)
        return IncidentStatusUpdateResult(
            incident_id=incident_id,
            previous_status=(
                None if expected_status is None else expected_status.value
            ),
            new_status=new_status.value,
            decision_uid=decision_uid,
            applied=False,
            idempotent_replay=True,
        )

    current = _read_incident_status(tx, incident_id)
    expected_norm = None if expected_status is None else expected_status.value
    if current != expected_norm:
        raise IncidentStatusUpdateError(
            f"expected_status precondition failed for {incident_id}: "
            f"expected {expected_norm!r}, found {current!r}"
        )

    bundle = _build_update_bundle(
        incident_id=incident_id,
        expected_status=expected_status,
        new_status=new_status,
        evidence=evidence,
        authorization=authorization,
        decision_uid=decision_uid,
    )
    _write_provenance_tx(tx, bundle)
    tx.run(
        """
        MATCH (inc:Incident {id: $incident_id})
        SET inc.status = $new_status
        """,
        incident_id=incident_id,
        new_status=new_status.value,
    )
    return IncidentStatusUpdateResult(
        incident_id=incident_id,
        previous_status=current,
        new_status=new_status.value,
        decision_uid=decision_uid,
        applied=True,
        idempotent_replay=False,
    )


def update_incident_status(
    session: Session,
    *,
    incident_id: str,
    expected_status: IncidentStatus | None,
    new_status: IncidentStatus,
    evidence: StatusUpdateEvidence,
    authorization: UpdateAuthorization,
) -> IncidentStatusUpdateResult:
    """Authorize and apply an incident status enrichment or revision.

    Parameters
    ----------
    incident_id:
        Existing canonical incident identity (must already be in Neo4j).
    expected_status:
        Precondition on the current canonical status (``None`` = unknown).
    new_status:
        Target ``IncidentStatus`` (must match ``evidence.asserted_status``).
    evidence:
        Positive, endorsed documentary assertion for the target status.
    authorization:
        Explicit trusted-caller acceptance of this change.

    Guarantees
    ----------
    - Validation and writes run in one Neo4j write transaction.
    - Rejected operations leave canonical knowledge and provenance unchanged.
    - Identical successful updates are idempotent no-ops and will not revert a
      later status change.
    """
    if not isinstance(new_status, IncidentStatus):
        raise IncidentStatusUpdateError(f"invalid target status: {new_status!r}")
    if expected_status is not None and not isinstance(expected_status, IncidentStatus):
        raise IncidentStatusUpdateError(
            f"invalid expected_status: {expected_status!r}"
        )
    if not incident_id or not str(incident_id).strip():
        raise IncidentStatusUpdateError("incident_id must be non-empty")

    ensure_constraints(session)
    ensure_provenance_constraints(session)
    return session.execute_write(
        _update_incident_status_tx,
        incident_id=incident_id,
        expected_status=expected_status,
        new_status=new_status,
        evidence=evidence,
        authorization=authorization,
    )


def get_update_decision(session: Session, decision_uid: str) -> dict[str, Any] | None:
    """Retrieve an authorized update decision by identity."""
    row = session.run(
        """
        MATCH (d:ProvDecision {decision_uid: $decision_uid})
        RETURN d.decision_uid AS decision_uid,
               d.disposition AS disposition,
               d.subject_canonical_id AS incident_id,
               d.update_attribute AS update_attribute,
               d.previous_value AS previous_value,
               d.new_value AS new_value,
               d.authorization_json AS authorization_json,
               d.assertion_uid AS assertion_uid,
               d.reason_codes_json AS reason_codes_json
        """,
        decision_uid=decision_uid,
    ).single()
    return None if row is None else dict(row)
