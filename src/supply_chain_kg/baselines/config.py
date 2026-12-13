"""Frozen M6.2 A/B retrieval and generation configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_MODEL_SNAPSHOT,
)

BASELINE_COMPONENT_ID = "M62RAG"
RAG_REPRESENTATION_VERSION = "m6.2-rag-unit-text-v1"
RAG_PROMPT_VERSION = "m6.2-rag-answer-v1"
OUTCOME_SCHEMA_VERSION = "m6.2-outcome-1.0.0"

DEFAULT_EMBEDDING_DIMENSIONS = 1536
DEFAULT_TOP_K = 12
DEFAULT_CONTEXT_TOKENS = 3500
LEXICAL_EXACT_ID_BOOST = True

DEFAULT_BASELINE_LEDGER = REPO_ROOT / "extraction_output" / "m6_2_baseline_usage_ledger.json"
DEFAULT_BASELINE_CACHE = REPO_ROOT / "retrieval_output" / "m6_2_baselines" / "cache"
DEFAULT_M5_DEV_ROOT = REPO_ROOT / "artifacts" / "m6_2_m5_dev"
M6_BASELINE_BUDGET_USD = 1.00


@dataclass
class BaselineConfig:
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    embedding_dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS
    representation_version: str = RAG_REPRESENTATION_VERSION
    top_k: int = DEFAULT_TOP_K
    max_context_tokens: int = DEFAULT_CONTEXT_TOKENS
    lexical_exact_id_boost: bool = LEXICAL_EXACT_ID_BOOST
    inference: LLMInferenceConfig = field(
        default_factory=lambda: LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=1200,
        )
    )
    cache: ExtractionCache = field(
        default_factory=lambda: ExtractionCache(root=DEFAULT_BASELINE_CACHE)
    )
    ledger: UsageLedger = field(
        default_factory=lambda: UsageLedger.load(DEFAULT_BASELINE_LEDGER)
    )
    limits: BudgetLimits = field(
        default_factory=lambda: BudgetLimits(
            max_cumulative_usd=M6_BASELINE_BUDGET_USD,
            max_paid_requests=40,
            max_output_tokens=1200,
            max_retries=0,
        )
    )
    allow_paid_api: bool = False
    ledger_path: Path = DEFAULT_BASELINE_LEDGER
    cache_root: Path = DEFAULT_BASELINE_CACHE
