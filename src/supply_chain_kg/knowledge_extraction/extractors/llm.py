"""X2 — OpenAI Responses API structured extraction with cache and budget controls."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from supply_chain_kg.knowledge_extraction.budget import (
    BudgetLimits,
    UsageLedger,
    estimate_request_cost,
    estimate_tokens_from_text,
)
from supply_chain_kg.knowledge_extraction.cache import (
    ExtractionCache,
    cache_key_material,
)
from supply_chain_kg.knowledge_extraction.corpus import document_input_view
from supply_chain_kg.knowledge_extraction.grounding import ground_raw_extraction
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import Document
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_MODEL_SNAPSHOT,
    get_pricing,
)
from supply_chain_kg.knowledge_extraction.prompts.catalog import (
    PROMPT_L1_ZERO_SHOT,
    get_prompt_configuration,
    prompt_material_hash,
)
from supply_chain_kg.knowledge_extraction.prompts.demos import demos_content_hash, load_l2_demos
from supply_chain_kg.knowledge_extraction.provider_schema import (
    PROVIDER_SCHEMA_VERSION,
    ProviderExtraction,
    provider_schema_hash,
    provider_to_raw,
)

LLM_EXTRACTOR_ID = "X2"
DEFAULT_REASONING_EFFORT = "none"
ExecutionMode = Literal["dry_run", "cached_only", "offline_replay", "paid"]


@dataclass
class LLMInferenceConfig:
    model: str = DEFAULT_MODEL_SNAPSHOT
    reasoning_effort: str = DEFAULT_REASONING_EFFORT
    max_output_tokens: int = 4096
    # Explicitly avoid unsupported sampling params for this model family.


@dataclass
class LLMExtractor:
    """Official OpenAI SDK extractor. Paid calls require allow_paid_api=True."""

    prompt_configuration_id: str = PROMPT_L1_ZERO_SHOT
    inference: LLMInferenceConfig = field(default_factory=LLMInferenceConfig)
    cache: ExtractionCache = field(default_factory=ExtractionCache)
    ledger: UsageLedger = field(default_factory=UsageLedger.load)
    limits: BudgetLimits = field(default_factory=BudgetLimits)
    allow_paid_api: bool = False
    mode: ExecutionMode = "cached_only"
    sample_id: str = "0"
    max_retries: int | None = None
    client: Any | None = None  # injectable for tests
    api_key_env: str = "OPENAI_API_KEY"

    extractor_id: str = LLM_EXTRACTOR_ID

    @property
    def configuration_id(self) -> str:
        return f"{self.extractor_id}:{self.prompt_configuration_id}:{self.inference.model}"

    def extract(self, document: Document) -> ExtractionResult:
        started = time.perf_counter()
        prompt_cfg = get_prompt_configuration(self.prompt_configuration_id)
        demos = load_l2_demos() if prompt_cfg.kind == "few_shot" else []
        demos_hash = demos_content_hash(demos) if demos else None
        prompt_hash = prompt_material_hash(self.prompt_configuration_id)
        schema_hash = provider_schema_hash()
        meta = document_input_view(document)
        # Cache identity excludes nothing that affects output; uses full text + visible metadata
        inference_config = {
            "reasoning_effort": self.inference.reasoning_effort,
            "max_output_tokens": self.inference.max_output_tokens,
        }
        provider_config = {
            "api": "responses.parse",
            "schema_version": PROVIDER_SCHEMA_VERSION,
            "structured_output": True,
        }
        key = cache_key_material(
            document_text=document.text,
            document_metadata={
                k: meta[k]
                for k in (
                    "document_id",
                    "document_type",
                    "title",
                    "publication_date",
                    "source_name",
                    "language",
                    "content_hash",
                )
            },
            model=self.inference.model,
            prompt_hash=prompt_hash,
            demos_hash=demos_hash,
            schema_hash=schema_hash,
            inference_config=inference_config,
            provider_config=provider_config,
            sample_id=self.sample_id,
        )

        cached = self.cache.get(key)
        if cached is not None and cached.status in {"success", "refusal", "invalid"}:
            return self._result_from_cache(document, cached.payload, cache_status="hit", key=key)

        if self.mode in {"cached_only", "offline_replay", "dry_run"} or not self.allow_paid_api:
            code = "cache_miss_paid_disabled" if not self.allow_paid_api else f"{self.mode}_cache_miss"
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="operational_failure",
                operational_error=(
                    f"No cache entry for key {key[:16]}… and paid execution is not authorized "
                    f"(mode={self.mode}, allow_paid_api={self.allow_paid_api})."
                ),
                operational_error_code=code,
                metadata={
                    "cache_key": key,
                    "cache_status": "miss",
                    "prompt_hash": prompt_hash,
                    "schema_hash": schema_hash,
                    "estimated_preflight": self.preflight_estimate(document),
                },
            )

        api_key = os.environ.get(self.api_key_env)
        if not api_key:
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="operational_failure",
                operational_error=f"Missing credentials in environment variable {self.api_key_env}",
                operational_error_code="missing_credentials",
                metadata={"cache_key": key},
            )

        messages = prompt_cfg.build_input_messages(
            document_type=document.document_type.value,
            title=document.title,
            publication_date=document.publication_date.isoformat(),
            source_name=document.source_name,
            text=document.text,
            demos=demos,
        )
        est_input = estimate_tokens_from_text(
            "\n".join(m["content"] for m in messages)
        )
        est_cost = estimate_request_cost(
            input_tokens=est_input,
            max_output_tokens=self.limits.max_output_tokens,
            model=self.inference.model,
        )
        ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
        if not ok:
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="operational_failure",
                operational_error=f"Budget gate blocked request: {reason}",
                operational_error_code="budget_exhausted",
                metadata={"estimated_cost_usd": est_cost, "cache_key": key},
            )

        client = self.client or self._make_client(api_key)
        retries = self.max_retries if self.max_retries is not None else self.limits.max_retries
        # Disable SDK automatic retries to avoid hidden additional requests.
        try:
            if hasattr(client, "max_retries"):
                client.max_retries = 0
        except Exception:  # noqa: BLE001
            pass

        attempt = 0
        last_error: Exception | None = None
        while attempt <= retries:
            attempt += 1
            api_started = time.perf_counter()
            try:
                response = client.responses.parse(
                    model=self.inference.model,
                    input=messages,
                    text_format=ProviderExtraction,
                    max_output_tokens=self.inference.max_output_tokens,
                    reasoning={"effort": self.inference.reasoning_effort},
                )
                api_latency = time.perf_counter() - api_started
                return self._handle_success(
                    document=document,
                    response=response,
                    cache_key=key,
                    prompt_hash=prompt_hash,
                    schema_hash=schema_hash,
                    demos_hash=demos_hash,
                    api_latency=api_latency,
                    retry_count=attempt - 1,
                    total_latency=time.perf_counter() - started,
                    estimated_preflight_cost=est_cost,
                )
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                code = _classify_error(exc)
                uncertain = code in {
                    "timeout",
                    "server_error",
                    "rate_limit",
                    "unknown",
                }
                # Conservatively account possible spend when usage unknown.
                # Client/schema 400s are not billed as completions.
                charged = est_cost if uncertain else 0.0
                if code in {"rate_limit", "timeout", "server_error"} and attempt <= retries:
                    self.ledger.record(
                        document_id=document.document_id,
                        configuration_id=self.configuration_id,
                        input_tokens=None,
                        output_tokens=None,
                        cached_input_tokens=None,
                        estimated_cost_usd=charged,
                        uncertain=uncertain,
                        status=f"retryable_{code}",
                        metadata={"attempt": attempt, "error": _redact(str(exc))},
                    )
                    continue
                self.ledger.record(
                    document_id=document.document_id,
                    configuration_id=self.configuration_id,
                    input_tokens=None,
                    output_tokens=None,
                    cached_input_tokens=None,
                    estimated_cost_usd=charged,
                    uncertain=uncertain,
                    status=code,
                    metadata={"attempt": attempt, "error": _redact(str(exc))},
                )
                payload = {
                    "status": code,
                    "document_id": document.document_id,
                    "configuration_id": self.configuration_id,
                    "model_requested": self.inference.model,
                    "prompt_hash": prompt_hash,
                    "schema_hash": schema_hash,
                    "error": _redact(str(exc)),
                    "error_code": code,
                }
                self.cache.put(key, payload, overwrite=False)
                return ExtractionResult(
                    document_id=document.document_id,
                    extractor_id=self.extractor_id,
                    configuration_id=self.configuration_id,
                    availability="operational_failure",
                    operational_error=_redact(str(exc)),
                    operational_error_code=code,
                    metadata={"cache_key": key, "retry_count": attempt - 1},
                )

        return ExtractionResult(
            document_id=document.document_id,
            extractor_id=self.extractor_id,
            configuration_id=self.configuration_id,
            availability="operational_failure",
            operational_error=_redact(str(last_error)),
            operational_error_code="exhausted_retries",
            metadata={"cache_key": key},
        )

    def preflight_estimate(self, document: Document) -> dict[str, Any]:
        prompt_cfg = get_prompt_configuration(self.prompt_configuration_id)
        demos = load_l2_demos() if prompt_cfg.kind == "few_shot" else []
        messages = prompt_cfg.build_input_messages(
            document_type=document.document_type.value,
            title=document.title,
            publication_date=document.publication_date.isoformat(),
            source_name=document.source_name,
            text=document.text,
            demos=demos,
        )
        est_input = estimate_tokens_from_text("\n".join(m["content"] for m in messages))
        est_cost = estimate_request_cost(
            input_tokens=est_input,
            max_output_tokens=self.limits.max_output_tokens,
            model=self.inference.model,
        )
        pricing = get_pricing(self.inference.model)
        return {
            "model": self.inference.model,
            "reasoning_effort": self.inference.reasoning_effort,
            "estimated_input_tokens": est_input,
            "max_output_tokens": self.limits.max_output_tokens,
            "estimated_max_cost_usd": est_cost,
            "pricing_version": pricing.version,
            "pricing_source": pricing.source,
            "remaining_budget_usd": self.ledger.remaining_usd(self.limits),
            "paid_requests_so_far": self.ledger.paid_requests,
        }

    def _handle_success(
        self,
        *,
        document: Document,
        response: Any,
        cache_key: str,
        prompt_hash: str,
        schema_hash: str,
        demos_hash: str | None,
        api_latency: float,
        retry_count: int,
        total_latency: float,
        estimated_preflight_cost: float,
    ) -> ExtractionResult:
        usage = getattr(response, "usage", None)
        input_tokens = getattr(usage, "input_tokens", None) if usage else None
        output_tokens = getattr(usage, "output_tokens", None) if usage else None
        cached_input_tokens = None
        if usage is not None:
            details = getattr(usage, "input_tokens_details", None)
            cached_input_tokens = getattr(details, "cached_tokens", None) if details else None
        # Reasoning tokens may be included in output_tokens; do not double-count.
        reasoning_tokens = None
        if usage is not None:
            out_details = getattr(usage, "output_tokens_details", None)
            reasoning_tokens = getattr(out_details, "reasoning_tokens", None) if out_details else None

        pricing = get_pricing(self.inference.model)
        if input_tokens is None or output_tokens is None:
            estimated_cost = estimated_preflight_cost
            uncertain = True
        else:
            estimated_cost = pricing.estimate_cost(
                input_tokens=int(input_tokens),
                output_tokens=int(output_tokens),
                cached_input_tokens=int(cached_input_tokens or 0),
            )
            uncertain = False

        self.ledger.record(
            document_id=document.document_id,
            configuration_id=self.configuration_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated_cost_usd=estimated_cost,
            uncertain=uncertain,
            status="success",
            metadata={"model_returned": getattr(response, "model", None)},
        )

        status = getattr(response, "status", None)
        parsed = getattr(response, "output_parsed", None)
        refusal = None
        # Detect refusal-like incomplete outputs
        if parsed is None:
            refusal = getattr(response, "output_text", None) or "unparsed_response"
            payload = {
                "status": "refusal_or_unparsed",
                "document_id": document.document_id,
                "configuration_id": self.configuration_id,
                "model_requested": self.inference.model,
                "model_returned": getattr(response, "model", None),
                "prompt_hash": prompt_hash,
                "schema_hash": schema_hash,
                "demos_hash": demos_hash,
                "raw_response_text": _redact(str(refusal))[:5000],
                "usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cached_input_tokens": cached_input_tokens,
                    "reasoning_tokens": reasoning_tokens,
                },
                "api_latency_sec": api_latency,
                "estimated_cost_usd": estimated_cost,
            }
            self.cache.put(cache_key, payload, overwrite=False)
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="parse_failure",
                operational_error="Model returned no structured output_parsed payload",
                operational_error_code="unparsed_or_refusal",
                metadata={"cache_key": cache_key, "response_status": status},
            )

        try:
            raw = provider_to_raw(parsed, document_id=document.document_id)
        except Exception as exc:  # noqa: BLE001
            payload = {
                "status": "invalid",
                "document_id": document.document_id,
                "error": _redact(str(exc)),
                "parsed": parsed.model_dump(mode="json"),
                "prompt_hash": prompt_hash,
                "schema_hash": schema_hash,
                "usage": {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                },
                "estimated_cost_usd": estimated_cost,
            }
            self.cache.put(cache_key, payload, overwrite=False)
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="parse_failure",
                operational_error=_redact(str(exc)),
                operational_error_code="schema_conversion_failure",
                metadata={"cache_key": cache_key},
            )

        norm_started = time.perf_counter()
        grounded = ground_raw_extraction(document, raw)
        norm_latency = time.perf_counter() - norm_started

        payload = {
            "status": "success",
            "document_id": document.document_id,
            "content_hash": document.content_hash,
            "configuration_id": self.configuration_id,
            "model_requested": self.inference.model,
            "model_returned": getattr(response, "model", None),
            "prompt_hash": prompt_hash,
            "schema_hash": schema_hash,
            "demos_hash": demos_hash,
            "inference_config": {
                "reasoning_effort": self.inference.reasoning_effort,
                "max_output_tokens": self.inference.max_output_tokens,
            },
            "parsed_raw_extraction": raw.model_dump(mode="json"),
            "grounded_extraction": {
                "status": grounded.status,
                "mentions": [m.model_dump(mode="json") for m in grounded.mentions],
                "events": [e.model_dump(mode="json") for e in grounded.events],
                "assertions": [a.model_dump(mode="json") for a in grounded.assertions],
                "rejected": [r.__dict__ for r in grounded.rejected],
                "ambiguities": [a.__dict__ for a in grounded.ambiguities],
            },
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_input_tokens": cached_input_tokens,
                "reasoning_tokens": reasoning_tokens,
            },
            "api_latency_sec": api_latency,
            "normalization_latency_sec": norm_latency,
            "total_latency_sec": total_latency,
            "retry_count": retry_count,
            "estimated_cost_usd": estimated_cost,
            "cost_uncertain": uncertain,
        }
        self.cache.put(cache_key, payload, overwrite=False)
        availability = "empty_success" if grounded.status == "empty" else (
            "partial" if grounded.status == "partial" else "available"
        )
        return ExtractionResult(
            document_id=document.document_id,
            extractor_id=self.extractor_id,
            configuration_id=self.configuration_id,
            availability=availability,
            raw=raw,
            grounded=grounded,
            metadata={
                "cache_key": cache_key,
                "cache_status": "miss",
                "usage": payload["usage"],
                "estimated_cost_usd": estimated_cost,
                "api_latency_sec": api_latency,
                "normalization_latency_sec": norm_latency,
            },
        )

    def _result_from_cache(
        self,
        document: Document,
        payload: dict[str, Any],
        *,
        cache_status: str,
        key: str,
    ) -> ExtractionResult:
        replay_started = time.perf_counter()
        from supply_chain_kg.knowledge_extraction.raw_models import RawExtraction

        raw = None
        if payload.get("status") == "success" and payload.get("parsed_raw_extraction"):
            raw = RawExtraction.model_validate(payload["parsed_raw_extraction"])
        elif payload.get("parsed") is not None:
            # Re-run local conversion on previously stored provider payloads
            # (e.g. after fixing contextual_reference normalization).
            try:
                parsed = ProviderExtraction.model_validate(payload["parsed"])
                raw = provider_to_raw(parsed, document_id=document.document_id)
            except Exception as exc:  # noqa: BLE001
                return ExtractionResult(
                    document_id=document.document_id,
                    extractor_id=self.extractor_id,
                    configuration_id=self.configuration_id,
                    availability="parse_failure",
                    operational_error=_redact(str(exc)),
                    operational_error_code="schema_conversion_failure",
                    metadata={
                        "cache_key": key,
                        "cache_status": cache_status,
                        "original_estimated_cost_usd": payload.get("estimated_cost_usd", 0),
                        "incremental_replay_cost_usd": 0,
                        "usage": payload.get("usage"),
                    },
                )
        else:
            return ExtractionResult(
                document_id=document.document_id,
                extractor_id=self.extractor_id,
                configuration_id=self.configuration_id,
                availability="operational_failure",
                operational_error=str(payload.get("error") or payload.get("status")),
                operational_error_code=str(payload.get("error_code") or payload.get("status")),
                metadata={
                    "cache_key": key,
                    "cache_status": cache_status,
                    "original_estimated_cost_usd": payload.get("estimated_cost_usd", 0),
                    "incremental_replay_cost_usd": 0,
                },
            )

        grounded = ground_raw_extraction(document, raw)
        replay_latency = time.perf_counter() - replay_started
        availability = "empty_success" if grounded.status == "empty" else (
            "partial" if grounded.status == "partial" else "available"
        )
        return ExtractionResult(
            document_id=document.document_id,
            extractor_id=self.extractor_id,
            configuration_id=self.configuration_id,
            availability=availability,
            raw=raw,
            grounded=grounded,
            metadata={
                "cache_key": key,
                "cache_status": cache_status,
                "cache_replay_latency_sec": replay_latency,
                "original_api_latency_sec": payload.get("api_latency_sec"),
                "original_estimated_cost_usd": payload.get("estimated_cost_usd", 0),
                "incremental_replay_cost_usd": 0,
                "usage": payload.get("usage"),
                "recovered_from_cached_parsed": payload.get("status") != "success",
            },
        )

    def _make_client(self, api_key: str) -> Any:
        from openai import OpenAI

        return OpenAI(api_key=api_key, max_retries=0)


def _classify_error(exc: Exception) -> str:
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if "auth" in name or "unauthorized" in msg or "invalid_api_key" in msg:
        return "authentication_error"
    if "rate" in name or "rate limit" in msg:
        return "rate_limit"
    if "timeout" in name or "timed out" in msg:
        return "timeout"
    if "not found" in msg or ("model" in msg and "does not exist" in msg):
        return "model_unavailable"
    if "invalid_json_schema" in msg or "invalid schema" in msg:
        return "invalid_schema"
    if "invalid_request" in msg or "error code: 400" in msg:
        return "invalid_request"
    if "server" in name or "500" in msg or "503" in msg:
        return "server_error"
    return "unknown"


def _redact(text: str) -> str:
    """Prevent accidental credential leakage in logs/artifacts."""
    key = os.environ.get("OPENAI_API_KEY")
    if key and key in text:
        text = text.replace(key, "***REDACTED***")
    return text
