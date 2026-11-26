"""Evidence enrichment for selected canonical facts (M5.1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from neo4j import Session

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.provenance.retrieve import (
    get_attribute_provenance,
    get_non_accepted_assertions,
    get_relationship_provenance,
)
from supply_chain_kg.retrieval.models import (
    CanonicalFactRef,
    EvidenceRecord,
    RetrievedContext,
)

_DEFAULT_DOCS = REPO_ROOT / "data" / "m5_world" / "development" / "documents"

_REL_ENDPOINT_LABELS = {
    "OPERATES": ("Supplier", "Facility"),
    "PRODUCES": ("Facility", "Item"),
    "USED_IN": ("Item", "Item"),
    "REQUIRED_BY": ("Item", "Order"),
    "PLACES": ("Customer", "Order"),
    "AFFECTS": ("Incident", "Facility"),
}


def _parse_json_field(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _resolve_quotes(
    *,
    document_id: str | None,
    evidence_spans: Any,
    documents_root: Path,
) -> list[dict[str, Any]]:
    spans = _parse_json_field(evidence_spans) or []
    if not isinstance(spans, list):
        return []
    text = None
    if document_id:
        path = documents_root / f"{document_id}.json"
        if path.exists():
            try:
                text = json.loads(path.read_text(encoding="utf-8")).get("text")
            except Exception:  # noqa: BLE001
                text = None
    out = []
    for span in spans:
        if not isinstance(span, dict):
            continue
        quote = span.get("quote")
        start = span.get("start")
        end = span.get("end")
        resolved = quote
        resolution = "quote_as_stored"
        if text is not None and isinstance(start, int) and isinstance(end, int):
            if 0 <= start <= end <= len(text):
                slice_ = text[start:end]
                if quote and slice_ != quote:
                    resolution = "span_mismatch"
                else:
                    resolved = slice_
                    resolution = "span_resolved"
            else:
                resolution = "span_out_of_range"
        elif quote is None:
            resolution = "unavailable"
        out.append(
            {
                "quote": resolved,
                "start": start,
                "end": end,
                "resolution": resolution,
            }
        )
    return out


def lookup_canonical_edge(
    session: Session,
    *,
    predicate: str,
    subject_id: str,
    object_id: str,
) -> dict[str, Any]:
    """Verify the canonical edge exists and return stored fact_id + attributes."""
    pred = predicate.upper()
    if pred not in _REL_ENDPOINT_LABELS:
        return {"exists": False, "fact_id": None, "attributes": {}}
    start_label, end_label = _REL_ENDPOINT_LABELS[pred]
    row = session.run(
        f"""
        MATCH (a:{start_label} {{id: $sid}})-[r:{pred}]->(b:{end_label} {{id: $oid}})
        RETURN r.fact_id AS fact_id, properties(r) AS props
        """,
        sid=subject_id,
        oid=object_id,
    ).single()
    if row is None:
        return {
            "exists": False,
            "fact_id": relational_fact_id(pred, subject_id, object_id),
            "attributes": {},
        }
    props = dict(row["props"] or {})
    fact_id = props.pop("fact_id", None) or row["fact_id"]
    return {"exists": True, "fact_id": fact_id, "attributes": props}


def ensure_fact_ref(
    session: Session,
    context: RetrievedContext,
    *,
    predicate: str,
    subject_id: str,
    object_id: str,
    fact_id: str | None = None,
) -> CanonicalFactRef:
    edge = lookup_canonical_edge(
        session, predicate=predicate, subject_id=subject_id, object_id=object_id
    )
    fid = fact_id or edge["fact_id"] or relational_fact_id(predicate, subject_id, object_id)
    if fid in context.facts:
        return context.facts[fid]
    node = session.run(
        "MATCH (f:CanonicalFact {fact_id: $fid}) RETURN f.fact_id AS fact_id",
        fid=fid,
    ).single()
    ref = CanonicalFactRef(
        fact_id=fid,
        predicate=predicate.upper(),
        subject_id=subject_id,
        object_id=object_id,
        relationship_exists=bool(edge["exists"]),
        canonical_fact_node_exists=node is not None,
        relationship_attributes=edge["attributes"],
    )
    context.facts[fid] = ref
    return ref


def enrich_facts(
    session: Session,
    context: RetrievedContext,
    fact_ids: list[str],
    *,
    include_non_accepted: bool = False,
    include_attribute: str | None = "lead_time_days",
    documents_root: Path | None = None,
) -> dict[str, Any]:
    """Deduped evidence enrichment for a set of fact IDs.

    Returns summary of provenance availability.
    """
    docs_root = documents_root or _DEFAULT_DOCS
    unique = sorted({fid for fid in fact_ids if fid})
    n_found = 0
    n_with_support = 0
    for fid in unique:
        prov = get_relationship_provenance(session, fact_id=fid)
        if not prov.get("found"):
            # Still record absence explicitly if fact ref exists
            if fid in context.facts:
                context.evidence[f"missing-prov:{fid}"] = EvidenceRecord(
                    evidence_id=f"missing-prov:{fid}",
                    kind="structured_source",
                    fact_id=fid,
                    payload={"status": "provenance_unavailable", "fact_id": fid},
                )
            continue
        n_found += 1
        fact = prov.get("fact") or {}
        if fid not in context.facts:
            pred = str(fact.get("predicate") or "")
            sid = str(fact.get("subject_id") or "")
            oid = str(fact.get("object_id") or "")
            edge = {"exists": False, "attributes": {}}
            if pred and sid and oid:
                edge = lookup_canonical_edge(
                    session, predicate=pred, subject_id=sid, object_id=oid
                )
            context.facts[fid] = CanonicalFactRef(
                fact_id=fid,
                predicate=pred,
                subject_id=sid,
                object_id=oid,
                # Edge lookup is authoritative; CanonicalFact alone is not.
                relationship_exists=bool(edge.get("exists")),
                canonical_fact_node_exists=True,
                relationship_attributes=dict(edge.get("attributes") or {}),
            )
        for rec in prov.get("structured_records") or []:
            eid = f"src:{rec['record_uid']}"
            if eid not in context.evidence:
                context.evidence[eid] = EvidenceRecord(
                    evidence_id=eid,
                    kind="structured_source",
                    fact_id=fid,
                    payload=dict(rec),
                )
            n_with_support += 1
        for asrt in prov.get("supporting_assertions") or []:
            eid = f"asrt:{asrt['assertion_uid']}"
            if eid not in context.evidence:
                quotes = _resolve_quotes(
                    document_id=asrt.get("document_id"),
                    evidence_spans=asrt.get("evidence_spans_json"),
                    documents_root=docs_root,
                )
                payload = dict(asrt)
                payload["resolved_evidence_spans"] = quotes
                payload["evidence_spans"] = _parse_json_field(asrt.get("evidence_spans_json"))
                context.evidence[eid] = EvidenceRecord(
                    evidence_id=eid,
                    kind="documentary_assertion",
                    fact_id=fid,
                    payload=payload,
                )
            n_with_support += 1

        attr: dict[str, Any] = {}
        if include_attribute:
            attr = get_attribute_provenance(
                session,
                owner_kind="fact",
                owner_id=fid,
                attribute_name=include_attribute,
            )
            for support in attr.get("canonical_support") or []:
                eid = f"attr-support:{fid}:{include_attribute}:{support.get('decision_uid') or support.get('record_uid')}"
                if eid not in context.evidence:
                    context.evidence[eid] = EvidenceRecord(
                        evidence_id=eid,
                        kind="attribute_support",
                        fact_id=fid,
                        attribute_name=include_attribute,
                        supports_canonical_attribute=True,
                        payload={"canonical_value": attr.get("canonical_value"), **support},
                    )
            for alt in attr.get("alternate_claims") or []:
                eid = f"attr-alt:{fid}:{include_attribute}:{alt.get('attr_fact_id') or alt.get('value')}"
                record = EvidenceRecord(
                    evidence_id=eid,
                    kind="non_accepted_claim",
                    fact_id=fid,
                    attribute_name=include_attribute,
                    supports_canonical_attribute=False,
                    payload={
                        "note": "Alternate attribute claim; not canonical support.",
                        "canonical_value": attr.get("canonical_value"),
                        **alt,
                    },
                )
                if eid not in {c.evidence_id for c in context.alternate_claims}:
                    context.alternate_claims.append(record)

        if include_non_accepted:
            non = get_non_accepted_assertions(session, fact_id=fid)
            for row in non.get("assertions") or []:
                eid = f"nonacc:{row['decision_uid']}"
                if eid not in {c.evidence_id for c in context.non_accepted_claims}:
                    quotes = _resolve_quotes(
                        document_id=row.get("document_id"),
                        evidence_spans=row.get("evidence_spans_json"),
                        documents_root=docs_root,
                    )
                    payload = dict(row)
                    payload["resolved_evidence_spans"] = quotes
                    # Surface attribute conflicts as alternate claims when the
                    # assertion carries a typed relationship attribute that was
                    # not accepted onto the canonical edge (no AttributeFact).
                    claimed_attrs = None
                    asrt_row = session.run(
                        """
                        MATCH (a:ProvAssertion {assertion_uid: $uid})
                        RETURN a.relationship_attributes_json AS attrs_json
                        """,
                        uid=row.get("assertion_uid"),
                    ).single()
                    if asrt_row and asrt_row.get("attrs_json"):
                        claimed_attrs = _parse_json_field(asrt_row["attrs_json"])
                        payload["claimed_relationship_attributes"] = claimed_attrs
                    context.non_accepted_claims.append(
                        EvidenceRecord(
                            evidence_id=eid,
                            kind="non_accepted_claim",
                            fact_id=fid,
                            payload=payload,
                        )
                    )
                    if (
                        row.get("disposition") == "attribute_conflict"
                        and isinstance(claimed_attrs, dict)
                        and include_attribute
                        and include_attribute in claimed_attrs
                        and claimed_attrs.get(include_attribute) is not None
                    ):
                        alt_eid = f"attr-alt-claim:{fid}:{include_attribute}:{row['decision_uid']}"
                        if alt_eid not in {c.evidence_id for c in context.alternate_claims}:
                            context.alternate_claims.append(
                                EvidenceRecord(
                                    evidence_id=alt_eid,
                                    kind="non_accepted_claim",
                                    fact_id=fid,
                                    attribute_name=include_attribute,
                                    supports_canonical_attribute=False,
                                    payload={
                                        "note": (
                                            "Alternate attribute claim from non-accepted "
                                            "assertion; not canonical support."
                                        ),
                                        "disposition": row.get("disposition"),
                                        "claimed_value": claimed_attrs.get(include_attribute),
                                        "canonical_value": attr.get("canonical_value"),
                                        "assertion_uid": row.get("assertion_uid"),
                                        "decision_uid": row.get("decision_uid"),
                                        "document_id": row.get("document_id"),
                                        "resolved_evidence_spans": quotes,
                                    },
                                )
                            )

    if not unique:
        availability = "not_applicable"
    elif n_found == 0:
        availability = "none"
    elif n_with_support == 0:
        availability = "none"
    elif n_found < len(unique):
        availability = "partial"
    else:
        availability = "partial" if any(
            e.payload.get("status") == "provenance_unavailable" for e in context.evidence.values()
        ) else "full"
    return {
        "n_facts_requested": len(unique),
        "n_canonical_fact_nodes_found": n_found,
        "provenance_availability": availability,
        "provenance_calls": len(unique),
    }


def retrieve_fact_evidence(
    session: Session,
    *,
    fact_id: str | None = None,
    predicate: str | None = None,
    subject_id: str | None = None,
    object_id: str | None = None,
    include_non_accepted: bool = True,
    attribute_name: str | None = "lead_time_days",
) -> dict[str, Any]:
    """Small explicit evidence retrieval operation."""
    from supply_chain_kg.retrieval.models import (
        ContextLimits,
        OperationAnswer,
        RetrievalCoverage,
        RetrievalOperation,
        RetrievalRequest,
        RetrievalResult,
    )

    context = RetrievedContext()
    if fact_id:
        fid = fact_id
        # Resolve endpoints from CanonicalFact when present, then look up the
        # live edge. A CanonicalFact node alone must not imply relationship_exists.
        node = session.run(
            """
            MATCH (f:CanonicalFact {fact_id: $fid})
            RETURN f.predicate AS predicate,
                   f.subject_id AS subject_id,
                   f.object_id AS object_id
            """,
            fid=fid,
        ).single()
        if node is None:
            edge_meta = {"exists": False, "canonical_fact_node": False}
        else:
            pred = str(node["predicate"] or predicate or "")
            sid = str(node["subject_id"] or subject_id or "")
            oid = str(node["object_id"] or object_id or "")
            if not (pred and sid and oid):
                edge_meta = {"exists": False, "canonical_fact_node": True}
                context.facts[fid] = CanonicalFactRef(
                    fact_id=fid,
                    predicate=pred,
                    subject_id=sid,
                    object_id=oid,
                    relationship_exists=False,
                    canonical_fact_node_exists=True,
                    relationship_attributes={},
                )
            else:
                ref = ensure_fact_ref(
                    session,
                    context,
                    predicate=pred,
                    subject_id=sid,
                    object_id=oid,
                    fact_id=fid,
                )
                edge_meta = {
                    "exists": ref.relationship_exists,
                    "canonical_fact_node": ref.canonical_fact_node_exists,
                }
                predicate = predicate or pred
                subject_id = subject_id or sid
                object_id = object_id or oid
    else:
        if not (predicate and subject_id and object_id):
            raise ValueError("provide fact_id or (predicate, subject_id, object_id)")
        ref = ensure_fact_ref(
            session, context, predicate=predicate, subject_id=subject_id, object_id=object_id
        )
        fid = ref.fact_id
        edge_meta = {
            "exists": ref.relationship_exists,
            "canonical_fact_node": ref.canonical_fact_node_exists,
        }
    summary = enrich_facts(
        session,
        context,
        [fid],
        include_non_accepted=include_non_accepted,
        include_attribute=attribute_name,
    )
    # If enrich_facts created a fact stub without edge attrs (should not happen when
    # ensure_fact_ref ran first), leave the ensure_fact_ref representation intact.
    request = RetrievalRequest(
        operation=RetrievalOperation.FACT_EVIDENCE,
        fact_id=fid,
        predicate=predicate,
        subject_id=subject_id,
        object_id=object_id,
        context=ContextLimits(include_provenance=True, include_non_accepted=include_non_accepted),
    )
    answer = OperationAnswer(
        operation=RetrievalOperation.FACT_EVIDENCE,
        found=bool(context.facts.get(fid) and context.facts[fid].canonical_fact_node_exists)
        or bool(edge_meta.get("exists")),
        payload={
            "fact_id": fid,
            "edge": edge_meta,
            "fact": context.facts.get(fid).__dict__ if fid in context.facts else None,
            "n_evidence": len(context.evidence),
            "n_alternate_claims": len(context.alternate_claims),
            "n_non_accepted": len(context.non_accepted_claims),
        },
        qualifications=[
            "Relationship evidence does not imply attribute support.",
            "Alternate attribute claims are not canonical support.",
            "Missing provenance is not missing canonical knowledge.",
        ],
    )
    return RetrievalResult(
        query=request,
        answer=answer,
        context=context,
        coverage=RetrievalCoverage(
            answer_complete_within_scope=True,
            provenance_requested=True,
            provenance_availability=summary["provenance_availability"],
            notes=[f"provenance_calls={summary['provenance_calls']}"],
        ),
    ).to_dict()
