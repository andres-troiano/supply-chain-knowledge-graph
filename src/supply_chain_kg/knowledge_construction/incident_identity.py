"""Deterministic canonical incident identity assignment."""

from __future__ import annotations

import re

from supply_chain_kg.knowledge_construction.models import INCIDENT_IDENTITY_VERSION

_SAFE = re.compile(r"[^A-Za-z0-9_.\-]+")


def encode_incident_id_component(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("incident id component must be non-empty")
    return _SAFE.sub("_", text)


def assign_canonical_incident_id(document_id: str, local_event_id: str) -> str:
    """Return DOCINC-{document_id}-{local_event_id} with deterministic escaping."""
    doc = encode_incident_id_component(document_id)
    ev = encode_incident_id_component(local_event_id)
    return f"DOCINC-{doc}-{ev}"


def check_incident_id_collision(
    proposed_id: str,
    existing_incident_ids: set[str],
) -> str | None:
    """Return a conflict message if proposed_id collides with base knowledge."""
    if proposed_id in existing_incident_ids:
        return (
            f"proposed incident id {proposed_id} collides with existing base incident; "
            f"identity_version={INCIDENT_IDENTITY_VERSION}"
        )
    return None
