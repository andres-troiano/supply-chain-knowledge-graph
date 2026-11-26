"""M5.4 question-answering configuration (offline-first)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT

OPERATION_SELECTION_PROMPT_VERSION = "m5.4-op-select-v1"
ANSWER_GENERATION_PROMPT_VERSION = "m5.4-answer-gen-v1"
CONTEXT_ASSEMBLY_POLICY_VERSION = "m5.4-context-assemble-v1"
REFERENCE_SCHEMA_VERSION = "m5.4-refs-v1"
GENERATION_CONFIG_VERSION = "m5.4-generation-config-v1"

DEFAULT_QA_CACHE = REPO_ROOT / "retrieval_output" / "qa" / "cache"
DEFAULT_QA_LEDGER = REPO_ROOT / "retrieval_output" / "qa_usage_ledger.json"
DEFAULT_QA_DEMOS = REPO_ROOT / "retrieval_output" / "qa" / "demos_m54a"


@dataclass
class ContextConfig:
    """Deterministic context-assembly budget and inclusion policy."""

    max_context_tokens: int = 3500
    max_result_ids_in_context: int = 40
    max_paths: int = 5
    max_facts: int = 30
    max_evidence_units: int = 20
    max_alternate_claims: int = 8
    max_non_accepted_claims: int = 8
    include_paths: bool = True
    include_provenance: bool = True
    include_non_accepted: bool = True
    include_alternate_claims: bool = True
    # Approximate token estimator: chars/4 (documented limitation).
    token_estimator: str = "chars_div_4"
    policy_version: str = CONTEXT_ASSEMBLY_POLICY_VERSION


@dataclass
class GenerationConfig:
    """Shared answer-generation settings (no paid calls in M5.4a)."""

    model: str = DEFAULT_MODEL_SNAPSHOT
    prompt_version: str = ANSWER_GENERATION_PROMPT_VERSION
    generation_config_version: str = GENERATION_CONFIG_VERSION
    mode: str = "simulated"  # simulated | cached_only | offline_replay | live (live blocked unless allowed)
    allow_paid_api: bool = False
    max_output_tokens: int = 1200
    temperature: float = 0.0


@dataclass
class RetrievalConfig:
    """Per-strategy retrieval knobs; strategy-specific extras go in ``extras``."""

    include_paths: bool = True
    include_provenance: bool = True
    include_non_accepted: bool = True
    max_explained_entities: int | None = 10
    max_paths_per_entity: int = 1
    max_bom_depth: int | None = None
    extras: dict = field(default_factory=dict)


@dataclass
class QAConfig:
    """Top-level QA package defaults."""

    cache_dir: Path = field(default_factory=lambda: DEFAULT_QA_CACHE)
    ledger_path: Path = field(default_factory=lambda: DEFAULT_QA_LEDGER)
    demos_dir: Path = field(default_factory=lambda: DEFAULT_QA_DEMOS)
    operation_selection_prompt_version: str = OPERATION_SELECTION_PROMPT_VERSION
    reference_schema_version: str = REFERENCE_SCHEMA_VERSION


def ensure_qa_dirs(config: QAConfig | None = None) -> QAConfig:
    cfg = config or QAConfig()
    cfg.cache_dir.mkdir(parents=True, exist_ok=True)
    cfg.demos_dir.mkdir(parents=True, exist_ok=True)
    cfg.ledger_path.parent.mkdir(parents=True, exist_ok=True)
    return cfg
