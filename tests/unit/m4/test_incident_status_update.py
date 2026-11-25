"""Unit tests for M4.3 authorized incident-status update helpers."""

from __future__ import annotations

from datetime import date

import pytest

from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    Modality,
    Polarity,
    SourceStance,
)
from supply_chain_kg.models import IncidentStatus
from supply_chain_kg.provenance.identity import assertion_uid
from supply_chain_kg.provenance.update import (
    IncidentStatusUpdateError,
    StatusUpdateEvidence,
    UpdateAuthorization,
    status_update_decision_uid,
    _validate_evidence,
)


def _doc(doc_id: str = "DOC-UPD-1") -> Document:
    return Document(
        document_id=doc_id,
        document_type=DocumentType.INCIDENT_REPORT,
        title="Status update",
        publication_date=date(2026, 6, 1),
        source_name="fixture",
        text="Incident INC-M43 is open.",
    )


def test_authorization_requires_non_empty_fields() -> None:
    with pytest.raises(IncidentStatusUpdateError):
        UpdateAuthorization(authorization_id=" ", authorized_by="owner", reason="ok")
    with pytest.raises(IncidentStatusUpdateError):
        UpdateAuthorization(authorization_id="a1", authorized_by="", reason="ok")
    with pytest.raises(IncidentStatusUpdateError):
        UpdateAuthorization(authorization_id="a1", authorized_by="owner", reason="  ")


def test_evidence_must_match_incident_and_status() -> None:
    ev = StatusUpdateEvidence(
        document=_doc(),
        local_assertion_id="A1",
        incident_id="INC-A",
        asserted_status=IncidentStatus.OPEN,
        evidence_spans=[{"quote": "open", "start": 0, "end": 4}],
    )
    with pytest.raises(IncidentStatusUpdateError, match="does not match target"):
        _validate_evidence(ev, incident_id="INC-B", new_status=IncidentStatus.OPEN)
    with pytest.raises(IncidentStatusUpdateError, match="asserted_status"):
        _validate_evidence(ev, incident_id="INC-A", new_status=IncidentStatus.RESOLVED)


def test_evidence_rejects_negative_or_unendorsed() -> None:
    base = dict(
        document=_doc(),
        local_assertion_id="A1",
        incident_id="INC-A",
        asserted_status=IncidentStatus.OPEN,
        evidence_spans=[{"quote": "open", "start": 0, "end": 4}],
    )
    with pytest.raises(IncidentStatusUpdateError, match="positive"):
        _validate_evidence(
            StatusUpdateEvidence(**base, polarity=Polarity.NEGATIVE),
            incident_id="INC-A",
            new_status=IncidentStatus.OPEN,
        )
    with pytest.raises(IncidentStatusUpdateError, match="endorsed"):
        _validate_evidence(
            StatusUpdateEvidence(**base, source_stance=SourceStance.REPORTED),
            incident_id="INC-A",
            new_status=IncidentStatus.OPEN,
        )
    with pytest.raises(IncidentStatusUpdateError, match="asserted modality"):
        _validate_evidence(
            StatusUpdateEvidence(**base, modality=Modality.POSSIBLE),
            incident_id="INC-A",
            new_status=IncidentStatus.OPEN,
        )
    with pytest.raises(IncidentStatusUpdateError, match="spans"):
        _validate_evidence(
            StatusUpdateEvidence(**{**base, "evidence_spans": []}),
            incident_id="INC-A",
            new_status=IncidentStatus.OPEN,
        )


def test_decision_uid_stable_and_distinct() -> None:
    auid = assertion_uid("DOC-1", "A1")
    u1 = status_update_decision_uid(
        incident_id="INC-1",
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        assertion_uid_value=auid,
        authorization_id="auth-1",
    )
    u2 = status_update_decision_uid(
        incident_id="INC-1",
        expected_status=None,
        new_status=IncidentStatus.OPEN,
        assertion_uid_value=auid,
        authorization_id="auth-1",
    )
    assert u1 == u2
    u3 = status_update_decision_uid(
        incident_id="INC-1",
        expected_status=IncidentStatus.OPEN,
        new_status=IncidentStatus.RESOLVED,
        assertion_uid_value=auid,
        authorization_id="auth-2",
    )
    assert u1 != u3
