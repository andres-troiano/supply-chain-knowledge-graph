"""Text-to-Cypher configuration, cache, and ledger paths (separate from M3/M5.0)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT

T2C_COMPONENT_ID = "T2C1"
PROMPT_CONFIGURATION_ID = "t2c-schema-v1"
PROVIDER_SCHEMA_VERSION = "m5.2-t2c-provider-schema-1.0.0"

DEFAULT_T2C_CACHE = REPO_ROOT / "retrieval_output" / "text_to_cypher" / "cache"
DEFAULT_T2C_LEDGER = REPO_ROOT / "retrieval_output" / "text_to_cypher_usage_ledger.json"
DEFAULT_T2C_ARTIFACTS = REPO_ROOT / "retrieval_output" / "text_to_cypher"

ExecutionMode = Literal["dry_run", "cached_only", "offline_replay", "paid", "simulated"]


@dataclass
class TextToCypherConfig:
    """Isolated from frozen M3 L2 extraction configuration."""

    prompt_configuration_id: str = PROMPT_CONFIGURATION_ID
    inference: LLMInferenceConfig = field(
        default_factory=lambda: LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=2048,
        )
    )
    cache: ExtractionCache = field(
        default_factory=lambda: ExtractionCache(root=DEFAULT_T2C_CACHE)
    )
    ledger: UsageLedger = field(
        default_factory=lambda: UsageLedger(path=DEFAULT_T2C_LEDGER)
    )
    limits: BudgetLimits = field(
        default_factory=lambda: BudgetLimits(
            max_cumulative_usd=2.0,
            max_paid_requests=40,
            max_output_tokens=2048,
            max_retries=1,
        )
    )
    allow_paid_api: bool = False
    mode: ExecutionMode = "simulated"
    sample_id: str = "0"
    client: Any | None = None
    component_id: str = T2C_COMPONENT_ID

    @property
    def configuration_id(self) -> str:
        return f"{self.component_id}:{self.prompt_configuration_id}:{self.inference.model}"


def ensure_t2c_ledger(path: Path | None = None) -> UsageLedger:
    p = path or DEFAULT_T2C_LEDGER
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        return UsageLedger.load(p)
    ledger = UsageLedger(path=p)
    ledger.save()
    return ledger


def ensure_artifact_dirs() -> dict[str, Path]:
    cache = DEFAULT_T2C_CACHE
    arts = DEFAULT_T2C_ARTIFACTS
    cache.mkdir(parents=True, exist_ok=True)
    arts.mkdir(parents=True, exist_ok=True)
    return {"cache": cache, "artifacts": arts, "ledger": DEFAULT_T2C_LEDGER}
