"""LLM Cypher generation with cache, ledger, and simulated/offline modes (M5.2)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable

from supply_chain_kg.knowledge_extraction.budget import estimate_request_cost, estimate_tokens_from_text
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache, cache_key_material
from supply_chain_kg.text_to_cypher.config import (
    PROVIDER_SCHEMA_VERSION,
    TextToCypherConfig,
)
from supply_chain_kg.text_to_cypher.models import (
    EntityCandidate,
    GenerationAttempt,
    GenerationStatus,
    KnownEntity,
    ProviderCypherGeneration,
)
from supply_chain_kg.text_to_cypher.prompt import build_prompt_bundle, prompt_material_hash
from supply_chain_kg.text_to_cypher.schema import SCHEMA_VERSION


def provider_schema_hash() -> str:
    schema = ProviderCypherGeneration.model_json_schema()
    blob = json.dumps(schema, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


SimulatedResponder = Callable[[str, dict[str, Any]], ProviderCypherGeneration | dict[str, Any]]


@dataclass
class CypherGenerator:
    """Structured Cypher generation. Paid calls require explicit authorization."""

    config: TextToCypherConfig = field(default_factory=TextToCypherConfig)
    simulated_responder: SimulatedResponder | None = None

    def generate(
        self,
        question: str,
        *,
        known_entities: list[KnownEntity] | None = None,
        candidates: list[EntityCandidate] | None = None,
        repair_feedback: str | None = None,
        attempt_index: int = 0,
        repair_of_attempt: int | None = None,
        max_variable_length_depth: int = 17,
    ) -> GenerationAttempt:
        cfg = self.config
        bundle = build_prompt_bundle(
            question,
            known_entities=known_entities,
            candidates=candidates,
            repair_feedback=repair_feedback,
            max_variable_length_depth=max_variable_length_depth,
        )
        messages = bundle["messages"]
        inference_config = {
            "reasoning_effort": cfg.inference.reasoning_effort,
            "max_output_tokens": cfg.inference.max_output_tokens,
        }
        provider_config = {
            "api": "responses.parse",
            "schema_version": PROVIDER_SCHEMA_VERSION,
            "structured_output": True,
            "graph_schema_version": SCHEMA_VERSION,
        }
        key = cache_key_material(
            document_text=question,
            document_metadata={
                "known_entities": [k.__dict__ for k in (known_entities or [])],
                "candidate_ids": [c.entity_id for c in (candidates or [])],
                "repair_feedback": repair_feedback or "",
                "attempt_index": attempt_index,
            },
            model=cfg.inference.model,
            prompt_hash=prompt_material_hash(cfg.prompt_configuration_id),
            demos_hash=None,
            schema_hash=provider_schema_hash(),
            inference_config=inference_config,
            provider_config=provider_config,
            sample_id=cfg.sample_id,
        )

        # Simulated offline path (default for M5.2 implementation stage)
        if cfg.mode == "simulated" or self.simulated_responder is not None:
            if self.simulated_responder is None:
                raise RuntimeError(
                    "simulated mode requires simulated_responder; paid LLM calls are not authorized"
                )
            raw = self.simulated_responder(question, {"repair_feedback": repair_feedback, "bundle": bundle})
            parsed = (
                raw
                if isinstance(raw, ProviderCypherGeneration)
                else coerce_provider_generation(raw)
            )
            return self._attempt_from_parsed(
                parsed,
                attempt_index=attempt_index,
                repair_of_attempt=repair_of_attempt,
                cache_status="simulated",
            )

        cache: ExtractionCache = cfg.cache
        hit = cache.get(key)
        if hit is not None and hit.status in {"success", "refusal", "invalid"}:
            payload = hit.payload
            parsed = coerce_provider_generation(payload.get("parsed") or payload)
            return self._attempt_from_parsed(
                parsed,
                attempt_index=attempt_index,
                repair_of_attempt=repair_of_attempt,
                cache_status="hit",
            )

        if cfg.mode in {"cached_only", "offline_replay", "dry_run"} or not cfg.allow_paid_api:
            return GenerationAttempt(
                attempt_index=attempt_index,
                status=GenerationStatus.UNSUPPORTED.value,
                cypher=None,
                parameters={},
                abstention_reason="cache_miss_paid_disabled",
                cache_status="miss_blocked",
                repair_of_attempt=repair_of_attempt,
                error="Paid Text-to-Cypher generation is not authorized in this mode.",
            )

        # Paid path — not executed during offline M5.2 implementation
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            return GenerationAttempt(
                attempt_index=attempt_index,
                status=GenerationStatus.UNSUPPORTED.value,
                cypher=None,
                parameters={},
                error="OPENAI_API_KEY missing",
                cache_status="miss",
                repair_of_attempt=repair_of_attempt,
            )

        est_in = estimate_tokens_from_text(messages[0]["content"] + messages[1]["content"])
        est_cost = estimate_request_cost(
            input_tokens=est_in,
            max_output_tokens=cfg.inference.max_output_tokens,
            model=cfg.inference.model,
        )
        ok, reason = cfg.ledger.can_afford(estimated_cost_usd=est_cost, limits=cfg.limits)
        if not ok:
            return GenerationAttempt(
                attempt_index=attempt_index,
                status=GenerationStatus.UNSUPPORTED.value,
                cypher=None,
                parameters={},
                error=f"budget_blocked:{reason}",
                cache_status="miss",
                repair_of_attempt=repair_of_attempt,
            )

        client = cfg.client
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)

        response = client.responses.parse(
            model=cfg.inference.model,
            input=messages,
            text_format=ProviderCypherGeneration,
            max_output_tokens=cfg.inference.max_output_tokens,
            reasoning={"effort": cfg.inference.reasoning_effort},
        )
        parsed = response.output_parsed
        if parsed is None:
            return GenerationAttempt(
                attempt_index=attempt_index,
                status=GenerationStatus.UNSUPPORTED.value,
                cypher=None,
                parameters={},
                error="empty_structured_output",
                cache_status="miss",
                repair_of_attempt=repair_of_attempt,
            )
        usage = getattr(response, "usage", None)
        in_tok = getattr(usage, "input_tokens", None) if usage else None
        out_tok = getattr(usage, "output_tokens", None) if usage else None
        cached_in = None
        if usage and getattr(usage, "input_tokens_details", None):
            cached_in = getattr(usage.input_tokens_details, "cached_tokens", None)
        cost = estimate_request_cost(
            input_tokens=in_tok or est_in,
            max_output_tokens=out_tok or cfg.inference.max_output_tokens,
            model=cfg.inference.model,
        )
        cfg.ledger.record(
            document_id=f"t2c:{hashlib.sha256(question.encode()).hexdigest()[:16]}",
            configuration_id=cfg.configuration_id,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=cached_in,
            estimated_cost_usd=cost,
            status="success",
            metadata={"attempt_index": attempt_index, "repair": repair_of_attempt is not None},
        )
        cache.put(
            key,
            {
                "status": "success",
                "parsed": parsed.model_dump(),
                "configuration_id": cfg.configuration_id,
            },
        )
        return self._attempt_from_parsed(
            parsed,
            attempt_index=attempt_index,
            repair_of_attempt=repair_of_attempt,
            cache_status="miss_paid",
        )

    def _attempt_from_parsed(
        self,
        parsed: ProviderCypherGeneration,
        *,
        attempt_index: int,
        repair_of_attempt: int | None,
        cache_status: str,
    ) -> GenerationAttempt:
        return GenerationAttempt(
            attempt_index=attempt_index,
            status=parsed.status,
            cypher=parsed.cypher,
            parameters=parsed.parameters_dict(),
            expected_result_type=parsed.expected_result_type,
            selected_entity_ids=list(parsed.selected_entity_ids or []),
            assumptions=list(parsed.assumptions or []),
            abstention_reason=parsed.abstention_reason,
            unresolved_mentions=list(parsed.unresolved_mentions or []),
            raw=parsed.model_dump(),
            cache_status=cache_status,
            repair_of_attempt=repair_of_attempt,
        )


def coerce_provider_generation(raw: Any) -> ProviderCypherGeneration:
    """Accept strict provider objects or legacy dicts with map-shaped parameters."""
    if isinstance(raw, ProviderCypherGeneration):
        return raw
    if not isinstance(raw, dict):
        return ProviderCypherGeneration.model_validate(raw)
    data = dict(raw)
    params = data.get("parameters", [])
    if isinstance(params, dict):
        converted = []
        for name, value in params.items():
            if value is None:
                converted.append({"name": name, "value_type": "null"})
            elif isinstance(value, bool):
                converted.append({"name": name, "value_type": "bool", "bool_value": value})
            elif isinstance(value, int) and not isinstance(value, bool):
                converted.append({"name": name, "value_type": "int", "int_value": value})
            elif isinstance(value, float):
                converted.append({"name": name, "value_type": "float", "float_value": value})
            else:
                converted.append(
                    {"name": name, "value_type": "string", "string_value": str(value)}
                )
        data["parameters"] = converted
    data.setdefault("parameters", [])
    data.setdefault("selected_entity_ids", [])
    data.setdefault("assumptions", [])
    data.setdefault("unresolved_mentions", [])
    data.setdefault("notes", [])
    data.setdefault("expected_result_type", "records")
    return ProviderCypherGeneration.model_validate(data)
