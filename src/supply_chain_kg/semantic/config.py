"""Semantic GraphRAG configuration, paths, and versioning (M5.3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT

SEMANTIC_COMPONENT_ID = "SEM1"
INTERPRET_PROMPT_ID = "sem-interpret-v1"
RELEVANCE_PROMPT_ID = "sem-relevance-v1"
REPRESENTATION_VERSION = "m5.3-embed-text-v1"
INDEX_SCHEMA_VERSION = "m5.3-index-1.0.0"
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_DIMENSIONS = 1536

DEFAULT_SEM_CACHE = REPO_ROOT / "retrieval_output" / "semantic" / "cache"
DEFAULT_SEM_LEDGER = REPO_ROOT / "retrieval_output" / "semantic_usage_ledger.json"
DEFAULT_SEM_ARTIFACTS = REPO_ROOT / "retrieval_output" / "semantic"
DEFAULT_INDEX_DIR = DEFAULT_SEM_ARTIFACTS / "indexes"

WORLD_FREEZE = REPO_ROOT / "data" / "m5_world" / "FREEZE.json"
ITEM_CATALOG = REPO_ROOT / "data" / "m5_world" / "development" / "item_catalog.json"
COMBINED_GRAPH = REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph"
PROVENANCE_BUNDLE = (
    REPO_ROOT / "data" / "m5_world" / "development" / "provenance" / "combined_provenance_bundle.json"
)

ExecutionMode = Literal["dry_run", "cached_only", "offline_replay", "paid", "simulated", "controlled"]


@dataclass
class SemanticConfig:
    """Isolated from KE and Text-to-Cypher ledgers."""

    interpret_prompt_id: str = INTERPRET_PROMPT_ID
    relevance_prompt_id: str = RELEVANCE_PROMPT_ID
    representation_version: str = REPRESENTATION_VERSION
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    embedding_dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS
    inference: LLMInferenceConfig = field(
        default_factory=lambda: LLMInferenceConfig(
            model=DEFAULT_MODEL_SNAPSHOT,
            reasoning_effort="none",
            max_output_tokens=1024,
        )
    )
    cache: ExtractionCache = field(
        default_factory=lambda: ExtractionCache(root=DEFAULT_SEM_CACHE)
    )
    ledger: UsageLedger = field(
        default_factory=lambda: UsageLedger(path=DEFAULT_SEM_LEDGER)
    )
    limits: BudgetLimits = field(
        default_factory=lambda: BudgetLimits(
            max_cumulative_usd=2.0,
            max_paid_requests=40,
            max_output_tokens=1024,
            max_retries=1,
        )
    )
    allow_paid_api: bool = False
    mode: ExecutionMode = "controlled"
    top_k_entities: int = 8
    top_k_assertions: int = 8
    client: Any | None = None
    component_id: str = SEMANTIC_COMPONENT_ID

    @property
    def configuration_id(self) -> str:
        return f"{self.component_id}:{self.representation_version}:{self.embedding_model}"

    @property
    def llm_configuration_id(self) -> str:
        return f"{self.component_id}:{self.interpret_prompt_id}:{self.inference.model}"


def load_freeze_identity(path: Path | None = None) -> dict[str, Any]:
    import json

    p = path or WORLD_FREEZE
    return json.loads(p.read_text(encoding="utf-8"))


def ensure_semantic_dirs() -> dict[str, Path]:
    DEFAULT_SEM_CACHE.mkdir(parents=True, exist_ok=True)
    DEFAULT_SEM_ARTIFACTS.mkdir(parents=True, exist_ok=True)
    DEFAULT_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    return {
        "cache": DEFAULT_SEM_CACHE,
        "artifacts": DEFAULT_SEM_ARTIFACTS,
        "indexes": DEFAULT_INDEX_DIR,
        "ledger": DEFAULT_SEM_LEDGER,
    }
