"""Seed-local context assembly for the M6.3 graph-expansion experiment.

Reuses captured C3 interpretation, selection, seeds, and epistemic filtering.
Does not perform multi-hop expansion or emit global computed answers.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from neo4j import Session

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.qa.assemble import assemble_context
from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.retrieval.entities import retrieve_entity
from supply_chain_kg.retrieval.evidence import enrich_facts, ensure_fact_ref
from supply_chain_kg.retrieval.models import (
    ENTITY_LABELS,
    EvidenceRecord,
    OperationAnswer,
    RetrievedContext,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)
from supply_chain_kg.retrieval.serialize import to_jsonable

M6_DOCUMENTS = REPO_ROOT / "data" / "m6_world" / "development" / "documents"
LOCAL_PREDICATES = ("OPERATES", "PRODUCES", "USED_IN", "REQUIRED_BY", "PLACES", "AFFECTS")
FORBIDDEN_COMPUTED_KEYS = (
    "distinct_order_ids",
    "distinct_customer_ids",
    "distinct_dependent_ids",
    "distinct_order_count",
    "distinct_customer_count",
    "distinct_dependent_count",
)
SEED_LOCAL_NOTE = (
    "Seed-local condition: selected seeds, matched assertions, entity cards, "
    "directly incident canonical facts, and associated evidence. "
    "No multi-hop expansion or global computed answer."
)


def captured_payload(outcome: dict[str, Any]) -> dict[str, Any]:
    result = outcome.get("complete_retrieval_result") or {}
    return dict((result.get("answer") or {}).get("payload") or {})


def upstream_state(outcome: dict[str, Any]) -> dict[str, Any]:
    payload = captured_payload(outcome)
    return {
        "interpretation": copy.deepcopy(payload.get("interpretation") or {}),
        "candidates": copy.deepcopy(payload.get("candidates") or {}),
        "selection": copy.deepcopy(payload.get("selection") or {}),
        "seeds": copy.deepcopy(payload.get("seeds") or []),
        "matched_assertions": copy.deepcopy(payload.get("matched_assertions") or []),
        "excluded_claims": copy.deepcopy(payload.get("excluded_claims") or []),
        "unsupported_mapping_cases": copy.deepcopy(payload.get("unsupported_mapping_cases") or []),
        "seed_mapping_notes": copy.deepcopy(payload.get("seed_mapping_notes") or []),
    }


def _entity_type_for(seed: dict[str, Any]) -> str | None:
    etype = seed.get("entity_type")
    if etype in ENTITY_LABELS:
        return str(etype)
    return None


def _incident_rows(session: Session, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    rows = session.run(
        f"""
        MATCH (n:{entity_type} {{id: $id}})-[r]-(m)
        WHERE type(r) IN $preds
        RETURN type(r) AS predicate,
               startNode(r).id AS subject_id,
               endNode(r).id AS object_id,
               r.fact_id AS fact_id,
               labels(startNode(r)) AS subject_labels,
               labels(endNode(r)) AS object_labels,
               m.id AS neighbor_id,
               labels(m) AS neighbor_labels
        """,
        id=entity_id,
        preds=list(LOCAL_PREDICATES),
    )
    out = []
    for row in rows:
        out.append(
            {
                "predicate": row["predicate"],
                "subject_id": row["subject_id"],
                "object_id": row["object_id"],
                "fact_id": row["fact_id"],
                "neighbor_id": row["neighbor_id"],
                "neighbor_type": next(
                    (label for label in (row["neighbor_labels"] or []) if label in ENTITY_LABELS),
                    None,
                ),
            }
        )
    out.sort(key=lambda item: (item.get("fact_id") or "", item.get("predicate") or "", item.get("object_id") or ""))
    return out


def _add_entity(session: Session, context: RetrievedContext, entity_type: str, entity_id: str) -> None:
    if entity_id in context.entities:
        return
    result = retrieve_entity(session, entity_type=entity_type, entity_id=entity_id)
    context.entities.update(result.context.entities)
    if entity_id not in context.entities:
        from supply_chain_kg.retrieval.models import RetrievedEntity

        context.entities[entity_id] = RetrievedEntity(
            entity_id=entity_id,
            entity_type=entity_type,
            found=False,
        )


def assemble_seed_local_result(
    session: Session,
    outcome: dict[str, Any],
    *,
    documents_root: Path | None = None,
    max_facts: int = 30,
) -> tuple[RetrievalResult, dict[str, Any]]:
    """Build a seed-local RetrievalResult from a captured C3 outcome."""
    docs_root = documents_root or M6_DOCUMENTS
    captured = outcome.get("complete_retrieval_result") or {}
    query = captured.get("query") or {}
    upstream = upstream_state(outcome)
    context = RetrievedContext()
    local_rows: list[dict[str, Any]] = []
    missing_entities: list[str] = []

    seeds = sorted(
        upstream["seeds"],
        key=lambda seed: (str(seed.get("entity_type") or ""), str(seed.get("entity_id") or "")),
    )
    for seed in seeds:
        etype = _entity_type_for(seed)
        eid = str(seed.get("entity_id") or "")
        if not etype or not eid:
            continue
        _add_entity(session, context, etype, eid)
        if not context.entities[eid].found:
            missing_entities.append(eid)
            continue
        for row in _incident_rows(session, etype, eid):
            local_rows.append(row)
            neighbor_type = row.get("neighbor_type")
            neighbor_id = row.get("neighbor_id")
            if neighbor_type and neighbor_id:
                _add_entity(session, context, str(neighbor_type), str(neighbor_id))

    # Preserve captured matched-fact IDs as local facts when present.
    for seed in seeds:
        for fact_id in seed.get("matched_fact_ids") or []:
            if fact_id and fact_id not in {row.get("fact_id") for row in local_rows}:
                local_rows.append({"fact_id": fact_id, "predicate": None, "subject_id": None, "object_id": None})

    local_rows.sort(key=lambda item: str(item.get("fact_id") or ""))
    bounded_rows = local_rows[:max_facts]
    omitted_facts = max(0, len(local_rows) - len(bounded_rows))
    fact_ids: list[str] = []
    for row in bounded_rows:
        predicate = row.get("predicate")
        subject_id = row.get("subject_id")
        object_id = row.get("object_id")
        fact_id = row.get("fact_id")
        if predicate and subject_id and object_id:
            ref = ensure_fact_ref(
                session,
                context,
                predicate=str(predicate),
                subject_id=str(subject_id),
                object_id=str(object_id),
                fact_id=str(fact_id) if fact_id else None,
            )
            if ref.relationship_exists:
                fact_ids.append(ref.fact_id)
        elif fact_id:
            payload = retrieve_fact_payload(session, str(fact_id))
            if payload.get("predicate") and payload.get("subject_id") and payload.get("object_id"):
                ref = ensure_fact_ref(
                    session,
                    context,
                    predicate=str(payload["predicate"]),
                    subject_id=str(payload["subject_id"]),
                    object_id=str(payload["object_id"]),
                    fact_id=str(fact_id),
                )
                if ref.relationship_exists:
                    fact_ids.append(ref.fact_id)

    fact_ids = sorted(set(fact_ids))
    provenance = enrich_facts(
        session,
        context,
        fact_ids,
        include_non_accepted=True,
        include_attribute="lead_time_days",
        documents_root=docs_root,
    )

    for assertion in upstream["matched_assertions"]:
        uid = str(assertion.get("assertion_uid") or "")
        if not uid:
            continue
        eid = f"matched:{uid}"
        if eid not in context.evidence:
            context.evidence[eid] = EvidenceRecord(
                evidence_id=eid,
                kind="documentary_assertion",
                fact_id=assertion.get("fact_id"),
                payload=copy.deepcopy(assertion),
            )

    for claim in upstream["excluded_claims"]:
        uid = str(claim.get("assertion_uid") or claim.get("fact_id") or "")
        if not uid:
            continue
        record = EvidenceRecord(
            evidence_id=f"excluded:{uid}",
            kind="non_accepted_claim",
            fact_id=claim.get("fact_id"),
            payload={
                "note": "Non-accepted or excluded claim; not a positive canonical fact.",
                **copy.deepcopy(claim),
            },
        )
        if record.evidence_id not in {item.evidence_id for item in context.non_accepted_claims}:
            context.non_accepted_claims.append(record)

    context.non_accepted_claims.sort(key=lambda item: item.evidence_id)
    context.alternate_claims.sort(key=lambda item: item.evidence_id)
    local_entity_ids = sorted(context.entities)
    local_fact_ids = sorted(context.facts)
    payload = {
        "strategy": "semantic_graphrag",
        "interpretation": upstream["interpretation"],
        "selection": upstream["selection"],
        "seeds": upstream["seeds"],
        "matched_assertions": upstream["matched_assertions"],
        "excluded_claims": upstream["excluded_claims"],
        "unsupported_mapping_cases": upstream["unsupported_mapping_cases"],
        "seed_mapping_notes": upstream["seed_mapping_notes"],
        "aggregated_answer": {
            "operation": (upstream["interpretation"] or {}).get("structural_operation"),
            "seed_local": True,
            "extended_expansion": False,
            "local_entity_ids": local_entity_ids,
            "local_fact_ids": local_fact_ids,
            "note": SEED_LOCAL_NOTE,
        },
    }
    found = bool(seeds) or bool(upstream["matched_assertions"]) or bool(upstream["excluded_claims"])
    result = RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            strategy="semantic_graphrag",
            question=query.get("question") or outcome.get("question_text"),
            generation_status=query.get("generation_status"),
            generation_trace=query.get("generation_trace"),
            max_bom_depth=query.get("max_bom_depth"),
            effective_max_bom_depth=query.get("effective_max_bom_depth"),
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.SEMANTIC_GRAPHRAG,
            found=found,
            payload=payload,
            qualifications=[
                "Exact vector search ≠ exhaustive semantic discovery.",
                "Similarity scores are not calibrated probabilities.",
                "Excluded claims remain available without creating positive expansion seeds.",
                SEED_LOCAL_NOTE,
            ],
        ),
        context=context,
        coverage=RetrievalCoverage(
            answer_complete_within_scope=True,
            provenance_requested=True,
            provenance_availability=provenance.get("provenance_availability") or "none",
            vector_search_mode="exact_cosine",
            semantic_relevance="selector_selected" if upstream["selection"].get("status") == "selected" else "not_assessed",
            semantic_seed_recall="unknown",
            structural_complete_for_selected_seeds=False,
            global_semantic_completeness="not_established",
            notes=[
                "seed_local_condition",
                "no_multi_hop_expansion",
                "no_global_computed_answer",
                "semantic_seed_recall=unknown",
            ],
        ),
    )
    knowledge = {
        "n_seeds": len(seeds),
        "seed_ids": [f"{s.get('entity_type')}:{s.get('entity_id')}" for s in seeds],
        "n_matched_assertions": len(upstream["matched_assertions"]),
        "n_excluded_claims": len(upstream["excluded_claims"]),
        "local_entity_ids": local_entity_ids,
        "local_fact_ids": local_fact_ids,
        "n_local_facts": len(local_fact_ids),
        "n_evidence": len(context.evidence),
        "n_non_accepted": len(context.non_accepted_claims),
        "n_alternate": len(context.alternate_claims),
        "omitted_local_facts": omitted_facts,
        "missing_entities": missing_entities,
        "paths": len(context.paths),
    }
    return result, knowledge


def retrieve_fact_payload(session: Session, fact_id: str) -> dict[str, Any]:
    row = session.run(
        """
        MATCH (f:CanonicalFact {fact_id: $fid})
        RETURN f.predicate AS predicate, f.subject_id AS subject_id, f.object_id AS object_id
        """,
        fid=fact_id,
    ).single()
    if row is None:
        return {}
    return {
        "predicate": row["predicate"],
        "subject_id": row["subject_id"],
        "object_id": row["object_id"],
    }


def assembled_seed_local(
    result: RetrievalResult,
    *,
    question: str,
    context_config: ContextConfig | None = None,
) -> tuple[Any, Any]:
    return assemble_context(
        result,
        question=question,
        strategy="semantic_graphrag",
        config=context_config or ContextConfig(max_context_tokens=3500, token_estimator="chars_div_4"),
    )


def leakage_report(assembled: dict[str, Any], retrieval: dict[str, Any]) -> dict[str, Any]:
    computed = assembled.get("computed_results") or {}
    payload = computed.get("payload") or {}
    agg = payload.get("aggregated_answer") if isinstance(payload, dict) else {}
    retrieval_payload = ((retrieval.get("answer") or {}).get("payload") or {})
    retrieval_agg = retrieval_payload.get("aggregated_answer") if isinstance(retrieval_payload, dict) else {}
    inspected = {
        "assembled_payload_keys": sorted(payload.keys()) if isinstance(payload, dict) else [],
        "assembled_agg_keys": sorted((agg or {}).keys()) if isinstance(agg, dict) else [],
        "retrieval_agg_keys": sorted((retrieval_agg or {}).keys()) if isinstance(retrieval_agg, dict) else [],
        "counts": computed.get("counts") or {},
    }
    forbidden_present = [
        key
        for key in FORBIDDEN_COMPUTED_KEYS
        if key in inspected["assembled_agg_keys"]
        or key in inspected["retrieval_agg_keys"]
        or key in inspected["counts"]
        or key in (payload if isinstance(payload, dict) else {})
    ]
    paths = assembled.get("supporting_paths") or []
    long_paths = [p for p in paths if int(p.get("path_length") or 0) > 1]
    per_seed_present = "per_seed" in inspected["assembled_agg_keys"] or "per_seed" in inspected["retrieval_agg_keys"]
    return {
        "forbidden_computed_keys_present": forbidden_present,
        "n_supporting_paths": len(paths),
        "n_paths_longer_than_one_hop": len(long_paths),
        "per_seed_expansion_payload_present": per_seed_present,
        "aggregated_seed_local": bool((agg or {}).get("seed_local")),
        "extended_expansion_flag": bool((agg or {}).get("extended_expansion")),
        "ok": not forbidden_present
        and not long_paths
        and not per_seed_present
        and bool((agg or {}).get("seed_local"))
        and not bool((agg or {}).get("extended_expansion")),
    }


def knowledge_delta(full_knowledge: dict[str, Any], local_knowledge: dict[str, Any]) -> dict[str, Any]:
    full_facts = set(full_knowledge.get("fact_ids") or [])
    local_facts = set(local_knowledge.get("local_fact_ids") or [])
    return {
        "facts_only_in_full": sorted(full_facts - local_facts),
        "facts_only_in_seed_local": sorted(local_facts - full_facts),
        "shared_facts": sorted(full_facts & local_facts),
        "full_n_paths": full_knowledge.get("n_paths"),
        "seed_local_n_paths": local_knowledge.get("paths"),
        "full_computed_ids": full_knowledge.get("computed_ids") or [],
        "seed_local_has_computed_expansion_ids": False,
    }


def full_condition_knowledge(outcome: dict[str, Any]) -> dict[str, Any]:
    result = outcome.get("complete_retrieval_result") or {}
    context = result.get("context") or {}
    payload = ((result.get("answer") or {}).get("payload") or {})
    agg = payload.get("aggregated_answer") or {}
    computed_ids = []
    for key in (
        "distinct_order_ids",
        "distinct_customer_ids",
        "distinct_dependent_ids",
        "distinct_item_ids",
    ):
        val = agg.get(key)
        if isinstance(val, list):
            computed_ids.extend(str(x) for x in val)
    assembled = outcome.get("assembled_generation_context") or {}
    diagnostics = assembled.get("diagnostics") or {}
    return {
        "interpretation": payload.get("interpretation"),
        "selection": payload.get("selection"),
        "seeds": payload.get("seeds"),
        "fact_ids": sorted((context.get("facts") or {}).keys()),
        "n_facts": len(context.get("facts") or {}),
        "n_paths": len(context.get("paths") or []),
        "n_evidence": len(context.get("evidence") or {}),
        "computed_ids": computed_ids,
        "aggregated_keys": sorted(agg.keys()) if isinstance(agg, dict) else [],
        "assembled_bytes": diagnostics.get("assembled_context_bytes"),
        "assembled_tokens_estimate": None
        if diagnostics.get("assembled_context_bytes") is None
        else max(1, (int(diagnostics["assembled_context_bytes"]) + 3) // 4),
        "truncation": assembled.get("truncation"),
        "final_status": outcome.get("final_status"),
        "final_answer_text": outcome.get("final_answer_text"),
    }


def parity_check(outcome: dict[str, Any], seed_local_result: RetrievalResult) -> dict[str, Any]:
    upstream = upstream_state(outcome)
    payload = seed_local_result.answer.payload or {}
    mismatches = []
    for key in (
        "interpretation",
        "selection",
        "seeds",
        "matched_assertions",
        "excluded_claims",
    ):
        if payload.get(key) != upstream.get(key):
            mismatches.append(key)
    interpretation = upstream.get("interpretation") or {}
    return {
        "question_id": outcome.get("question_id"),
        "upstream_match": not mismatches,
        "mismatched_fields": mismatches,
        "unsupported_interpretation": bool(interpretation.get("unsupported")),
        "structural_operation": interpretation.get("structural_operation"),
        "n_seeds": len(upstream.get("seeds") or []),
        "full_config_hash": outcome.get("configuration_sha256"),
        "captured_full_available": bool(outcome.get("final_answer_text")),
    }


def to_jsonable_result(result: RetrievalResult) -> dict[str, Any]:
    return to_jsonable(result.to_dict())
