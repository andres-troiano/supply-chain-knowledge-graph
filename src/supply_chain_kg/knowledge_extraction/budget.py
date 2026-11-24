"""Cumulative local estimated spend ledger for M3.2 paid API usage."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_MODEL_SNAPSHOT,
    PRICING_VERSION,
    get_pricing,
)

DEFAULT_LEDGER_PATH = REPO_ROOT / "extraction_output" / "usage_ledger.json"
DEFAULT_MAX_CUMULATIVE_USD = 5.00
DEFAULT_MAX_PAID_REQUESTS = 200
DEFAULT_MAX_OUTPUT_TOKENS = 4096
DEFAULT_MAX_RETRIES = 2


@dataclass
class BudgetLimits:
    max_cumulative_usd: float = DEFAULT_MAX_CUMULATIVE_USD
    max_paid_requests: int = DEFAULT_MAX_PAID_REQUESTS
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    max_retries: int = DEFAULT_MAX_RETRIES


@dataclass
class UsageLedger:
    path: Path = field(default_factory=lambda: DEFAULT_LEDGER_PATH)
    pricing_version: str = PRICING_VERSION
    model: str = DEFAULT_MODEL_SNAPSHOT
    estimated_spend_usd: float = 0.0
    paid_requests: int = 0
    uncertain_spend_events: int = 0
    entries: list[dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @classmethod
    def load(cls, path: Path | None = None) -> UsageLedger:
        ledger_path = path or DEFAULT_LEDGER_PATH
        if not ledger_path.exists():
            return cls(path=ledger_path)
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
        return cls(
            path=ledger_path,
            pricing_version=data.get("pricing_version", PRICING_VERSION),
            model=data.get("model", DEFAULT_MODEL_SNAPSHOT),
            estimated_spend_usd=float(data.get("estimated_spend_usd", 0.0)),
            paid_requests=int(data.get("paid_requests", 0)),
            uncertain_spend_events=int(data.get("uncertain_spend_events", 0)),
            entries=list(data.get("entries", [])),
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "pricing_version": self.pricing_version,
            "model": self.model,
            "estimated_spend_usd": round(self.estimated_spend_usd, 6),
            "paid_requests": self.paid_requests,
            "uncertain_spend_events": self.uncertain_spend_events,
            "entries": self.entries,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "note": (
                "Local estimated cost controls only; not a guarantee of exact "
                "provider charges."
            ),
        }
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def remaining_usd(self, limits: BudgetLimits) -> float:
        return max(0.0, limits.max_cumulative_usd - self.estimated_spend_usd)

    def can_afford(
        self,
        *,
        estimated_cost_usd: float,
        limits: BudgetLimits,
    ) -> tuple[bool, str]:
        if self.paid_requests >= limits.max_paid_requests:
            return False, "max_paid_requests reached"
        if estimated_cost_usd > self.remaining_usd(limits) + 1e-12:
            return False, "insufficient remaining estimated budget"
        return True, "ok"

    def record(
        self,
        *,
        document_id: str,
        configuration_id: str,
        input_tokens: int | None,
        output_tokens: int | None,
        cached_input_tokens: int | None,
        estimated_cost_usd: float,
        uncertain: bool = False,
        status: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self.estimated_spend_usd += estimated_cost_usd
            self.paid_requests += 1
            if uncertain:
                self.uncertain_spend_events += 1
            entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "document_id": document_id,
                "configuration_id": configuration_id,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_input_tokens": cached_input_tokens,
                "estimated_cost_usd": round(estimated_cost_usd, 6),
                "uncertain": uncertain,
                "status": status,
                "metadata": metadata or {},
            }
            self.entries.append(entry)
            self.save()


def estimate_request_cost(
    *,
    input_tokens: int,
    max_output_tokens: int,
    model: str = DEFAULT_MODEL_SNAPSHOT,
) -> float:
    """Conservative pre-request estimate assuming full max_output_tokens billed."""
    pricing = get_pricing(model)
    return pricing.estimate_cost(
        input_tokens=input_tokens,
        output_tokens=max_output_tokens,
    )


def estimate_tokens_from_text(text: str) -> int:
    """Rough token estimate (~4 chars/token) for preflight budgeting."""
    return max(1, (len(text) + 3) // 4)
