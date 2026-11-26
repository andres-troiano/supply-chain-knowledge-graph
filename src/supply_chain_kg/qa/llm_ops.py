"""Paid / cached LLM helpers for M5.4 operation selection and answer generation."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

from supply_chain_kg.knowledge_extraction.budget import (
    BudgetLimits,
    UsageLedger,
    estimate_tokens_from_text,
)
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache, stable_json_dumps
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT, get_pricing
from supply_chain_kg.qa.config import (
    ANSWER_GENERATION_PROMPT_VERSION,
    DEFAULT_QA_CACHE,
    DEFAULT_QA_LEDGER,
    OPERATION_SELECTION_PROMPT_VERSION,
)
from supply_chain_kg.qa.generate import (
    ProviderGeneratedAnswer,
    coerce_provider_answer,
    echo_fields_to_dict,
)
from supply_chain_kg.qa.models import AssembledContext, GeneratedAnswer, ReferenceRegistry, AnswerStatus
from supply_chain_kg.qa.prompts import GROUNDING_RULES, answer_generation_prompt_bundle
from supply_chain_kg.qa.structured import (
    ProviderOperationSelection,
    coerce_provider_selection,
    operation_selection_prompt_bundle,
)

OP_SELECT_SYSTEM = """You select exactly one allowlisted M5.1 structured retrieval operation for a supply-chain question, or abstain.
Use only operations from the provided catalog. Do not invent operation names.
Do not compose multiple operations. Map entities to candidate canonical ids when unambiguous.
If the question requires unsupported multi-operation composition or unsupported constraints, abstain with the matching status.
Assumptions are unverified metadata only. Return structured fields only."""

ANSWER_SYSTEM = """You generate grounded answers for a supply-chain knowledge-graph QA system.
""" + "\n".join(f"- {r}" for r in GROUNDING_RULES) + """
Return structured fields only. Cite only reference IDs from the provided registry.
computed_field_echo must repeat authoritative counts/values from assembled_context.computed_results.counts as strings."""


def _cache_key(payload: dict[str, Any]) -> str:
    return hashlib.sha256(stable_json_dumps(payload).encode("utf-8")).hexdigest()


class QALLMOps:
    """Shared paid LLM client for structured op-selection and answer generation."""

    def __init__(
        self,
        *,
        inference: LLMInferenceConfig | None = None,
        cache: ExtractionCache | None = None,
        ledger: UsageLedger | None = None,
        limits: BudgetLimits | None = None,
        allow_paid_api: bool = False,
        client: Any | None = None,
    ) -> None:
        self.inference = inference or LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=1200
        )
        self.cache = cache or ExtractionCache(DEFAULT_QA_CACHE)
        self.ledger = ledger or UsageLedger.load(DEFAULT_QA_LEDGER)
        self.limits = limits or BudgetLimits(max_cumulative_usd=2.0, max_paid_requests=80)
        self.allow_paid_api = allow_paid_api
        self.client = client

    def _openai(self) -> Any:
        if self.client is not None:
            return self.client
        from openai import OpenAI

        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY missing")
        self.client = OpenAI(api_key=key)
        return self.client

    def select_operation(
        self,
        question: str,
        *,
        candidates: list[dict[str, Any]],
        known_entities: list[dict[str, Any]] | None = None,
    ) -> tuple[ProviderOperationSelection, dict[str, Any]]:
        bundle = operation_selection_prompt_bundle(
            question, candidates=candidates, known_entities=known_entities
        )
        user = json.dumps(bundle, ensure_ascii=False)
        key_payload = {
            "api": "responses.parse",
            "kind": "op_select",
            "model": self.inference.model,
            "prompt_version": OPERATION_SELECTION_PROMPT_VERSION,
            "user": user,
        }
        key = _cache_key(key_payload)
        cached = self.cache.get(key)
        if cached and cached.payload.get("status") == "success":
            parsed = coerce_provider_selection(cached.payload["parsed"])
            return parsed, {"cache_status": "hit", "latency_ms": 0.0, "cost_usd": 0.0, "kind": "op_select"}

        if not self.allow_paid_api:
            raise RuntimeError("Paid operation selection requires allow_paid_api=True")

        pricing = get_pricing(self.inference.model)
        est_in = estimate_tokens_from_text(OP_SELECT_SYSTEM + "\n" + user)
        est_cost = pricing.estimate_cost(input_tokens=est_in, output_tokens=400)
        ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
        if not ok:
            raise RuntimeError(f"op_select budget blocked: {reason}")

        t0 = time.perf_counter()
        resp = self._openai().responses.parse(
            model=self.inference.model,
            input=[
                {"role": "system", "content": OP_SELECT_SYSTEM},
                {"role": "user", "content": user},
            ],
            text_format=ProviderOperationSelection,
            reasoning={"effort": self.inference.reasoning_effort},
            max_output_tokens=min(self.inference.max_output_tokens, 800),
        )
        latency = (time.perf_counter() - t0) * 1000
        parsed_obj = resp.output_parsed
        if parsed_obj is None:
            raise RuntimeError("operation selection returned empty structured output")
        data = parsed_obj.model_dump()
        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", None) or est_in)
        out_tok = int(getattr(usage, "output_tokens", None) or 0)
        cost = pricing.estimate_cost(input_tokens=in_tok, output_tokens=out_tok)
        self.ledger.record(
            document_id=f"op_select:{hashlib.sha256(question.encode()).hexdigest()[:12]}",
            configuration_id=f"QA1:{OPERATION_SELECTION_PROMPT_VERSION}:{self.inference.model}",
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=0,
            estimated_cost_usd=cost,
            uncertain=False,
            status="success",
            metadata={"kind": "op_select", "prompt_version": OPERATION_SELECTION_PROMPT_VERSION},
        )
        self.ledger.save()
        self.cache.put(key, {"status": "success", "parsed": data, "model": self.inference.model}, overwrite=True)
        return coerce_provider_selection(data), {
            "cache_status": "miss_paid",
            "latency_ms": round(latency, 3),
            "cost_usd": cost,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "kind": "op_select",
            "raw": data,
        }

    def generate_answer(
        self,
        question: str,
        assembled: AssembledContext,
        registry: ReferenceRegistry,
    ) -> tuple[GeneratedAnswer, dict[str, Any]]:
        prompt = answer_generation_prompt_bundle(question, assembled, registry)
        # Compact for model: drop huge diagnostics from assembled copy already in prompt
        user = json.dumps(prompt, ensure_ascii=False)
        key_payload = {
            "api": "responses.parse",
            "kind": "answer_gen",
            "model": self.inference.model,
            "prompt_version": ANSWER_GENERATION_PROMPT_VERSION,
            "user": user,
        }
        key = _cache_key(key_payload)
        cached = self.cache.get(key)
        if cached and cached.payload.get("status") == "success":
            provider = coerce_provider_answer(cached.payload["parsed"])
            gen = _generated_from_provider(provider, source="llm")
            return gen, {"cache_status": "hit", "latency_ms": 0.0, "cost_usd": 0.0, "kind": "answer_gen"}

        if not self.allow_paid_api:
            raise RuntimeError("Paid answer generation requires allow_paid_api=True")

        pricing = get_pricing(self.inference.model)
        est_in = estimate_tokens_from_text(ANSWER_SYSTEM + "\n" + user)
        est_cost = pricing.estimate_cost(input_tokens=est_in, output_tokens=600)
        ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
        if not ok:
            raise RuntimeError(f"answer_gen budget blocked: {reason}")

        t0 = time.perf_counter()
        resp = self._openai().responses.parse(
            model=self.inference.model,
            input=[
                {"role": "system", "content": ANSWER_SYSTEM},
                {"role": "user", "content": user},
            ],
            text_format=ProviderGeneratedAnswer,
            reasoning={"effort": self.inference.reasoning_effort},
            max_output_tokens=self.inference.max_output_tokens,
        )
        latency = (time.perf_counter() - t0) * 1000
        parsed_obj = resp.output_parsed
        if parsed_obj is None:
            raise RuntimeError("answer generation returned empty structured output")
        data = parsed_obj.model_dump()
        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", None) or est_in)
        out_tok = int(getattr(usage, "output_tokens", None) or 0)
        cost = pricing.estimate_cost(input_tokens=in_tok, output_tokens=out_tok)
        self.ledger.record(
            document_id=f"answer:{hashlib.sha256(question.encode()).hexdigest()[:12]}",
            configuration_id=f"QA1:{ANSWER_GENERATION_PROMPT_VERSION}:{self.inference.model}",
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=0,
            estimated_cost_usd=cost,
            uncertain=False,
            status="success",
            metadata={"kind": "answer_gen", "prompt_version": ANSWER_GENERATION_PROMPT_VERSION},
        )
        self.ledger.save()
        self.cache.put(key, {"status": "success", "parsed": data, "model": self.inference.model}, overwrite=True)
        provider = coerce_provider_answer(data)
        gen = _generated_from_provider(provider, source="llm")
        return gen, {
            "cache_status": "miss_paid",
            "latency_ms": round(latency, 3),
            "cost_usd": cost,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "kind": "answer_gen",
            "raw": data,
            "estimated_prompt_chars": len(user),
        }


def _generated_from_provider(provider: ProviderGeneratedAnswer, *, source: str) -> GeneratedAnswer:
    return GeneratedAnswer(
        status=AnswerStatus(provider.status),
        answer=provider.answer,
        references=list(provider.references or []),
        explanation=provider.explanation,
        explanation_references=list(provider.explanation_references or []),
        limitations=list(provider.limitations or []),
        computed_field_echo=echo_fields_to_dict(provider.computed_field_echo),
        raw=provider.model_dump(),
        source=source,  # type: ignore[arg-type]
        prompt_version=ANSWER_GENERATION_PROMPT_VERSION,
    )
