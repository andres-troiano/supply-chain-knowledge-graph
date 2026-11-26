"""Offline QA replay helpers with explicit historical vs full-pipeline modes.

Historical mode uses frozen assembled_context + reference_registry + generation.
Full-pipeline mode reassembles from a RetrievalResult and is only claimed complete
when the retrieval payload is not already truncated.
"""

from __future__ import annotations

from typing import Any, Literal

from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.qa.deserialize import (
    assembled_context_from_dict,
    reference_registry_from_dict,
    retrieval_payload_has_truncated_ids,
    retrieval_result_from_dict,
)
from supply_chain_kg.qa.generate import coerce_provider_answer
from supply_chain_kg.qa.llm_ops import _generated_from_provider
from supply_chain_kg.qa.pipeline import assemble_from_retrieval, validate_and_render

ReplayMode = Literal["historical", "full_pipeline"]


def _context_budget_from_frozen(qa: dict[str, Any]) -> ContextConfig:
    ac = qa.get("assembled_context") or {}
    counts = (ac.get("computed_results") or {}).get("counts") or {}
    included = len(ac.get("included_result_ids") or [])
    in_ctx = counts.get("result_id_in_context")
    max_ids = int(in_ctx or included or 40)
    return ContextConfig(max_result_ids_in_context=max_ids)


def replay_case(
    entry: dict[str, Any],
    *,
    mode: ReplayMode = "historical",
) -> dict[str, Any]:
    """Replay one saved pilot/QA case without paid calls.

    Parameters
    ----------
    mode:
        ``historical`` — validate/render using frozen assembled_context + registry.
        ``full_pipeline`` — reassemble from retrieval_result (reports truncation limits).
    """
    qa = entry.get("qa") or entry
    case_id = entry.get("case_id") or qa.get("case_id")
    rr_raw = qa.get("retrieval_result")
    gen_raw = qa.get("generation")
    orig_val = qa.get("validation") or {}
    orig_rendered = qa.get("rendered") or {}

    if mode == "historical":
        ac_raw = qa.get("assembled_context")
        reg_raw = qa.get("reference_registry")
        if ac_raw is None or reg_raw is None:
            return {
                "case_id": case_id,
                "mode": mode,
                "replayed": False,
                "reason": "missing_frozen_assembled_context_or_registry",
            }
        assembled = assembled_context_from_dict(ac_raw)
        registry = reference_registry_from_dict(reg_raw)
        truncated_input = retrieval_payload_has_truncated_ids(
            (rr_raw or {}).get("answer", {}).get("payload") if rr_raw else None
        )
        if gen_raw is None:
            return {
                "case_id": case_id,
                "mode": mode,
                "replayed": True,
                "generation_replayed": False,
                "retrieval_payload_truncated": truncated_input,
                "note": "historical_context_only_no_generation",
            }
        provider = coerce_provider_answer(gen_raw.get("raw") or gen_raw)
        generation = _generated_from_provider(provider, source="simulated")
        validation, rendered = validate_and_render(generation, assembled, registry)
        return {
            "case_id": case_id,
            "mode": mode,
            "replayed": True,
            "generation_replayed": True,
            "retrieval_payload_truncated": truncated_input,
            "validation_issues_match": sorted(validation.issues)
            == sorted(orig_val.get("issues") or []),
            "references_valid_match": validation.references_valid
            == orig_val.get("references_valid"),
            "fallback_match": validation.used_deterministic_fallback
            == orig_val.get("used_deterministic_fallback"),
            "rendered_presentation_match": rendered.presentation
            == orig_rendered.get("presentation"),
            "assembled_counts": (assembled.computed_results or {}).get("counts"),
            "replay_issues": list(validation.issues),
            "replay_fallback": validation.used_deterministic_fallback,
            "replay_presentation": rendered.presentation,
        }

    # full_pipeline
    if rr_raw is None:
        return {
            "case_id": case_id,
            "mode": mode,
            "replayed": False,
            "reason": "no_retrieval_result",
        }
    truncated = retrieval_payload_has_truncated_ids((rr_raw.get("answer") or {}).get("payload"))
    rr = retrieval_result_from_dict(rr_raw)
    cfg = _context_budget_from_frozen(qa)
    assembled, registry = assemble_from_retrieval(
        rr,
        question=entry.get("question") or qa.get("question"),
        strategy=entry.get("strategy") or qa.get("strategy"),
        context_config=cfg,
    )
    if gen_raw is None:
        return {
            "case_id": case_id,
            "mode": mode,
            "replayed": True,
            "generation_replayed": False,
            "retrieval_payload_truncated": truncated,
            "full_pipeline_complete": not truncated,
            "assembled_counts": (assembled.computed_results or {}).get("counts"),
            "limitation": (
                "retrieval_result_already_truncated; full_pipeline totals may not match "
                "historical assembled_context"
                if truncated
                else None
            ),
        }

    provider = coerce_provider_answer(gen_raw.get("raw") or gen_raw)
    generation = _generated_from_provider(provider, source="simulated")
    validation, rendered = validate_and_render(generation, assembled, registry)
    return {
        "case_id": case_id,
        "mode": mode,
        "replayed": True,
        "generation_replayed": True,
        "retrieval_payload_truncated": truncated,
        "full_pipeline_complete": not truncated,
        "validation_issues_match": sorted(validation.issues)
        == sorted(orig_val.get("issues") or []),
        "references_valid_match": validation.references_valid
        == orig_val.get("references_valid"),
        "fallback_match": validation.used_deterministic_fallback
        == orig_val.get("used_deterministic_fallback"),
        "rendered_presentation_match": rendered.presentation
        == orig_rendered.get("presentation"),
        "assembled_counts": (assembled.computed_results or {}).get("counts"),
        "replay_issues": list(validation.issues),
        "replay_fallback": validation.used_deterministic_fallback,
        "replay_presentation": rendered.presentation,
        "limitation": (
            "Historical retrieval_result payloads for some semantic cases were truncated "
            "by a prior assembly mutation; full_pipeline replay from those captures cannot "
            "recover omitted IDs and is not claimed equivalent to the original run."
            if truncated
            else None
        ),
    }
