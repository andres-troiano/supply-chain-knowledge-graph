"""Atomic Neo4j persistence for provenance alongside canonical knowledge."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from neo4j import Session

from supply_chain_kg.database import ensure_constraints
from supply_chain_kg.ingestion import IngestionStats, _ingest_tx
from supply_chain_kg.models import Dataset
from supply_chain_kg.provenance.models import ProvenanceBundle

PROVENANCE_CONSTRAINT_STATEMENTS = [
    "CREATE CONSTRAINT prov_document_id IF NOT EXISTS FOR (n:ProvDocument) REQUIRE n.document_id IS UNIQUE",
    "CREATE CONSTRAINT prov_assertion_uid IF NOT EXISTS FOR (n:ProvAssertion) REQUIRE n.assertion_uid IS UNIQUE",
    "CREATE CONSTRAINT prov_decision_uid IF NOT EXISTS FOR (n:ProvDecision) REQUIRE n.decision_uid IS UNIQUE",
    "CREATE CONSTRAINT canonical_fact_id IF NOT EXISTS FOR (n:CanonicalFact) REQUIRE n.fact_id IS UNIQUE",
    "CREATE CONSTRAINT attribute_fact_id IF NOT EXISTS FOR (n:AttributeFact) REQUIRE n.attr_fact_id IS UNIQUE",
    "CREATE CONSTRAINT prov_source_record_uid IF NOT EXISTS FOR (n:ProvSourceRecord) REQUIRE n.record_uid IS UNIQUE",
]


def ensure_provenance_constraints(session: Session) -> None:
    for statement in PROVENANCE_CONSTRAINT_STATEMENTS:
        session.run(statement).consume()


@dataclass(frozen=True)
class ProvenanceIngestionStats:
    canonical: IngestionStats
    documents: int
    assertions: int
    decisions: int
    facts: int
    attribute_facts: int
    source_records: int
    support_links: int


class ProvenanceIntegrityError(ValueError):
    """Raised when provenance content conflicts with an existing identity."""


def _assert_compatible_document(tx, doc) -> None:
    row = tx.run(
        """
        MATCH (d:ProvDocument {document_id: $document_id})
        RETURN d.content_hash AS content_hash
        """,
        document_id=doc.document_id,
    ).single()
    if row and row["content_hash"] and doc.content_hash and row["content_hash"] != doc.content_hash:
        raise ProvenanceIntegrityError(
            f"document {doc.document_id} content_hash mismatch with existing ProvDocument"
        )


def _write_provenance_tx(tx, bundle: ProvenanceBundle) -> dict[str, int]:
    counts = {
        "documents": 0,
        "assertions": 0,
        "decisions": 0,
        "facts": 0,
        "attribute_facts": 0,
        "source_records": 0,
        "support_links": 0,
    }

    for doc in bundle.documents:
        _assert_compatible_document(tx, doc)
        tx.run(
            """
            MERGE (d:ProvDocument {document_id: $document_id})
            ON CREATE SET
              d.content_hash = $content_hash,
              d.title = $title,
              d.publication_date = $publication_date,
              d.text = $text,
              d.source_type = $source_type
            ON MATCH SET
              d.title = COALESCE($title, d.title),
              d.publication_date = COALESCE($publication_date, d.publication_date),
              d.text = COALESCE($text, d.text),
              d.source_type = COALESCE($source_type, d.source_type),
              d.content_hash = COALESCE(d.content_hash, $content_hash)
            """,
            document_id=doc.document_id,
            content_hash=doc.content_hash,
            title=doc.title,
            publication_date=doc.publication_date,
            text=doc.text,
            source_type=doc.source_type,
        )
        counts["documents"] += 1

    for a in bundle.assertions:
        tx.run(
            """
            MERGE (a:ProvAssertion {assertion_uid: $assertion_uid})
            ON CREATE SET
              a.document_id = $document_id,
              a.local_assertion_id = $local_assertion_id,
              a.predicate = $predicate,
              a.polarity = $polarity,
              a.modality = $modality,
              a.temporal_scope = $temporal_scope,
              a.source_stance = $source_stance,
              a.attributed_to = $attributed_to,
              a.subject_ref_json = $subject_ref_json,
              a.object_ref_json = $object_ref_json,
              a.relationship_attributes_json = $relationship_attributes_json,
              a.evidence_spans_json = $evidence_spans_json,
              a.stance_evidence_json = $stance_evidence_json,
              a.notes = $notes
            WITH a
            MATCH (d:ProvDocument {document_id: $document_id})
            MERGE (d)-[:PROV_HAS_ASSERTION]->(a)
            """,
            **a.__dict__,
        )
        counts["assertions"] += 1

    for d in bundle.decisions:
        tx.run(
            """
            MERGE (dec:ProvDecision {decision_uid: $decision_uid})
            SET
              dec.candidate_id = $candidate_id,
              dec.assertion_uid = $assertion_uid,
              dec.document_id = $document_id,
              dec.predicate = $predicate,
              dec.disposition = $disposition,
              dec.reason_codes_json = $reason_codes_json,
              dec.eligible_for_materialization = $eligible_for_materialization,
              dec.materialization_status = $materialization_status,
              dec.policy_version = $policy_version,
              dec.subject_canonical_id = $subject_canonical_id,
              dec.object_canonical_id = $object_canonical_id,
              dec.subject_resolution_status = $subject_resolution_status,
              dec.object_resolution_status = $object_resolution_status,
              dec.incident_attributes_json = $incident_attributes_json,
              dec.relationship_attributes_json = $relationship_attributes_json,
              dec.evidence_refs_json = $evidence_refs_json,
              dec.support_role = $support_role,
              dec.fact_id = $fact_id,
              dec.extraction_configuration_id = $extraction_configuration_id,
              dec.update_attribute = $update_attribute,
              dec.previous_value = $previous_value,
              dec.new_value = $new_value,
              dec.authorization_json = $authorization_json
            WITH dec
            MATCH (a:ProvAssertion {assertion_uid: $assertion_uid})
            MERGE (a)-[:PROV_HAS_DECISION]->(dec)
            """,
            **d.__dict__,
        )
        counts["decisions"] += 1

    for f in bundle.facts:
        tx.run(
            """
            MERGE (fact:CanonicalFact {fact_id: $fact_id})
            SET
              fact.predicate = $predicate,
              fact.subject_id = $subject_id,
              fact.object_id = $object_id,
              fact.subject_label = $subject_label,
              fact.object_label = $object_label
            """,
            **f.__dict__,
        )
        counts["facts"] += 1

    for af in bundle.attribute_facts:
        tx.run(
            """
            MERGE (af:AttributeFact {attr_fact_id: $attr_fact_id})
            SET
              af.owner_kind = $owner_kind,
              af.owner_id = $owner_id,
              af.attribute_name = $attribute_name,
              af.value = $value,
              af.value_type = $value_type
            """,
            **af.__dict__,
        )
        if af.owner_kind == "fact":
            tx.run(
                """
                MATCH (af:AttributeFact {attr_fact_id: $attr_fact_id})
                MATCH (fact:CanonicalFact {fact_id: $owner_id})
                MERGE (fact)-[:PROV_HAS_ATTRIBUTE]->(af)
                """,
                attr_fact_id=af.attr_fact_id,
                owner_id=af.owner_id,
            )
        counts["attribute_facts"] += 1

    for s in bundle.source_records:
        tx.run(
            """
            MERGE (s:ProvSourceRecord {record_uid: $record_uid})
            SET
              s.source_system = $source_system,
              s.record_type = $record_type,
              s.record_key = $record_key,
              s.dataset_id = $dataset_id,
              s.content_json = $content_json,
              s.mapping_canonical_id = $mapping_canonical_id,
              s.mapping_entity_type = $mapping_entity_type,
              s.mapping_method = $mapping_method,
              s.mapping_reason = $mapping_reason
            """,
            **s.__dict__,
        )
        counts["source_records"] += 1

    for link in bundle.support_links:
        if link.source_kind == "decision" and link.target_kind == "fact":
            rel = {
                "supports": "PROV_SUPPORTS_FACT",
                "relates_non_supporting": "PROV_RELATES_TO_FACT",
                "negative": "PROV_NEGATES_FACT",
                "unresolved": "PROV_RELATES_TO_FACT",
            }[link.role]
            tx.run(
                f"""
                MATCH (dec:ProvDecision {{decision_uid: $source_id}})
                MATCH (fact:CanonicalFact {{fact_id: $target_id}})
                MERGE (dec)-[r:{rel}]->(fact)
                SET r.contributed_attributes_json = $contributed_attributes_json
                """,
                source_id=link.source_id,
                target_id=link.target_id,
                contributed_attributes_json=link.contributed_attributes_json,
            )
        elif link.source_kind == "decision" and link.target_kind == "attribute":
            tx.run(
                """
                MATCH (dec:ProvDecision {decision_uid: $source_id})
                MATCH (af:AttributeFact {attr_fact_id: $target_id})
                MERGE (dec)-[r:PROV_SUPPORTS_ATTRIBUTE]->(af)
                SET r.contributed_attributes_json = $contributed_attributes_json
                """,
                source_id=link.source_id,
                target_id=link.target_id,
                contributed_attributes_json=link.contributed_attributes_json,
            )
        elif link.source_kind == "source_record" and link.target_kind == "fact":
            tx.run(
                """
                MATCH (s:ProvSourceRecord {record_uid: $source_id})
                MATCH (fact:CanonicalFact {fact_id: $target_id})
                MERGE (s)-[r:PROV_SUPPORTS_FACT]->(fact)
                SET r.contributed_attributes_json = $contributed_attributes_json
                """,
                source_id=link.source_id,
                target_id=link.target_id,
                contributed_attributes_json=link.contributed_attributes_json,
            )
        elif link.source_kind == "source_record" and link.target_kind == "attribute":
            tx.run(
                """
                MATCH (s:ProvSourceRecord {record_uid: $source_id})
                MATCH (af:AttributeFact {attr_fact_id: $target_id})
                MERGE (s)-[r:PROV_SUPPORTS_ATTRIBUTE]->(af)
                SET r.contributed_attributes_json = $contributed_attributes_json
                """,
                source_id=link.source_id,
                target_id=link.target_id,
                contributed_attributes_json=link.contributed_attributes_json,
            )
        counts["support_links"] += 1

    # Bind fact_id onto direct canonical relationships (does not create edges).
    for fact_id, pred, start_id, end_id in bundle.relationship_fact_bindings:
        label_map = {
            "OPERATES": ("Supplier", "Facility", "OPERATES"),
            "PRODUCES": ("Facility", "Item", "PRODUCES"),
            "USED_IN": ("Item", "Item", "USED_IN"),
            "REQUIRED_BY": ("Item", "Order", "REQUIRED_BY"),
            "PLACES": ("Customer", "Order", "PLACES"),
            "AFFECTS": ("Incident", "Facility", "AFFECTS"),
        }
        if pred not in label_map:
            continue
        start_label, end_label, rel_type = label_map[pred]
        tx.run(
            f"""
            MATCH (a:{start_label} {{id: $start_id}})-[r:{rel_type}]->(b:{end_label} {{id: $end_id}})
            SET r.fact_id = COALESCE(r.fact_id, $fact_id)
            """,
            start_id=start_id,
            end_id=end_id,
            fact_id=fact_id,
        )

    return counts


def _ingest_with_provenance_tx(
    tx, dataset: Dataset, bundle: ProvenanceBundle | None
) -> ProvenanceIngestionStats:
    canonical = _ingest_tx(tx, dataset)
    if bundle is None:
        return ProvenanceIngestionStats(
            canonical=canonical,
            documents=0,
            assertions=0,
            decisions=0,
            facts=0,
            attribute_facts=0,
            source_records=0,
            support_links=0,
        )
    counts = _write_provenance_tx(tx, bundle)
    return ProvenanceIngestionStats(
        canonical=canonical,
        documents=counts["documents"],
        assertions=counts["assertions"],
        decisions=counts["decisions"],
        facts=counts["facts"],
        attribute_facts=counts["attribute_facts"],
        source_records=counts["source_records"],
        support_links=counts["support_links"],
    )


def ingest_dataset_with_provenance(
    session: Session,
    dataset: Dataset,
    provenance: ProvenanceBundle | None = None,
) -> ProvenanceIngestionStats:
    """Upsert canonical dataset and optional provenance in one write transaction.

    When ``provenance`` is None, behavior matches canonical-only ingestion
    (M1 synthetic path remains unprovenanced).
    """
    ensure_constraints(session)
    if provenance is not None:
        ensure_provenance_constraints(session)
    return session.execute_write(_ingest_with_provenance_tx, dataset, provenance)


def provenance_bundle_to_dict(bundle: ProvenanceBundle) -> dict[str, Any]:
    """Debug helper for tests/reports."""
    return {
        "documents": len(bundle.documents),
        "assertions": len(bundle.assertions),
        "decisions": len(bundle.decisions),
        "facts": len(bundle.facts),
        "attribute_facts": len(bundle.attribute_facts),
        "source_records": len(bundle.source_records),
        "support_links": len(bundle.support_links),
        "metadata": bundle.metadata,
        "fact_ids": [f.fact_id for f in bundle.facts],
    }
