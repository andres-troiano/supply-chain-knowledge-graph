"""Persistent assertions, provenance, and authorized attribute updates (M4.2 / M4.3)."""

from supply_chain_kg.provenance.documentary import (
    build_documentary_provenance,
    merge_provenance_bundles,
)
from supply_chain_kg.provenance.identity import (
    assertion_uid,
    attribute_fact_id,
    decision_uid,
    relational_fact_id,
    source_record_uid,
)
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_non_accepted_assertions,
    get_path_provenance,
    get_relationship_provenance,
)
from supply_chain_kg.provenance.structured import build_structured_provenance
from supply_chain_kg.provenance.update import (
    IncidentStatusUpdateError,
    StatusUpdateEvidence,
    UpdateAuthorization,
    get_update_decision,
    update_incident_status,
)
from supply_chain_kg.provenance.write import (
    ProvenanceIngestionStats,
    ingest_dataset_with_provenance,
)

__all__ = [
    "assertion_uid",
    "attribute_fact_id",
    "build_documentary_provenance",
    "build_structured_provenance",
    "decision_uid",
    "get_attribute_provenance",
    "get_non_accepted_assertions",
    "get_path_provenance",
    "get_relationship_provenance",
    "get_update_decision",
    "IncidentStatusUpdateError",
    "ingest_dataset_with_provenance",
    "merge_provenance_bundles",
    "ProvenanceIngestionStats",
    "relational_fact_id",
    "source_record_uid",
    "StatusUpdateEvidence",
    "UpdateAuthorization",
    "update_incident_status",
]
