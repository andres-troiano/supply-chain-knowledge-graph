"""Provenance retrieval helpers for future GraphRAG (Cypher + Python)."""

from __future__ import annotations

from typing import Any

from neo4j import Session

from supply_chain_kg.provenance.identity import relational_fact_id


def _records(result) -> list[dict[str, Any]]:
    return [dict(r) for r in result]


def resolve_fact_id(
    *,
    fact_id: str | None = None,
    predicate: str | None = None,
    subject_id: str | None = None,
    object_id: str | None = None,
) -> str:
    if fact_id:
        return fact_id
    if not (predicate and subject_id and object_id):
        raise ValueError("provide fact_id or (predicate, subject_id, object_id)")
    return relational_fact_id(predicate, subject_id, object_id)


def get_relationship_provenance(
    session: Session,
    *,
    fact_id: str | None = None,
    predicate: str | None = None,
    subject_id: str | None = None,
    object_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve supporting documentary and structured evidence for a canonical fact."""
    fid = resolve_fact_id(
        fact_id=fact_id, predicate=predicate, subject_id=subject_id, object_id=object_id
    )
    fact = session.run(
        """
        MATCH (f:CanonicalFact {fact_id: $fact_id})
        RETURN f.fact_id AS fact_id, f.predicate AS predicate,
               f.subject_id AS subject_id, f.object_id AS object_id
        """,
        fact_id=fid,
    ).single()
    if fact is None:
        return {"found": False, "fact_id": fid, "supporting_assertions": [], "structured_records": []}

    docs = _records(
        session.run(
            """
            MATCH (dec:ProvDecision)-[:PROV_SUPPORTS_FACT]->(f:CanonicalFact {fact_id: $fact_id})
            MATCH (a:ProvAssertion {assertion_uid: dec.assertion_uid})
            OPTIONAL MATCH (d:ProvDocument)-[:PROV_HAS_ASSERTION]->(a)
            RETURN dec.decision_uid AS decision_uid,
                   dec.disposition AS disposition,
                   dec.reason_codes_json AS reason_codes_json,
                   dec.policy_version AS policy_version,
                   a.assertion_uid AS assertion_uid,
                   a.predicate AS predicate,
                   a.polarity AS polarity,
                   a.modality AS modality,
                   a.temporal_scope AS temporal_scope,
                   a.source_stance AS source_stance,
                   a.evidence_spans_json AS evidence_spans_json,
                   d.document_id AS document_id,
                   d.content_hash AS content_hash,
                   d.title AS title
            ORDER BY assertion_uid
            """,
            fact_id=fid,
        )
    )
    structured = _records(
        session.run(
            """
            MATCH (s:ProvSourceRecord)-[:PROV_SUPPORTS_FACT]->(f:CanonicalFact {fact_id: $fact_id})
            RETURN s.record_uid AS record_uid,
                   s.source_system AS source_system,
                   s.record_type AS record_type,
                   s.record_key AS record_key,
                   s.content_json AS content_json,
                   s.mapping_canonical_id AS mapping_canonical_id,
                   s.mapping_method AS mapping_method,
                   s.mapping_reason AS mapping_reason
            ORDER BY record_uid
            """,
            fact_id=fid,
        )
    )
    return {
        "found": True,
        "fact": dict(fact),
        "supporting_assertions": docs,
        "structured_records": structured,
    }


_CANONICAL_ATTR_PROPS = frozenset(
    {"type", "start_date", "status", "description", "lead_time_days", "quantity"}
)


def _canonical_attribute_value(
    session: Session,
    *,
    owner_kind: str,
    owner_id: str,
    attribute_name: str,
) -> Any:
    """Read the live canonical attribute value (entity property or relationship property).

    ``AttributeFact`` nodes are evidence targets; they do not by themselves mark
    a value as accepted. Acceptance is the canonical graph property.
    """
    if attribute_name not in _CANONICAL_ATTR_PROPS:
        return None

    if owner_kind == "entity":
        # Property key is whitelisted above; still read via map access for safety.
        row = session.run(
            """
            MATCH (n {id: $owner_id})
            RETURN n[$attribute_name] AS value
            LIMIT 1
            """,
            owner_id=owner_id,
            attribute_name=attribute_name,
        ).single()
        return None if row is None else row["value"]

    if owner_kind == "fact":
        fact = session.run(
            """
            MATCH (f:CanonicalFact {fact_id: $fact_id})
            RETURN f.predicate AS predicate, f.subject_id AS subject_id, f.object_id AS object_id
            """,
            fact_id=owner_id,
        ).single()
        if fact is None:
            return None
        label_map = {
            "OPERATES": ("Supplier", "Facility", "OPERATES"),
            "PRODUCES": ("Facility", "Item", "PRODUCES"),
            "USED_IN": ("Item", "Item", "USED_IN"),
            "REQUIRED_BY": ("Item", "Order", "REQUIRED_BY"),
            "PLACES": ("Customer", "Order", "PLACES"),
            "AFFECTS": ("Incident", "Facility", "AFFECTS"),
        }
        pred = fact["predicate"]
        if pred not in label_map:
            return None
        start_label, end_label, rel_type = label_map[pred]
        row = session.run(
            f"""
            MATCH (a:{start_label} {{id: $sid}})-[r:{rel_type}]->(b:{end_label} {{id: $oid}})
            RETURN r[$attribute_name] AS value
            """,
            sid=fact["subject_id"],
            oid=fact["object_id"],
            attribute_name=attribute_name,
        ).single()
        return None if row is None else row["value"]

    raise ValueError(f"unsupported owner_kind: {owner_kind}")


def get_attribute_provenance(
    session: Session,
    *,
    owner_kind: str,
    owner_id: str,
    attribute_name: str,
) -> dict[str, Any]:
    """Retrieve evidence for attribute values on an entity or relational fact.

    Returns every ``AttributeFact`` for the slot, but separates evidence for the
    **current canonical value** from alternate claimed values. Evidence linked to
    an alternate ``AttributeFact`` is never folded into canonical support.

    An ``AttributeFact`` records a typed claimed/contributed value with evidence
    links; it does **not** imply acceptance. Acceptance is the canonical property
    on the entity or relationship.
    """
    canonical_raw = _canonical_attribute_value(
        session,
        owner_kind=owner_kind,
        owner_id=owner_id,
        attribute_name=attribute_name,
    )
    canonical_str = None if canonical_raw is None else str(canonical_raw)

    attrs = _records(
        session.run(
            """
            MATCH (af:AttributeFact {owner_kind: $owner_kind, owner_id: $owner_id, attribute_name: $attribute_name})
            OPTIONAL MATCH (dec:ProvDecision)-[:PROV_SUPPORTS_ATTRIBUTE]->(af)
            OPTIONAL MATCH (a:ProvAssertion {assertion_uid: dec.assertion_uid})
            OPTIONAL MATCH (d:ProvDocument)-[:PROV_HAS_ASSERTION]->(a)
            OPTIONAL MATCH (s:ProvSourceRecord)-[:PROV_SUPPORTS_ATTRIBUTE]->(af)
            RETURN af.attr_fact_id AS attr_fact_id,
                   af.value AS value,
                   af.value_type AS value_type,
                   collect(DISTINCT {
                     kind: 'decision',
                     decision_uid: dec.decision_uid,
                     assertion_uid: a.assertion_uid,
                     document_id: d.document_id,
                     evidence_spans_json: a.evidence_spans_json
                   }) AS decision_evidence,
                   collect(DISTINCT {
                     kind: 'source_record',
                     record_uid: s.record_uid,
                     source_system: s.source_system,
                     record_key: s.record_key,
                     content_json: s.content_json
                   }) AS structured_evidence
            """,
            owner_kind=owner_kind,
            owner_id=owner_id,
            attribute_name=attribute_name,
        )
    )

    cleaned = []
    for row in attrs:
        decisions = [e for e in row["decision_evidence"] if e.get("decision_uid")]
        structured = [e for e in row["structured_evidence"] if e.get("record_uid")]
        matches_canonical = canonical_str is not None and str(row["value"]) == canonical_str
        cleaned.append(
            {
                "attr_fact_id": row["attr_fact_id"],
                "value": row["value"],
                "value_type": row["value_type"],
                "matches_canonical": matches_canonical,
                "decision_evidence": decisions,
                "structured_evidence": structured,
            }
        )

    canonical_support = [v for v in cleaned if v["matches_canonical"]]
    alternate_claims = [v for v in cleaned if not v["matches_canonical"]]

    if not cleaned:
        if canonical_raw is None:
            status = "unknown"
        else:
            status = "known_unprovenanced"
        return {
            "found": False,
            "owner_kind": owner_kind,
            "owner_id": owner_id,
            "attribute_name": attribute_name,
            "canonical_value": canonical_raw,
            "status": status,
            "values": [],
            "canonical_support": [],
            "alternate_claims": [],
        }

    return {
        "found": True,
        "owner_kind": owner_kind,
        "owner_id": owner_id,
        "attribute_name": attribute_name,
        "canonical_value": canonical_raw,
        "status": "known" if canonical_raw is not None else "canonical_absent_with_claims",
        "values": cleaned,
        "canonical_support": canonical_support,
        "alternate_claims": alternate_claims,
    }


def get_non_accepted_assertions(
    session: Session,
    *,
    fact_id: str | None = None,
    document_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve non-supporting / negative / withheld decisions related to a fact or document."""
    if fact_id:
        rows = _records(
            session.run(
                """
                MATCH (dec:ProvDecision)-[r:PROV_RELATES_TO_FACT|PROV_NEGATES_FACT]->(f:CanonicalFact {fact_id: $fact_id})
                MATCH (a:ProvAssertion {assertion_uid: dec.assertion_uid})
                OPTIONAL MATCH (d:ProvDocument)-[:PROV_HAS_ASSERTION]->(a)
                RETURN type(r) AS link_type,
                       dec.decision_uid AS decision_uid,
                       dec.disposition AS disposition,
                       dec.reason_codes_json AS reason_codes_json,
                       dec.support_role AS support_role,
                       dec.materialization_status AS materialization_status,
                       a.assertion_uid AS assertion_uid,
                       a.polarity AS polarity,
                       a.modality AS modality,
                       a.source_stance AS source_stance,
                       a.evidence_spans_json AS evidence_spans_json,
                       d.document_id AS document_id
                ORDER BY decision_uid
                """,
                fact_id=fact_id,
            )
        )
        return {"scope": "fact", "fact_id": fact_id, "assertions": rows}

    if document_id:
        rows = _records(
            session.run(
                """
                MATCH (d:ProvDocument {document_id: $document_id})-[:PROV_HAS_ASSERTION]->(a:ProvAssertion)
                MATCH (a)-[:PROV_HAS_DECISION]->(dec:ProvDecision)
                WHERE dec.support_role <> 'supports'
                   OR dec.materialization_status IN ['withheld', 'corroboration_only']
                RETURN dec.decision_uid AS decision_uid,
                       dec.disposition AS disposition,
                       dec.reason_codes_json AS reason_codes_json,
                       dec.support_role AS support_role,
                       dec.materialization_status AS materialization_status,
                       dec.fact_id AS fact_id,
                       a.assertion_uid AS assertion_uid,
                       a.polarity AS polarity,
                       a.evidence_spans_json AS evidence_spans_json,
                       d.document_id AS document_id
                ORDER BY decision_uid
                """,
                document_id=document_id,
            )
        )
        return {"scope": "document", "document_id": document_id, "assertions": rows}

    raise ValueError("provide fact_id or document_id")


def get_path_provenance(
    session: Session,
    *,
    incident_id: str,
    max_depth: int = 3,
) -> dict[str, Any]:
    """Combine a structural exposure path with fact-level provenance (demo helper).

    Path shape: Incident -AFFECTS-> Facility -PRODUCES-> Item (-USED_IN*-> Item)?
    """
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be an integer >= 0")
    paths = _records(
        session.run(
            f"""
            MATCH (inc:Incident {{id: $incident_id}})-[ra:AFFECTS]->(f:Facility)
                  -[rp:PRODUCES]->(item:Item)
            OPTIONAL MATCH bom = (item)-[:USED_IN*0..{max_depth}]->(downstream:Item)
            WITH inc, f, item, ra, rp, downstream,
                 CASE WHEN bom IS NULL THEN [item.id] ELSE [n IN nodes(bom) | n.id] END AS item_path
            RETURN inc.id AS incident_id,
                   f.id AS facility_id,
                   item.id AS produced_item_id,
                   item_path,
                   ra.fact_id AS affects_fact_id,
                   rp.fact_id AS produces_fact_id
            ORDER BY facility_id, produced_item_id, item_path
            LIMIT 50
            """,
            incident_id=incident_id,
        )
    )
    enriched = []
    for p in paths:
        entry = dict(p)
        entry["affects_provenance"] = (
            get_relationship_provenance(session, fact_id=p["affects_fact_id"])
            if p.get("affects_fact_id")
            else {"found": False, "reason": "unprovenanced_or_m1_synthetic"}
        )
        entry["produces_provenance"] = (
            get_relationship_provenance(session, fact_id=p["produces_fact_id"])
            if p.get("produces_fact_id")
            else {"found": False, "reason": "unprovenanced_or_m1_synthetic"}
        )
        enriched.append(entry)
    return {"incident_id": incident_id, "paths": enriched, "path_count": len(enriched)}
