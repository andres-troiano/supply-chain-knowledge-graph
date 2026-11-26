"""Deterministic, budget-aware context assembly from RetrievalResult."""

from __future__ import annotations

import copy
import time
from dataclasses import asdict
from typing import Any

from supply_chain_kg.qa.config import (
    CONTEXT_ASSEMBLY_POLICY_VERSION,
    REFERENCE_SCHEMA_VERSION,
    ContextConfig,
)
from supply_chain_kg.qa.models import (
    AssembledContext,
    ReferenceEntry,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
)
from supply_chain_kg.qa.tokens import estimate_json_tokens, estimate_tokens
from supply_chain_kg.retrieval.models import RetrievalResult
from supply_chain_kg.retrieval.serialize import to_jsonable


_DOMAIN_QUALIFICATIONS = (
    "Structural exposure does not imply actual production or delivery delays.",
    "A resolved incident may retain historical AFFECTS relationships.",
    "Known alternative production does not imply available capacity.",
    "Single sourcing refers to known producers in the graph.",
    "Missing relationships do not establish real-world falsity.",
    "Unknown lead time is not zero.",
    "Semantic seed retrieval does not establish exhaustive discovery.",
    "Selected supporting paths may be representative rather than exhaustive.",
)


def _extract_result_id_lists(payload: dict[str, Any]) -> list[str]:
    """Collect canonical identity lists from common answer payloads."""
    ids: list[str] = []
    for key in (
        "order_ids",
        "distinct_order_ids",
        "item_ids",
        "distinct_item_ids",
        "customer_ids",
        "distinct_customer_ids",
        "dependent_ids",
        "distinct_dependent_ids",
        "facility_ids",
        "producer_ids",
    ):
        val = payload.get(key)
        if isinstance(val, list):
            ids.extend(str(x) for x in val)
    # nested aggregated semantic answers
    for nested_key in ("aggregated_answer",):
        nested = payload.get(nested_key)
        if isinstance(nested, dict):
            ids.extend(_extract_result_id_lists(nested))
    return ids


def _computed_projection(
    result: RetrievalResult,
    *,
    max_ids: int,
) -> tuple[dict[str, Any], list[str], list[str]]:
    # Deep copy so nested aggregated_answer / ID lists are never mutated in ``result``.
    payload = copy.deepcopy(result.answer.payload or {})
    # Drop bulky operational traces from model context only (not from the input).
    for drop in (
        "diagnostics",
        "candidates",
        "lexical_baseline",
        "generation_trace",
        "per_seed_results",
        "index",
    ):
        payload.pop(drop, None)

    all_ids = _extract_result_id_lists(payload)
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for i in all_ids:
        if i not in seen:
            seen.add(i)
            ordered.append(i)
    included = ordered[:max_ids]
    omitted = ordered[max_ids:]

    # Bound ID lists only on the deep-copied projection payload.
    def _bound_list(key: str, obj: dict[str, Any]) -> None:
        val = obj.get(key)
        if isinstance(val, list) and len(val) > max_ids:
            obj[key] = val[:max_ids]
            obj[f"{key}_truncated"] = True
            obj[f"{key}_total"] = len(val)
            obj[f"{key}_omitted_count"] = len(val) - max_ids

    for key in list(payload.keys()):
        if key.endswith("_ids") or key in {"orders", "items", "customers", "rows"}:
            _bound_list(key, payload)
    agg = payload.get("aggregated_answer")
    if isinstance(agg, dict):
        for key in list(agg.keys()):
            if key.endswith("_ids"):
                _bound_list(key, agg)

    computed = {
        "operation": result.answer.operation.value
        if hasattr(result.answer.operation, "value")
        else str(result.answer.operation),
        "found": result.answer.found,
        "strategy": result.query.strategy,
        "payload": payload,
        "counts": {},
    }
    # Promote common counts from the *original* payload (authoritative).
    original_payload = result.answer.payload or {}
    for ck in (
        "distinct_order_count",
        "distinct_customer_count",
        "row_count",
        "item_count",
    ):
        if ck in original_payload:
            computed["counts"][ck] = original_payload[ck]
        nested = original_payload.get("aggregated_answer")
        if isinstance(nested, dict) and ck in nested:
            computed["counts"][ck] = nested[ck]
    if ordered:
        computed["counts"]["result_id_total"] = len(ordered)
        computed["counts"]["result_id_in_context"] = len(included)
        computed["counts"]["result_id_omitted"] = len(omitted)

    return to_jsonable(computed), included, omitted


def _mandatory_qualifications(result: RetrievalResult) -> list[str]:
    quals: list[str] = []
    quals.extend(result.answer.qualifications or [])
    cov = result.coverage
    if cov.structural_exposure_only:
        quals.append(_DOMAIN_QUALIFICATIONS[0])
    if cov.supporting_paths_exhaustive is False:
        quals.append(_DOMAIN_QUALIFICATIONS[7])
    if cov.global_semantic_completeness == "not_established":
        quals.append(_DOMAIN_QUALIFICATIONS[6])
    if cov.semantic_seed_recall == "unknown":
        quals.append(
            "Semantic seed recall is unknown; absence of seeds does not prove no relevant entities exist."
        )
    if cov.provenance_availability in {"none", "partial"}:
        quals.append(
            f"Source-level provenance availability: {cov.provenance_availability}."
        )
    if cov.supporting_fact_coverage == "not_established":
        quals.append(
            "Supporting fact-level provenance for this dynamic query result is not established."
        )
    if cov.context_truncated or cov.result_truncated:
        quals.append("Retrieval or explanatory context was truncated.")
    if cov.execution_complete is False:
        quals.append("Query execution did not complete successfully.")
    if cov.semantic_correctness == "not_assessed":
        # informational only for T2C — not always mandatory in rendered answer
        pass
    # Deduplicate preserving order
    out: list[str] = []
    seen: set[str] = set()
    for q in quals:
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def _answerability(result: RetrievalResult) -> dict[str, Any]:
    cov = result.coverage
    payload = result.answer.payload or {}
    empty = not result.answer.found
    # Heuristic empty sets
    for key in ("distinct_order_count", "row_count", "item_count"):
        if payload.get(key) == 0:
            empty = True
    agg = payload.get("aggregated_answer")
    if isinstance(agg, dict) and agg.get("empty_seeds"):
        empty = True
    return {
        "retrieval_found": result.answer.found,
        "empty_result_set": empty,
        "execution_outcome": cov.execution_outcome,
        "validation_outcome": cov.validation_outcome,
        "generation_status": result.query.generation_status,
        "global_semantic_completeness": cov.global_semantic_completeness,
        "semantic_seed_recall": cov.semantic_seed_recall,
        "provenance_availability": cov.provenance_availability,
        "context_truncated": cov.context_truncated,
        "result_truncated": cov.result_truncated,
    }


def assemble_context(
    result: RetrievalResult,
    *,
    question: str | None = None,
    strategy: str | None = None,
    config: ContextConfig | None = None,
) -> tuple[AssembledContext, ReferenceRegistry]:
    """Build AssembledContext + ReferenceRegistry without mutating ``result``."""
    cfg = config or ContextConfig()
    t0 = time.perf_counter()
    registry = ReferenceRegistry(schema_version=REFERENCE_SCHEMA_VERSION)

    computed, included_ids, omitted_ids = _computed_projection(
        result, max_ids=cfg.max_result_ids_in_context
    )
    mandatory = _mandatory_qualifications(result)
    answerability = _answerability(result)

    # Reference: computed result
    registry.entries["R1"] = ReferenceEntry(
        ref_id="R1",
        kind=ReferenceKind.COMPUTED_RESULT,
        role=ReferenceRole.COMPUTATIONAL_TRACE,
        original_identity=str(result.answer.operation),
        summary="Authoritative computed retrieval answer (not source prose).",
        payload={
            "operation": computed.get("operation"),
            "counts": computed.get("counts"),
            "found": computed.get("found"),
        },
    )

    facts_src = list((result.context.facts or {}).values())
    paths_src = list(result.context.paths or [])
    evidence_src = list((result.context.evidence or {}).values())
    alt_src = list(result.context.alternate_claims or [])
    non_src = list(result.context.non_accepted_claims or [])

    omitted_units = {
        "facts": max(0, len(facts_src) - cfg.max_facts),
        "paths": max(0, len(paths_src) - cfg.max_paths),
        "evidence": max(0, len(evidence_src) - cfg.max_evidence_units),
        "alternate_claims": max(0, len(alt_src) - cfg.max_alternate_claims),
        "non_accepted_claims": max(0, len(non_src) - cfg.max_non_accepted_claims),
        "result_ids": len(omitted_ids),
    }

    supporting_facts: list[dict[str, Any]] = []
    for i, fact in enumerate(facts_src[: cfg.max_facts]):
        ref_id = f"F{i+1}"
        data = to_jsonable(asdict(fact) if hasattr(fact, "__dataclass_fields__") else dict(fact))
        supporting_facts.append({"ref_id": ref_id, **data})
        registry.entries[ref_id] = ReferenceEntry(
            ref_id=ref_id,
            kind=ReferenceKind.FACT,
            role=ReferenceRole.CANONICAL_SUPPORT,
            original_identity=data.get("fact_id"),
            summary=f"{data.get('predicate')} {data.get('subject_id')}->{data.get('object_id')}",
            payload=data,
        )

    supporting_paths: list[dict[str, Any]] = []
    if cfg.include_paths:
        for i, path in enumerate(paths_src[: cfg.max_paths]):
            ref_id = f"P{i+1}"
            data = to_jsonable(asdict(path) if hasattr(path, "__dataclass_fields__") else dict(path))
            # Ensure hops retain fact_id links (do not strip)
            supporting_paths.append({"ref_id": ref_id, **data})
            registry.entries[ref_id] = ReferenceEntry(
                ref_id=ref_id,
                kind=ReferenceKind.PATH,
                role=ReferenceRole.RELATED_CONTEXT,
                original_identity=data.get("path_id"),
                summary=f"path len={data.get('path_length')} explained={data.get('explained_entity_id')}",
                payload={
                    "path_id": data.get("path_id"),
                    "node_ids": data.get("node_ids"),
                    "hop_fact_ids": [
                        h.get("fact_id")
                        for h in (data.get("hops") or [])
                        if isinstance(h, dict) and h.get("fact_id")
                    ],
                },
            )

    supporting_evidence: list[dict[str, Any]] = []
    if cfg.include_provenance:
        for i, ev in enumerate(evidence_src[: cfg.max_evidence_units]):
            ref_id = f"E{i+1}"
            data = to_jsonable(asdict(ev) if hasattr(ev, "__dataclass_fields__") else dict(ev))
            # Compact: drop huge nested payloads partially
            payload = dict(data.get("payload") or {})
            if len(str(payload)) > 2000:
                data["payload"] = {"truncated": True, "keys": sorted(payload.keys())[:20]}
            supporting_evidence.append({"ref_id": ref_id, **data})
            role = ReferenceRole.CANONICAL_SUPPORT
            if data.get("supports_canonical_attribute") is False:
                role = ReferenceRole.RELATED_CONTEXT
            registry.entries[ref_id] = ReferenceEntry(
                ref_id=ref_id,
                kind=ReferenceKind.EVIDENCE,
                role=role,
                original_identity=data.get("evidence_id"),
                summary=f"{data.get('kind')} fact={data.get('fact_id')}",
                payload={"kind": data.get("kind"), "fact_id": data.get("fact_id")},
            )

    alternate_claims: list[dict[str, Any]] = []
    if cfg.include_alternate_claims:
        for i, ev in enumerate(alt_src[: cfg.max_alternate_claims]):
            ref_id = f"A{i+1}"
            data = to_jsonable(asdict(ev) if hasattr(ev, "__dataclass_fields__") else dict(ev))
            alternate_claims.append({"ref_id": ref_id, **data})
            registry.entries[ref_id] = ReferenceEntry(
                ref_id=ref_id,
                kind=ReferenceKind.ALTERNATE_CLAIM,
                role=ReferenceRole.ALTERNATIVE_CLAIM,
                original_identity=data.get("evidence_id"),
                summary="Alternative / non-canonical attribute claim",
                payload={"fact_id": data.get("fact_id"), "attribute_name": data.get("attribute_name")},
            )

    non_accepted: list[dict[str, Any]] = []
    if cfg.include_non_accepted:
        for i, ev in enumerate(non_src[: cfg.max_non_accepted_claims]):
            ref_id = f"N{i+1}"
            data = to_jsonable(asdict(ev) if hasattr(ev, "__dataclass_fields__") else dict(ev))
            non_accepted.append({"ref_id": ref_id, **data})
            registry.entries[ref_id] = ReferenceEntry(
                ref_id=ref_id,
                kind=ReferenceKind.NON_ACCEPTED_CLAIM,
                role=ReferenceRole.NON_ACCEPTED_CLAIM,
                original_identity=data.get("evidence_id"),
                summary="Non-accepted or negative claim (not positive expansion support)",
                payload={"fact_id": data.get("fact_id"), "kind": data.get("kind")},
            )

    for i, q in enumerate(mandatory):
        ref_id = f"Q{i+1}"
        registry.entries[ref_id] = ReferenceEntry(
            ref_id=ref_id,
            kind=ReferenceKind.QUALIFICATION,
            role=ReferenceRole.RELATED_CONTEXT,
            summary=q,
            payload={"text": q},
        )

    ctx = AssembledContext(
        policy_version=CONTEXT_ASSEMBLY_POLICY_VERSION,
        strategy=strategy or result.query.strategy,
        question=question or result.query.question,
        computed_results=computed,
        supporting_facts=supporting_facts,
        supporting_paths=supporting_paths,
        supporting_evidence=supporting_evidence,
        alternate_claims=alternate_claims,
        non_accepted_claims=non_accepted,
        qualifications=list(result.answer.qualifications or []),
        mandatory_qualifications=mandatory,
        truncation={
            "result_ids_truncated": bool(omitted_ids),
            "omitted_result_id_count": len(omitted_ids),
            "omitted_units": omitted_units,
            "paths_exhaustive": result.coverage.supporting_paths_exhaustive,
            "context_truncated_flag": result.coverage.context_truncated,
            "result_truncated_flag": result.coverage.result_truncated,
        },
        included_result_ids=included_ids,
        omitted_result_ids=omitted_ids[:200],  # bound storage
        omitted_units=omitted_units,
        answerability=answerability,
    )

    # Budget: shrink optional sections if over token budget; never drop mandatory quals
    body = {
        "computed_results": ctx.computed_results,
        "supporting_facts": ctx.supporting_facts,
        "supporting_paths": ctx.supporting_paths,
        "supporting_evidence": ctx.supporting_evidence,
        "alternate_claims": ctx.alternate_claims,
        "non_accepted_claims": ctx.non_accepted_claims,
        "mandatory_qualifications": ctx.mandatory_qualifications,
        "truncation": ctx.truncation,
        "reference_ids": registry.all_ids(),
    }
    tokens = estimate_json_tokens(body, method=cfg.token_estimator)
    budget_notes: list[str] = []
    if tokens > cfg.max_context_tokens:
        # Drop optional layers in priority order (reverse of priority)
        for attr, label in (
            ("alternate_claims", "alternate_claims"),
            ("non_accepted_claims", "non_accepted_claims"),
            ("supporting_evidence", "supporting_evidence"),
            ("supporting_paths", "supporting_paths"),
        ):
            if tokens <= cfg.max_context_tokens:
                break
            current = getattr(ctx, attr)
            if not current:
                continue
            # Halve until fits or empty
            while current and tokens > cfg.max_context_tokens:
                cut = max(1, len(current) // 2)
                removed = current[len(current) - cut :]
                current = current[: len(current) - cut]
                setattr(ctx, attr, current)
                omitted_units[label] = omitted_units.get(label, 0) + len(removed)
                for item in removed:
                    rid = item.get("ref_id")
                    if rid and rid in registry.entries:
                        del registry.entries[rid]
                body[attr] = current
                tokens = estimate_json_tokens(
                    {
                        **body,
                        "mandatory_qualifications": ctx.mandatory_qualifications,
                        "reference_ids": registry.all_ids(),
                    },
                    method=cfg.token_estimator,
                )
                budget_notes.append(f"budget_trimmed:{label}:removed={len(removed)}")
        if tokens > cfg.max_context_tokens:
            budget_notes.append(
                "budget_exhausted_with_mandatory_content:"
                f"estimated_tokens={tokens}:limit={cfg.max_context_tokens}"
            )
            ctx.truncation["budget_limitation"] = True

    ctx.omitted_units = omitted_units
    ctx.truncation["omitted_units"] = omitted_units
    ctx.budget = {
        "max_context_tokens": cfg.max_context_tokens,
        "estimated_context_tokens": tokens,
        "token_estimator": cfg.token_estimator,
        "token_estimator_limitation": (
            "chars/4 approximation; excludes system prompt, schema, and provider framing."
        ),
        "notes": budget_notes,
    }
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
    original_bytes = len(
        __import__("json").dumps(result.to_dict(), default=str).encode("utf-8")
    )
    assembled_bytes = len(
        __import__("json").dumps(ctx.to_dict(), default=str).encode("utf-8")
    )
    ctx.diagnostics = {
        "assembly_ms": elapsed_ms,
        "original_retrieval_result_bytes": original_bytes,
        "assembled_context_bytes": assembled_bytes,
        "n_facts_retained": len(ctx.supporting_facts),
        "n_paths_retained": len(ctx.supporting_paths),
        "n_evidence_retained": len(ctx.supporting_evidence),
        "n_references": len(registry.entries),
        "policy_version": CONTEXT_ASSEMBLY_POLICY_VERSION,
    }
    return ctx, registry
