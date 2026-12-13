"""Thin extraction runner for the M5.0 corpus (Stage A: prepare only).

Does not call the paid API. Stage B executes the pilot/full run after owner approval.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from supply_chain_kg.config import portable_repo_path
from supply_chain_kg.knowledge_extraction.budget import UsageLedger
from supply_chain_kg.knowledge_extraction.models import Document
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_MODEL_SNAPSHOT,
    GPT_54_MINI_PRICING,
    get_pricing,
)

M5_EXTRACTOR_CONFIG_ID = "X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17"
M5_PROMPT_ID = "L2-few-shot-v1"
DEFAULT_LEDGER_REL = "extraction_output/m5_usage_ledger.json"


@dataclass(frozen=True)
class ExtractionRunnerPlan:
    """Frozen plan for Stage B paid extraction (not executed in Stage A)."""

    configuration_id: str
    model_snapshot: str
    prompt_id: str
    mode_default: str
    ledger_path: str
    max_cumulative_usd: float
    max_paid_requests: int
    max_output_tokens: int
    pilot_document_ids: list[str]
    full_document_ids: list[str]
    estimated_pilot_requests: int
    estimated_full_requests: int
    estimated_input_tokens_per_doc: int
    estimated_output_tokens_per_doc: int
    indicative_pilot_usd: float
    indicative_full_usd: float
    pricing_version: str
    pricing_assumptions: str
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_runtime_documents(docs_dir: Path) -> list[Document]:
    docs: list[Document] = []
    for path in sorted(docs_dir.glob("*.json")):
        docs.append(Document.model_validate_json(path.read_text(encoding="utf-8")))
    return docs


def estimate_cost(*, n_docs: int, input_tokens: int, output_tokens: int) -> float:
    pricing = get_pricing(DEFAULT_MODEL_SNAPSHOT)
    return n_docs * pricing.estimate_cost(
        input_tokens=input_tokens, output_tokens=output_tokens
    )


def build_extraction_runner_plan(
    *,
    document_ids: list[str],
    pilot_document_ids: list[str],
    ledger_path: Path,
    max_cumulative_usd: float = 5.0,
    max_paid_requests: int = 250,
    # Historical L2 means from M3 (prompt+demos dominate input)
    estimated_input_tokens_per_doc: int = 6700,
    estimated_output_tokens_per_doc: int = 700,
) -> ExtractionRunnerPlan:
    pricing = GPT_54_MINI_PRICING
    pilot_n = len(pilot_document_ids)
    full_n = len(document_ids)
    return ExtractionRunnerPlan(
        configuration_id=M5_EXTRACTOR_CONFIG_ID,
        model_snapshot=DEFAULT_MODEL_SNAPSHOT,
        prompt_id=M5_PROMPT_ID,
        mode_default="paid",
        ledger_path=portable_repo_path(ledger_path),
        max_cumulative_usd=max_cumulative_usd,
        max_paid_requests=max_paid_requests,
        max_output_tokens=4096,
        pilot_document_ids=list(pilot_document_ids),
        full_document_ids=list(document_ids),
        estimated_pilot_requests=pilot_n,
        estimated_full_requests=full_n,
        estimated_input_tokens_per_doc=estimated_input_tokens_per_doc,
        estimated_output_tokens_per_doc=estimated_output_tokens_per_doc,
        indicative_pilot_usd=round(
            estimate_cost(
                n_docs=pilot_n,
                input_tokens=estimated_input_tokens_per_doc,
                output_tokens=estimated_output_tokens_per_doc,
            ),
            4,
        ),
        indicative_full_usd=round(
            estimate_cost(
                n_docs=full_n,
                input_tokens=estimated_input_tokens_per_doc,
                output_tokens=estimated_output_tokens_per_doc,
            ),
            4,
        ),
        pricing_version=pricing.version,
        pricing_assumptions=pricing.source,
        notes=[
            "Stage A does not execute paid extraction.",
            "Use a dedicated m5_usage_ledger.json separate from historical M3 ledger.",
            "Cache keys include document text; pilot cache entries reuse on full run for the same docs.",
            "Model availability must be confirmed at Stage B; do not silently substitute models.",
            "Frozen L2 few-shot demos remain fixture-based (FXDOC*).",
        ],
    )


def ensure_m5_ledger(path: Path) -> UsageLedger:
    """Create an empty dedicated ledger if missing (no paid events)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return UsageLedger.load(path)
    ledger = UsageLedger(path=path)
    ledger.save()
    return ledger


def write_runner_plan(path: Path, plan: ExtractionRunnerPlan) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan.to_dict(), indent=2) + "\n", encoding="utf-8")


def dry_run_extract_fn_factory():
    """Return an extract_fn suitable for controlled construction tests (no LLM).

    Raises if called — Stage A construction integration should use mock/oracle
    extractors in tests, not this factory for production graphs.
    """

    def _extract(document: Document):
        raise RuntimeError(
            "Paid/offline L2 extraction is Stage B. Use mock extractors for Stage A tests."
        )

    return _extract


def construction_config_defaults() -> dict[str, Any]:
    """Record the selected non-oracle construction settings for Stage B."""
    return {
        "linking_configuration_id": "M33_E3_multi_attr_doc_v1",
        "linking_mode": "runtime",
        "promotion_controls": "m4.1-promotion-1.0.0",
        "item_linking_version": "m3.3-item-link-1.1.0",
        "as_of_date": date(2026, 6, 1).isoformat(),
        "extractor": M5_EXTRACTOR_CONFIG_ID,
        "m2_er_configuration_id": "E3_multi_attribute_frozen_dev",
        "note": "M2 E3 and M3 documentary E3 are distinct configurations.",
    }
