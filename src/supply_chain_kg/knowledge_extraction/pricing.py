"""Versioned pricing assumptions for local estimated spend controls.

These are local controls, not provider-enforced billing guarantees.
"""

from __future__ import annotations

from dataclasses import dataclass

PRICING_VERSION = "m3.2-pricing-gpt-5.4-mini-2026-03-17-v1"
PRICING_SOURCE = (
    "Initially agreed M3.2 standard pricing for GPT-5.4 mini: "
    "USD 0.75 / 1M input tokens, USD 4.50 / 1M output tokens "
    "(treat as versioned assumption; verify against current OpenAI pricing)."
)

EMBEDDING_PRICING_VERSION = "m5.3-pricing-text-embedding-3-small-v1"
EMBEDDING_PRICING_SOURCE = (
    "OpenAI public pricing page (developers.openai.com/api/docs/pricing), "
    "verified 2026-11-25: text-embedding-3-small = USD 0.02 / 1M input tokens; "
    "no output token charge for embeddings."
)

DEFAULT_MODEL_SNAPSHOT = "gpt-5.4-mini-2026-03-17"
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"


@dataclass(frozen=True)
class ModelPricing:
    model: str
    input_usd_per_million: float
    output_usd_per_million: float
    version: str
    source: str

    def estimate_cost(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
    ) -> float:
        # Conservative: treat cached input at full input rate unless separately priced.
        billable_input = max(input_tokens, cached_input_tokens)
        return (
            billable_input / 1_000_000.0 * self.input_usd_per_million
            + output_tokens / 1_000_000.0 * self.output_usd_per_million
        )


GPT_54_MINI_PRICING = ModelPricing(
    model=DEFAULT_MODEL_SNAPSHOT,
    input_usd_per_million=0.75,
    output_usd_per_million=4.50,
    version=PRICING_VERSION,
    source=PRICING_SOURCE,
)

TEXT_EMBEDDING_3_SMALL_PRICING = ModelPricing(
    model=DEFAULT_EMBEDDING_MODEL,
    input_usd_per_million=0.02,
    output_usd_per_million=0.0,
    version=EMBEDDING_PRICING_VERSION,
    source=EMBEDDING_PRICING_SOURCE,
)


def get_pricing(model: str = DEFAULT_MODEL_SNAPSHOT) -> ModelPricing:
    if model.startswith("gpt-5.4-mini"):
        return GPT_54_MINI_PRICING
    if model.startswith("text-embedding-3-small") or model == DEFAULT_EMBEDDING_MODEL:
        return TEXT_EMBEDDING_3_SMALL_PRICING
    # Unknown model: reuse mini rates conservatively and label uncertainty
    return ModelPricing(
        model=model,
        input_usd_per_million=0.75,
        output_usd_per_million=4.50,
        version=PRICING_VERSION + "-fallback",
        source=PRICING_SOURCE + " (fallback rates for unrecognized model id)",
    )
