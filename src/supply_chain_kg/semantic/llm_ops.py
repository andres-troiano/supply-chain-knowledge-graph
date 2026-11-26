"""Paid / simulated LLM helpers for interpretation and relevance selection (M5.3)."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger, estimate_tokens_from_text
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache, stable_json_dumps
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT, get_pricing
from supply_chain_kg.semantic.config import INTERPRET_PROMPT_ID, RELEVANCE_PROMPT_ID, SEMANTIC_COMPONENT_ID
from supply_chain_kg.semantic.interpret import (
    ProviderSemanticInterpretation,
    interpret_from_provider_payload,
)
from supply_chain_kg.semantic.models import (
    InterpretationMode,
    ScoredCandidate,
    SemanticInterpretation,
)
from supply_chain_kg.semantic.relevance import ProviderRelevanceSelection, apply_relevance_selection

INTERPRET_SYSTEM = """You interpret supply-chain knowledge-graph questions for Semantic GraphRAG.
Return only structured fields. Restrict structural_operation to implemented values:
semantic_entity_discovery, claim_retrieval, facility_production, direct_dependencies,
transitive_dependencies, exposed_pending_orders, exposed_customers, alternative_sources, fact_evidence.
Preserve user constraints; list unsupported constraints explicitly. Do not invent graph facts."""

RELEVANCE_SYSTEM = """You select relevant indexing-unit identities from a supplied candidate list for a supply-chain question.
Return only ids from the candidate list. You may mark multiple relevant or ambiguous units, or no_relevant_candidate.
Do not invent ids. Do not change canonical construction decisions. Relevance is not epistemic acceptance."""


def _cache_key(payload: dict[str, Any]) -> str:
    return hashlib.sha256(stable_json_dumps(payload).encode("utf-8")).hexdigest()


class SemanticLLMOps:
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
        self.inference = inference or LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT, max_output_tokens=1024)
        self.cache = cache or ExtractionCache()
        self.ledger = ledger or UsageLedger()
        self.limits = limits or BudgetLimits()
        self.allow_paid_api = allow_paid_api
        self.client = client

    @property
    def configuration_id(self) -> str:
        return f"{SEMANTIC_COMPONENT_ID}:{INTERPRET_PROMPT_ID}:{self.inference.model}"

    def _openai(self) -> Any:
        if self.client is not None:
            return self.client
        from openai import OpenAI

        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY missing")
        self.client = OpenAI(api_key=key)
        return self.client

    def interpret_question(self, question: str) -> tuple[SemanticInterpretation, dict[str, Any]]:
        key_payload = {
            "api": "responses.parse",
            "kind": "interpret",
            "model": self.inference.model,
            "prompt_id": INTERPRET_PROMPT_ID,
            "question": question,
        }
        key = _cache_key(key_payload)
        cached = self.cache.get(key)
        if cached and cached.payload.get("status") == "success":
            data = cached.payload["parsed"]
            interp = interpret_from_provider_payload(
                question, data, source=InterpretationMode.LLM
            )
            return interp, {"cache_status": "hit", "latency_ms": 0.0, "cost_usd": 0.0}

        if not self.allow_paid_api:
            raise RuntimeError("Paid interpretation requires allow_paid_api=True")

        pricing = get_pricing(self.inference.model)
        est_in = estimate_tokens_from_text(INTERPRET_SYSTEM + "\n" + question)
        est_cost = pricing.estimate_cost(input_tokens=est_in, output_tokens=400)
        ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
        if not ok:
            raise RuntimeError(f"interpretation budget blocked: {reason}")

        t0 = time.perf_counter()
        resp = self._openai().responses.parse(
            model=self.inference.model,
            input=[
                {"role": "system", "content": INTERPRET_SYSTEM},
                {"role": "user", "content": question},
            ],
            text_format=ProviderSemanticInterpretation,
            reasoning={"effort": self.inference.reasoning_effort},
            max_output_tokens=self.inference.max_output_tokens,
        )
        latency = (time.perf_counter() - t0) * 1000
        parsed = resp.output_parsed
        if parsed is None:
            raise RuntimeError("interpretation returned empty structured output")
        data = parsed.model_dump()
        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", None) or est_in)
        out_tok = int(getattr(usage, "output_tokens", None) or 0)
        cost = pricing.estimate_cost(input_tokens=in_tok, output_tokens=out_tok)
        self.ledger.record(
            document_id=f"interpret:{hashlib.sha256(question.encode()).hexdigest()[:12]}",
            configuration_id=self.configuration_id,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=0,
            estimated_cost_usd=cost,
            uncertain=False,
            status="success",
            metadata={"kind": "interpret"},
        )
        self.ledger.save()
        self.cache.put(
            key,
            {"status": "success", "parsed": data, "model": self.inference.model},
            overwrite=True,
        )
        interp = interpret_from_provider_payload(question, data, source=InterpretationMode.LLM)
        return interp, {
            "cache_status": "miss_paid",
            "latency_ms": round(latency, 3),
            "cost_usd": cost,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
        }

    def select_relevance(
        self,
        *,
        question: str,
        semantic_subquery: str,
        candidates_by_collection: dict[str, list[ScoredCandidate]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        # Compact candidate cards (ids + short text)
        cards = []
        for coll, items in candidates_by_collection.items():
            for c in items:
                cards.append(
                    {
                        "unit_id": c.unit_id,
                        "collection": coll,
                        "rank": c.rank,
                        "score": round(c.score, 6),
                        "text": c.embedding_text[:400],
                    }
                )
        user = json.dumps(
            {
                "question": question,
                "semantic_subquery": semantic_subquery,
                "candidates": cards,
            },
            ensure_ascii=False,
        )
        key_payload = {
            "api": "responses.parse",
            "kind": "relevance",
            "model": self.inference.model,
            "prompt_id": RELEVANCE_PROMPT_ID,
            "user": user,
        }
        key = _cache_key(key_payload)
        cached = self.cache.get(key)
        if cached and cached.payload.get("status") == "success":
            data = cached.payload["parsed"]
            out = apply_relevance_selection(candidates_by_collection, payload=data)
            return out, {"cache_status": "hit", "latency_ms": 0.0, "cost_usd": 0.0}

        if not self.allow_paid_api:
            raise RuntimeError("Paid relevance selection requires allow_paid_api=True")

        pricing = get_pricing(self.inference.model)
        est_in = estimate_tokens_from_text(RELEVANCE_SYSTEM + "\n" + user)
        est_cost = pricing.estimate_cost(input_tokens=est_in, output_tokens=400)
        ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
        if not ok:
            raise RuntimeError(f"relevance budget blocked: {reason}")

        t0 = time.perf_counter()
        resp = self._openai().responses.parse(
            model=self.inference.model,
            input=[
                {"role": "system", "content": RELEVANCE_SYSTEM},
                {"role": "user", "content": user},
            ],
            text_format=ProviderRelevanceSelection,
            reasoning={"effort": self.inference.reasoning_effort},
            max_output_tokens=self.inference.max_output_tokens,
        )
        latency = (time.perf_counter() - t0) * 1000
        parsed = resp.output_parsed
        if parsed is None:
            raise RuntimeError("relevance returned empty structured output")
        data = parsed.model_dump()
        usage = getattr(resp, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", None) or est_in)
        out_tok = int(getattr(usage, "output_tokens", None) or 0)
        cost = pricing.estimate_cost(input_tokens=in_tok, output_tokens=out_tok)
        self.ledger.record(
            document_id=f"relevance:{hashlib.sha256(user.encode()).hexdigest()[:12]}",
            configuration_id=f"{SEMANTIC_COMPONENT_ID}:{RELEVANCE_PROMPT_ID}:{self.inference.model}",
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=0,
            estimated_cost_usd=cost,
            uncertain=False,
            status="success",
            metadata={"kind": "relevance", "n_candidates": len(cards)},
        )
        self.ledger.save()
        self.cache.put(
            key,
            {"status": "success", "parsed": data, "model": self.inference.model},
            overwrite=True,
        )
        out = apply_relevance_selection(candidates_by_collection, payload=data)
        return out, {
            "cache_status": "miss_paid",
            "latency_ms": round(latency, 3),
            "cost_usd": cost,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "raw": data,
        }
