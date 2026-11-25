"""Build documentary provenance bundles from M3 construction outputs."""

from __future__ import annotations

import json
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.models import (
    ConstructionRunResult,
)
from supply_chain_kg.knowledge_extraction.models import Document, Polarity, Predicate
from supply_chain_kg.provenance.identity import (
    assertion_uid,
    attribute_fact_id,
    decision_uid,
    relational_fact_id,
)
from supply_chain_kg.provenance.models import (
    ProvAssertionRecord,
    ProvAttributeFactRecord,
    ProvDecisionRecord,
    ProvDocumentRecord,
    ProvFactRecord,
    ProvenanceBundle,
    ProvSupportLink,
    SupportRole,
)

_SUPPORTING_DISPOSITIONS = {
    IntegrationDisposition.ELIGIBLE_NOVEL_FACT,
    IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
    IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
    IntegrationDisposition.ELIGIBLE_CORROBORATION,
}


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, default=str, sort_keys=True)


def _endpoint_ref(ep) -> dict[str, Any]:
    return {
        "role": ep.role,
        "entity_type": ep.entity_type,
        "local_ref_kind": ep.local_ref_kind,
        "local_ref_id": ep.local_ref_id,
        "resolution_status": ep.resolution_status.value,
        "canonical_id": ep.canonical_id,
        "reason": ep.reason,
    }


def _contributed_incident_attrs(attrs: dict[str, Any] | None) -> dict[str, str]:
    if not attrs:
        return {}
    out: dict[str, str] = {}
    for key in ("type", "start_date", "status", "description"):
        val = attrs.get(key)
        if val is not None and val != "":
            out[key] = str(val)
    return out


def _contributed_rel_attrs(attrs: dict[str, Any] | None) -> dict[str, str]:
    if not attrs:
        return {}
    out: dict[str, str] = {}
    lt = attrs.get("lead_time_days")
    lt_status = attrs.get("lead_time_status")
    if isinstance(lt, int) and lt_status != "ambiguous":
        out["lead_time_days"] = str(lt)
    return out


def _support_role(c) -> SupportRole:
    if c.polarity == Polarity.NEGATIVE:
        return "negative"
    if c.promotion is None:
        return "unresolved"
    disp = c.promotion.primary_disposition
    if disp in _SUPPORTING_DISPOSITIONS:
        return "supports"
    if c.subject.canonical_id and c.object.canonical_id:
        return "relates_non_supporting"
    return "unresolved"


def build_documentary_provenance(
    run: ConstructionRunResult,
    documents: list[Document],
    *,
    include_text: bool = True,
) -> ProvenanceBundle:
    """Persist documents, assertions, decisions, and fact/attribute support links."""
    docs_by_id = {d.document_id: d for d in documents}
    bundle = ProvenanceBundle(
        metadata={
            "path": "documentary_m3",
            "run_id": run.run_id,
            "configuration_id": run.configuration_id,
            "policy_version": run.policy_version,
        }
    )

    seen_docs: set[str] = set()
    facts_by_id: dict[str, ProvFactRecord] = {}
    attrs_by_id: dict[str, ProvAttributeFactRecord] = {}

    # Index accepted novel facts from the run for attribute owners.
    for fact in run.accepted_facts:
        facts_by_id[fact.fact_id] = ProvFactRecord(
            fact_id=fact.fact_id,
            predicate=fact.predicate.value,
            subject_id=fact.subject_canonical_id,
            object_id=fact.object_canonical_id,
            subject_label="Incident" if fact.predicate == Predicate.AFFECTS else "Facility",
            object_label="Facility" if fact.predicate == Predicate.AFFECTS else "Item",
        )
        bundle.relationship_fact_bindings.append(
            (
                fact.fact_id,
                fact.predicate.value,
                fact.subject_canonical_id,
                fact.object_canonical_id,
            )
        )

    for c in run.candidates:
        doc = docs_by_id.get(c.document_id)
        if doc is not None and c.document_id not in seen_docs:
            seen_docs.add(c.document_id)
            bundle.documents.append(
                ProvDocumentRecord(
                    document_id=doc.document_id,
                    content_hash=doc.content_hash,
                    title=doc.title,
                    publication_date=(
                        doc.publication_date.isoformat() if doc.publication_date else None
                    ),
                    text=doc.text if include_text else None,
                    source_type=doc.document_type.value,
                )
            )
        elif c.document_id not in seen_docs:
            seen_docs.add(c.document_id)
            bundle.documents.append(
                ProvDocumentRecord(
                    document_id=c.document_id,
                    content_hash=c.document_content_hash,
                    publication_date=(
                        c.publication_date.isoformat() if c.publication_date else None
                    ),
                )
            )

        auid = assertion_uid(c.document_id, c.assertion_id)
        bundle.assertions.append(
            ProvAssertionRecord(
                assertion_uid=auid,
                document_id=c.document_id,
                local_assertion_id=c.assertion_id,
                predicate=c.predicate.value,
                polarity=c.polarity.value,
                modality=c.modality.value,
                temporal_scope=c.temporal_scope.value,
                source_stance=c.source_stance.value,
                attributed_to=c.attributed_to,
                subject_ref_json=_json_dumps(_endpoint_ref(c.subject)),
                object_ref_json=_json_dumps(_endpoint_ref(c.object)),
                relationship_attributes_json=_json_dumps(c.relationship_attributes or {}),
                evidence_spans_json=_json_dumps(c.evidence_refs or []),
            )
        )

        role = _support_role(c)
        fact_id = None
        subj = c.subject.canonical_id
        obj = c.object.canonical_id
        if subj and obj and c.predicate in {Predicate.AFFECTS, Predicate.PRODUCES}:
            fact_id = relational_fact_id(c.predicate, subj, obj)
            if fact_id not in facts_by_id and role in {
                "supports",
                "relates_non_supporting",
                "negative",
            }:
                # Relates to proposition / existing fact without inventing novel edges here.
                labels = (
                    ("Incident", "Facility")
                    if c.predicate == Predicate.AFFECTS
                    else ("Facility", "Item")
                )
                facts_by_id[fact_id] = ProvFactRecord(
                    fact_id=fact_id,
                    predicate=c.predicate.value,
                    subject_id=subj,
                    object_id=obj,
                    subject_label=labels[0],
                    object_label=labels[1],
                )
                if role == "supports":
                    bundle.relationship_fact_bindings.append(
                        (fact_id, c.predicate.value, subj, obj)
                    )

        promo = c.promotion
        duid = decision_uid(c.candidate_id)
        bundle.decisions.append(
            ProvDecisionRecord(
                decision_uid=duid,
                candidate_id=c.candidate_id,
                assertion_uid=auid,
                document_id=c.document_id,
                predicate=c.predicate.value,
                disposition=(
                    promo.primary_disposition.value if promo else "unevaluated"
                ),
                reason_codes_json=_json_dumps(promo.reason_codes if promo else []),
                eligible_for_materialization=bool(
                    promo and promo.eligible_for_materialization
                ),
                materialization_status=c.materialization_status,
                policy_version=promo.policy_version if promo else None,
                subject_canonical_id=subj,
                object_canonical_id=obj,
                subject_resolution_status=c.subject.resolution_status.value,
                object_resolution_status=c.object.resolution_status.value,
                incident_attributes_json=_json_dumps(c.incident_attributes or {}),
                relationship_attributes_json=_json_dumps(c.relationship_attributes or {}),
                evidence_refs_json=_json_dumps(c.evidence_refs or []),
                support_role=role,
                fact_id=fact_id,
                extraction_configuration_id=c.extraction_configuration_id,
            )
        )

        if fact_id and role == "supports":
            bundle.support_links.append(
                ProvSupportLink(
                    source_kind="decision",
                    source_id=duid,
                    target_kind="fact",
                    target_id=fact_id,
                    role="supports",
                )
            )
            # Attribute-level contributions only for values this candidate actually states.
            contributed: dict[str, str] = {}
            if c.predicate == Predicate.AFFECTS:
                contributed = _contributed_incident_attrs(c.incident_attributes)
                for name, value in contributed.items():
                    # Incident entity attributes (type/status/date/description).
                    owner_kind = "entity"
                    owner_id = subj or ""
                    afid = attribute_fact_id(owner_kind, owner_id, name, value)
                    if afid not in attrs_by_id:
                        attrs_by_id[afid] = ProvAttributeFactRecord(
                            attr_fact_id=afid,
                            owner_kind="entity",
                            owner_id=owner_id,
                            attribute_name=name,
                            value=value,
                        )
                        bundle.attribute_facts.append(attrs_by_id[afid])
                    bundle.support_links.append(
                        ProvSupportLink(
                            source_kind="decision",
                            source_id=duid,
                            target_kind="attribute",
                            target_id=afid,
                            role="supports",
                            contributed_attributes_json=_json_dumps([name]),
                        )
                    )
            elif c.predicate == Predicate.PRODUCES:
                contributed = _contributed_rel_attrs(c.relationship_attributes)
                for name, value in contributed.items():
                    afid = attribute_fact_id("fact", fact_id, name, value)
                    if afid not in attrs_by_id:
                        attrs_by_id[afid] = ProvAttributeFactRecord(
                            attr_fact_id=afid,
                            owner_kind="fact",
                            owner_id=fact_id,
                            attribute_name=name,
                            value=value,
                            value_type="int",
                        )
                        bundle.attribute_facts.append(attrs_by_id[afid])
                    bundle.support_links.append(
                        ProvSupportLink(
                            source_kind="decision",
                            source_id=duid,
                            target_kind="attribute",
                            target_id=afid,
                            role="supports",
                            contributed_attributes_json=_json_dumps([name]),
                        )
                    )

        elif fact_id and role in {"relates_non_supporting", "negative"}:
            bundle.support_links.append(
                ProvSupportLink(
                    source_kind="decision",
                    source_id=duid,
                    target_kind="fact",
                    target_id=fact_id,
                    role=role,
                )
            )

    # Merge any accepted facts not already captured.
    for fid, frec in facts_by_id.items():
        if not any(f.fact_id == fid for f in bundle.facts):
            bundle.facts.append(frec)

    return bundle


def merge_provenance_bundles(*bundles: ProvenanceBundle) -> ProvenanceBundle:
    """Merge multiple provenance bundles (e.g. structured + documentary)."""
    out = ProvenanceBundle(metadata={"merged": True})
    seen_docs: set[str] = set()
    seen_assertions: set[str] = set()
    seen_decisions: set[str] = set()
    seen_facts: set[str] = set()
    seen_attrs: set[str] = set()
    seen_sources: set[str] = set()
    seen_bindings: set[tuple[str, str, str, str]] = set()

    for b in bundles:
        out.metadata.update(b.metadata)
        for d in b.documents:
            if d.document_id not in seen_docs:
                seen_docs.add(d.document_id)
                out.documents.append(d)
        for a in b.assertions:
            if a.assertion_uid not in seen_assertions:
                seen_assertions.add(a.assertion_uid)
                out.assertions.append(a)
        for d in b.decisions:
            if d.decision_uid not in seen_decisions:
                seen_decisions.add(d.decision_uid)
                out.decisions.append(d)
        for f in b.facts:
            if f.fact_id not in seen_facts:
                seen_facts.add(f.fact_id)
                out.facts.append(f)
        for a in b.attribute_facts:
            if a.attr_fact_id not in seen_attrs:
                seen_attrs.add(a.attr_fact_id)
                out.attribute_facts.append(a)
        for s in b.source_records:
            if s.record_uid not in seen_sources:
                seen_sources.add(s.record_uid)
                out.source_records.append(s)
        out.support_links.extend(b.support_links)
        for binding in b.relationship_fact_bindings:
            if binding not in seen_bindings:
                seen_bindings.add(binding)
                out.relationship_fact_bindings.append(binding)
    return out
