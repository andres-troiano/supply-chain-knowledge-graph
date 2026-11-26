"""Shared grounded answer generation (simulated in M5.4a; no paid calls)."""

from __future__ import annotations

from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from supply_chain_kg.qa.config import ANSWER_GENERATION_PROMPT_VERSION, GenerationConfig
from supply_chain_kg.qa.models import (
    AnswerStatus,
    AssembledContext,
    GeneratedAnswer,
    ReferenceRegistry,
)
from supply_chain_kg.qa.prompts import answer_generation_prompt_bundle


class ProviderEchoField(BaseModel):
    """Strict key/value echo (OpenAI structured outputs disallow free-form maps)."""

    key: str
    value: str


class ProviderGeneratedAnswer(BaseModel):
    status: Literal[
        "answered",
        "answered_with_qualifications",
        "empty_result",
        "abstained_insufficient_context",
    ] = "answered_with_qualifications"
    answer: str = ""
    references: list[str] = Field(default_factory=list)
    explanation: str = ""
    explanation_references: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    computed_field_echo: list[ProviderEchoField] = Field(default_factory=list)


SimulatedGenerator = Callable[
    [str, AssembledContext, ReferenceRegistry],
    ProviderGeneratedAnswer | dict[str, Any],
]


def coerce_provider_answer(
    payload: ProviderGeneratedAnswer | dict[str, Any],
) -> ProviderGeneratedAnswer:
    if isinstance(payload, ProviderGeneratedAnswer):
        return payload
    data = dict(payload)
    echo = data.get("computed_field_echo")
    if isinstance(echo, dict):
        data["computed_field_echo"] = [
            {"key": str(k), "value": str(v)} for k, v in echo.items()
        ]
    return ProviderGeneratedAnswer.model_validate(data)


def echo_fields_to_dict(echo: list[ProviderEchoField] | dict[str, Any] | None) -> dict[str, str]:
    if not echo:
        return {}
    if isinstance(echo, dict):
        return {str(k): str(v) for k, v in echo.items()}
    return {str(e.key): str(e.value) for e in echo}


def default_simulated_generator(
    question: str,
    assembled: AssembledContext,
    registry: ReferenceRegistry,
) -> ProviderGeneratedAnswer:
    """Deterministic offline generator used when no custom simulator is supplied."""
    counts = (assembled.computed_results or {}).get("counts") or {}
    found = (assembled.computed_results or {}).get("found")
    empty = bool((assembled.answerability or {}).get("empty_result_set"))
    refs = ["R1"] if "R1" in registry.entries else []
    expl_refs = [rid for rid in ("P1", "E1", "F1") if rid in registry.entries]

    if empty and found is False:
        status: Literal[
            "answered",
            "answered_with_qualifications",
            "empty_result",
            "abstained_insufficient_context",
        ] = "empty_result"
        answer = (
            "No matching results were returned within the retrieval scope. "
            "This does not establish real-world nonexistence."
        )
    elif assembled.mandatory_qualifications:
        status = "answered_with_qualifications"
        count_bits = ", ".join(f"{k}={v}" for k, v in counts.items()) or "see computed results"
        answer = (
            f"Based on the structured retrieval result ({count_bits}), "
            f"the authoritative computed answer is summarized with qualifications."
        )
    else:
        status = "answered"
        count_bits = ", ".join(f"{k}={v}" for k, v in counts.items()) or "see computed results"
        answer = f"Based on the structured retrieval result ({count_bits})."

    echo = [ProviderEchoField(key=str(k), value=str(v)) for k, v in counts.items()]
    return ProviderGeneratedAnswer(
        status=status,
        answer=answer,
        references=refs,
        explanation=(
            "Explanation uses supporting paths/evidence when available; "
            "aggregate counts are computational traces (R1), not document quotes."
        ),
        explanation_references=expl_refs,
        limitations=list(assembled.mandatory_qualifications or [])[:5],
        computed_field_echo=echo,
    )


def generate_answer(
    question: str,
    assembled: AssembledContext,
    registry: ReferenceRegistry,
    *,
    config: GenerationConfig | None = None,
    simulated_answer: ProviderGeneratedAnswer | dict[str, Any] | None = None,
    simulated_generator: SimulatedGenerator | None = None,
) -> tuple[GeneratedAnswer, dict[str, Any]]:
    """Generate a grounded answer. M5.4a: simulated only unless allow_paid_api (blocked)."""
    cfg = config or GenerationConfig()
    prompt = answer_generation_prompt_bundle(question, assembled, registry)
    if cfg.allow_paid_api and cfg.mode == "live":
        raise RuntimeError(
            "Paid answer generation is not authorized in M5.4a. "
            "Use simulated_answer / simulated_generator."
        )

    if simulated_answer is not None:
        provider = coerce_provider_answer(simulated_answer)
        source: Literal["simulated", "llm", "deterministic"] = "simulated"
    elif simulated_generator is not None:
        provider = coerce_provider_answer(
            simulated_generator(question, assembled, registry)
        )
        source = "simulated"
    else:
        provider = default_simulated_generator(question, assembled, registry)
        source = "deterministic"

    gen = GeneratedAnswer(
        status=AnswerStatus(provider.status),
        answer=provider.answer,
        references=list(provider.references or []),
        explanation=provider.explanation,
        explanation_references=list(provider.explanation_references or []),
        limitations=list(provider.limitations or []),
        computed_field_echo=echo_fields_to_dict(provider.computed_field_echo),
        raw=provider.model_dump(),
        source=source,
        prompt_version=cfg.prompt_version or ANSWER_GENERATION_PROMPT_VERSION,
    )
    diagnostics = {
        "prompt_version": prompt["prompt_version"],
        "generation_config_version": cfg.generation_config_version,
        "model": cfg.model,
        "mode": cfg.mode,
        "allow_paid_api": cfg.allow_paid_api,
        "estimated_prompt_chars": len(str(prompt)),
    }
    return gen, diagnostics
