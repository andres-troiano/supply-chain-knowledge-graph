"""Paid OpenAI embeddings client with cache and ledger (M5.3b)."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Sequence

from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache, stable_json_dumps
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    get_pricing,
)
from supply_chain_kg.semantic.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    REPRESENTATION_VERSION,
    SEMANTIC_COMPONENT_ID,
)
from supply_chain_kg.semantic.models import IndexUnit

# OpenAI allows up to 2048 inputs per embeddings.create call.
DEFAULT_BATCH_SIZE = 480  # single-request corpus job for M5.0 inventory
MAX_CORPUS_BATCH_REQUESTS = 5  # ceiling including bounded retries


@dataclass
class EmbeddingClient:
    """Embeddings API wrapper. Paid calls require allow_paid_api=True."""

    model: str = DEFAULT_EMBEDDING_MODEL
    dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS
    representation_version: str = REPRESENTATION_VERSION
    cache: ExtractionCache = field(default_factory=ExtractionCache)
    ledger: UsageLedger = field(default_factory=UsageLedger)
    limits: BudgetLimits = field(default_factory=BudgetLimits)
    allow_paid_api: bool = False
    batch_size: int = DEFAULT_BATCH_SIZE
    client: Any | None = None
    component_id: str = SEMANTIC_COMPONENT_ID
    api_key_env: str = "OPENAI_API_KEY"

    @property
    def configuration_id(self) -> str:
        return f"{self.component_id}:embed:{self.representation_version}:{self.model}:d{self.dimensions}"

    def _client(self) -> Any:
        if self.client is not None:
            return self.client
        from openai import OpenAI

        key = os.environ.get(self.api_key_env)
        if not key:
            raise RuntimeError(f"{self.api_key_env} missing")
        self.client = OpenAI(api_key=key)
        return self.client

    def _cache_key(self, text: str) -> str:
        material = stable_json_dumps(
            {
                "api": "embeddings.create",
                "model": self.model,
                "dimensions": self.dimensions,
                "representation_version": self.representation_version,
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "text": text,
            }
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        document_ids: Sequence[str] | None = None,
        purpose: str = "query",
    ) -> tuple[list[list[float]], dict[str, Any]]:
        """Embed texts with per-item cache; batch paid misses."""
        if not texts:
            return [], {"paid_batches": 0, "cache_hits": 0, "tokens": 0, "cost_usd": 0.0}

        ids = list(document_ids) if document_ids is not None else [f"{purpose}:{i}" for i in range(len(texts))]
        if len(ids) != len(texts):
            raise ValueError("document_ids length must match texts")

        vectors: list[list[float] | None] = [None] * len(texts)
        cache_hits = 0
        miss_indices: list[int] = []
        for i, text in enumerate(texts):
            key = self._cache_key(text)
            cached = self.cache.get(key)
            payload = cached.payload if cached is not None else None
            if payload and isinstance(payload.get("embedding"), list):
                vectors[i] = [float(x) for x in payload["embedding"]]
                cache_hits += 1
            else:
                miss_indices.append(i)

        diagnostics: dict[str, Any] = {
            "paid_batches": 0,
            "cache_hits": cache_hits,
            "misses": len(miss_indices),
            "tokens": 0,
            "cost_usd": 0.0,
            "batch_latencies_ms": [],
            "model": self.model,
            "dimensions": self.dimensions,
        }
        if not miss_indices:
            return [v for v in vectors if v is not None], diagnostics  # type: ignore[misc]

        if not self.allow_paid_api:
            raise RuntimeError("Paid embeddings require allow_paid_api=True")

        pricing = get_pricing(self.model)
        # Process misses in batches
        for start in range(0, len(miss_indices), max(1, self.batch_size)):
            batch_idx = miss_indices[start : start + self.batch_size]
            batch_texts = [texts[i] for i in batch_idx]
            # Conservative token estimate for preflight (~chars/4)
            est_tokens = max(1, sum(max(1, len(t) // 4) for t in batch_texts))
            est_cost = pricing.estimate_cost(input_tokens=est_tokens, output_tokens=0)
            ok, reason = self.ledger.can_afford(estimated_cost_usd=est_cost, limits=self.limits)
            if not ok:
                raise RuntimeError(f"embedding budget blocked: {reason}")
            if diagnostics["paid_batches"] >= MAX_CORPUS_BATCH_REQUESTS and purpose == "corpus":
                raise RuntimeError(
                    f"corpus embedding batch ceiling ({MAX_CORPUS_BATCH_REQUESTS}) reached"
                )

            t0 = time.perf_counter()
            resp = self._client().embeddings.create(
                model=self.model,
                input=batch_texts,
                dimensions=self.dimensions,
            )
            latency = (time.perf_counter() - t0) * 1000
            diagnostics["batch_latencies_ms"].append(round(latency, 3))
            usage = getattr(resp, "usage", None)
            in_tok = int(getattr(usage, "total_tokens", None) or getattr(usage, "prompt_tokens", 0) or est_tokens)
            cost = pricing.estimate_cost(input_tokens=in_tok, output_tokens=0)
            self.ledger.record(
                document_id=f"embed:{purpose}:batch{diagnostics['paid_batches']}",
                configuration_id=self.configuration_id,
                input_tokens=in_tok,
                output_tokens=0,
                cached_input_tokens=0,
                estimated_cost_usd=cost,
                uncertain=False,
                status="success",
                metadata={
                    "purpose": purpose,
                    "batch_size": len(batch_texts),
                    "document_ids": [ids[i] for i in batch_idx],
                },
            )
            self.ledger.save()
            diagnostics["paid_batches"] += 1
            diagnostics["tokens"] += in_tok
            diagnostics["cost_usd"] = round(diagnostics["cost_usd"] + cost, 8)

            # Response data ordered by index
            by_index = {int(item.index): item.embedding for item in resp.data}
            for local_i, global_i in enumerate(batch_idx):
                emb = by_index[local_i]
                vec = [float(x) for x in emb]
                if len(vec) != self.dimensions:
                    raise RuntimeError(f"unexpected embedding dim {len(vec)}")
                if not any(abs(x) > 0 for x in vec):
                    raise RuntimeError("zero embedding returned")
                vectors[global_i] = vec
                key = self._cache_key(texts[global_i])
                self.cache.put(
                    key,
                    {
                        "embedding": vec,
                        "model": self.model,
                        "dimensions": self.dimensions,
                        "unit_or_doc_id": ids[global_i],
                        "representation_version": self.representation_version,
                    },
                )

        assert all(v is not None for v in vectors)
        return [v for v in vectors], diagnostics  # type: ignore[misc]

    def embed_units(
        self, units: Sequence[IndexUnit], *, purpose: str = "corpus"
    ) -> tuple[dict[str, list[float]], dict[str, Any]]:
        texts = [u.embedding_text for u in units]
        ids = [u.unit_id for u in units]
        vectors, diag = self.embed_texts(texts, document_ids=ids, purpose=purpose)
        return {uid: vec for uid, vec in zip(ids, vectors, strict=True)}, diag


def planned_corpus_batch_count(n_units: int, batch_size: int = DEFAULT_BATCH_SIZE) -> dict[str, Any]:
    """Document planned corpus indexing request count before paid execution."""
    bs = max(1, min(batch_size, 2048))
    primary = (n_units + bs - 1) // bs if n_units else 0
    return {
        "n_units": n_units,
        "batch_size": bs,
        "planned_primary_batches": primary,
        "max_batches_including_retries": MAX_CORPUS_BATCH_REQUESTS,
        "openai_max_inputs_per_request": 2048,
        "note": (
            "Prefer a single embeddings.create call for the 480-unit M5.0 corpus. "
            f"Ceiling {MAX_CORPUS_BATCH_REQUESTS} batches including bounded retries."
        ),
    }
