"""Rehydrate RetrievalResult / assembled-context dicts for offline QA replay."""

from __future__ import annotations

from typing import Any

from supply_chain_kg.qa.config import REFERENCE_SCHEMA_VERSION
from supply_chain_kg.qa.models import (
    AssembledContext,
    ReferenceEntry,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
)
from supply_chain_kg.retrieval.models import (
    CanonicalFactRef,
    ContextLimits,
    EvidenceRecord,
    OperationAnswer,
    PathHop,
    RetrievedContext,
    RetrievedEntity,
    RetrievedPath,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)


def _path_from_dict(d: dict[str, Any]) -> RetrievedPath:
    hops = [
        PathHop(
            from_id=h["from_id"],
            from_type=h["from_type"],
            to_id=h["to_id"],
            to_type=h["to_type"],
            relationship_type=h["relationship_type"],
            traversal_direction=h.get("traversal_direction") or "forward",
            relationship_attributes=dict(h.get("relationship_attributes") or {}),
            fact_id=h.get("fact_id"),
            edge_exists=bool(h.get("edge_exists", True)),
        )
        for h in (d.get("hops") or [])
    ]
    return RetrievedPath(
        path_id=d["path_id"],
        node_ids=list(d.get("node_ids") or []),
        node_types=list(d.get("node_types") or []),
        hops=hops,
        path_length=int(d.get("path_length") or len(hops)),
        bom_hops=d.get("bom_hops"),
        explained_entity_id=d.get("explained_entity_id"),
        start_facility_id=d.get("start_facility_id"),
        start_produced_item_id=d.get("start_produced_item_id"),
    )


def _evidence_from_dict(d: dict[str, Any]) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=d["evidence_id"],
        kind=d.get("kind") or "documentary_assertion",
        fact_id=d.get("fact_id"),
        attribute_name=d.get("attribute_name"),
        supports_canonical_attribute=d.get("supports_canonical_attribute"),
        payload=dict(d.get("payload") or {}),
    )


def retrieval_result_from_dict(data: dict[str, Any]) -> RetrievalResult:
    """Best-effort reconstruction of RetrievalResult from serialized ``to_dict()``."""
    q = data.get("query") or {}
    a = data.get("answer") or {}
    c = data.get("context") or {}
    cov = data.get("coverage") or {}

    ctx_lim_raw = q.get("context") or {}
    context_limits = ContextLimits(
        include_paths=bool(ctx_lim_raw.get("include_paths", True)),
        include_provenance=bool(ctx_lim_raw.get("include_provenance", True)),
        include_non_accepted=bool(ctx_lim_raw.get("include_non_accepted", False)),
        max_explained_entities=ctx_lim_raw.get("max_explained_entities", 10),
        max_paths_per_entity=int(ctx_lim_raw.get("max_paths_per_entity") or 1),
    )
    request = RetrievalRequest(
        operation=RetrievalOperation(q["operation"]),
        entity_id=q.get("entity_id"),
        entity_type=q.get("entity_type"),
        facility_id=q.get("facility_id"),
        item_id=q.get("item_id"),
        incident_id=q.get("incident_id"),
        fact_id=q.get("fact_id"),
        predicate=q.get("predicate"),
        subject_id=q.get("subject_id"),
        object_id=q.get("object_id"),
        max_bom_depth=q.get("max_bom_depth"),
        attribute_name=q.get("attribute_name"),
        context=context_limits,
        effective_max_bom_depth=q.get("effective_max_bom_depth"),
        strategy=q.get("strategy"),
        question=q.get("question"),
        cypher=q.get("cypher"),
        parameters=q.get("parameters"),
        generation_status=q.get("generation_status"),
        generation_trace=q.get("generation_trace"),
    )
    answer = OperationAnswer(
        operation=RetrievalOperation(a.get("operation") or q["operation"]),
        found=bool(a.get("found", True)),
        payload=dict(a.get("payload") or {}),
        qualifications=list(a.get("qualifications") or []),
    )

    entities = {
        eid: RetrievedEntity(
            entity_id=ed["entity_id"],
            entity_type=ed["entity_type"],
            attributes=dict(ed.get("attributes") or {}),
            unknown_attributes=list(ed.get("unknown_attributes") or []),
            found=bool(ed.get("found", True)),
        )
        for eid, ed in (c.get("entities") or {}).items()
    }
    facts = {
        fid: CanonicalFactRef(
            fact_id=fd["fact_id"],
            predicate=fd["predicate"],
            subject_id=fd["subject_id"],
            object_id=fd["object_id"],
            relationship_exists=bool(fd.get("relationship_exists", True)),
            canonical_fact_node_exists=bool(fd.get("canonical_fact_node_exists", False)),
            relationship_attributes=dict(fd.get("relationship_attributes") or {}),
        )
        for fid, fd in (c.get("facts") or {}).items()
    }
    paths = [_path_from_dict(p) for p in (c.get("paths") or [])]
    evidence = {
        eid: _evidence_from_dict(ed) for eid, ed in (c.get("evidence") or {}).items()
    }
    alternate = [_evidence_from_dict(ed) for ed in (c.get("alternate_claims") or [])]
    non_accepted = [_evidence_from_dict(ed) for ed in (c.get("non_accepted_claims") or [])]
    context = RetrievedContext(
        entities=entities,
        facts=facts,
        paths=paths,
        evidence=evidence,
        alternate_claims=alternate,
        non_accepted_claims=non_accepted,
        explained_entity_ids=list(c.get("explained_entity_ids") or []),
    )

    # Coverage: pass through known fields; ignore unknowns
    coverage_fields = {f.name for f in RetrievalCoverage.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    cov_kwargs = {k: v for k, v in cov.items() if k in coverage_fields}
    coverage = RetrievalCoverage(**cov_kwargs)

    return RetrievalResult(query=request, answer=answer, context=context, coverage=coverage)


def assembled_context_from_dict(data: dict[str, Any]) -> AssembledContext:
    """Rehydrate a frozen AssembledContext for historical validation/render replay."""
    fields = {f.name for f in AssembledContext.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    kwargs = {k: v for k, v in (data or {}).items() if k in fields}
    return AssembledContext(**kwargs)


def reference_registry_from_dict(data: dict[str, Any] | None) -> ReferenceRegistry:
    """Rehydrate a frozen ReferenceRegistry."""
    raw = data or {}
    entries_raw = raw.get("entries") or {}
    registry = ReferenceRegistry(
        schema_version=str(raw.get("schema_version") or REFERENCE_SCHEMA_VERSION)
    )
    for rid, ed in entries_raw.items():
        kind = ed.get("kind") or ReferenceKind.EVIDENCE
        role = ed.get("role") or ReferenceRole.RELATED_CONTEXT
        registry.entries[rid] = ReferenceEntry(
            ref_id=ed.get("ref_id") or rid,
            kind=ReferenceKind(kind) if not isinstance(kind, ReferenceKind) else kind,
            role=ReferenceRole(role) if not isinstance(role, ReferenceRole) else role,
            original_identity=ed.get("original_identity"),
            summary=ed.get("summary") or "",
            payload=dict(ed.get("payload") or {}),
        )
    return registry


def retrieval_payload_has_truncated_ids(payload: dict[str, Any] | None) -> bool:
    """Detect RetrievalResult payloads whose identity lists were already truncated."""
    if not payload:
        return False

    def _check(obj: dict[str, Any]) -> bool:
        for key, val in obj.items():
            if key.endswith("_truncated") and val is True:
                total_key = key[: -len("_truncated")] + "_total"
                if isinstance(obj.get(total_key), int) and isinstance(
                    obj.get(key[: -len("_truncated")]), list
                ):
                    if obj[total_key] > len(obj[key[: -len("_truncated")]]):
                        return True
            if isinstance(val, dict) and _check(val):
                return True
        return False

    return _check(payload)
