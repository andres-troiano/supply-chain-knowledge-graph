#!/usr/bin/env python3
"""Generate and freeze real corpus embeddings for M5.3b (authorized paid path)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.budget import BudgetLimits
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache
from supply_chain_kg.knowledge_extraction.pricing import (
    DEFAULT_EMBEDDING_MODEL,
    TEXT_EMBEDDING_3_SMALL_PRICING,
    get_pricing,
)
from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_INDEX_DIR,
    DEFAULT_SEM_CACHE,
    DEFAULT_SEM_LEDGER,
    ensure_semantic_dirs,
    load_freeze_identity,
)
from supply_chain_kg.semantic.embeddings import (
    MAX_CORPUS_BATCH_REQUESTS,
    EmbeddingClient,
    planned_corpus_batch_count,
)
from supply_chain_kg.semantic.index import build_index_collections
from supply_chain_kg.semantic.models import IndexCollection
from supply_chain_kg.semantic.vectors import (
    VectorStore,
    build_collection,
    save_vector_artifacts,
    validate_freeze_match,
)
from supply_chain_kg.knowledge_extraction.budget import UsageLedger


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--authorize-paid-embeddings",
        action="store_true",
        help="Required explicit authorization for paid embedding API calls.",
    )
    parser.add_argument("--batch-size", type=int, default=480)
    args = parser.parse_args()
    load_dotenv(REPO_ROOT / ".env")

    if not args.authorize_paid_embeddings:
        print("Refusing: pass --authorize-paid-embeddings", file=sys.stderr)
        return 2
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY missing", file=sys.stderr)
        return 2

    ensure_semantic_dirs()
    entities, assertions, report = build_index_collections()
    n = len(entities) + len(assertions)
    plan = planned_corpus_batch_count(n, batch_size=args.batch_size)
    print(json.dumps({"preflight_batch_plan": plan, "pricing": {
        "model": DEFAULT_EMBEDDING_MODEL,
        "usd_per_million_input": TEXT_EMBEDDING_3_SMALL_PRICING.input_usd_per_million,
        "pricing_version": TEXT_EMBEDDING_3_SMALL_PRICING.version,
        "source": TEXT_EMBEDDING_3_SMALL_PRICING.source,
    }}, indent=2))

    if n != 480:
        print(f"Unexpected inventory {n}; aborting.", file=sys.stderr)
        return 3

    # Verify model responds
    from openai import OpenAI

    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    probe = client.embeddings.create(
        model=DEFAULT_EMBEDDING_MODEL,
        input=["m5.3b availability probe"],
        dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
    )
    if len(probe.data[0].embedding) != DEFAULT_EMBEDDING_DIMENSIONS:
        print("Unexpected probe dimensions", file=sys.stderr)
        return 4
    print(json.dumps({"model_probe": "ok", "dims": DEFAULT_EMBEDDING_DIMENSIONS}, indent=2))

    ledger = UsageLedger.load(DEFAULT_SEM_LEDGER) if DEFAULT_SEM_LEDGER.exists() else UsageLedger(path=DEFAULT_SEM_LEDGER)
    ledger.model = DEFAULT_EMBEDDING_MODEL
    ledger.pricing_version = TEXT_EMBEDDING_3_SMALL_PRICING.version
    emb = EmbeddingClient(
        model=DEFAULT_EMBEDDING_MODEL,
        dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
        cache=ExtractionCache(root=DEFAULT_SEM_CACHE),
        ledger=ledger,
        limits=BudgetLimits(max_cumulative_usd=2.0, max_paid_requests=40, max_output_tokens=1, max_retries=1),
        allow_paid_api=True,
        batch_size=args.batch_size,
        client=client,
    )

    freeze = load_freeze_identity()
    freeze_meta = {
        "world_version": freeze.get("world_version"),
        "aggregate_sha256": freeze.get("aggregate_sha256"),
        "stage": freeze.get("stage"),
    }

    all_units = list(entities) + list(assertions)
    vectors, diag = emb.embed_units(all_units, purpose="corpus")
    # Probe was a separate ad-hoc call — record note (not via ledger path above)
    print(json.dumps({"corpus_embedding_diagnostics": diag, "ledger_spend": ledger.estimated_spend_usd, "paid_requests": ledger.paid_requests}, indent=2))

    if diag["paid_batches"] > MAX_CORPUS_BATCH_REQUESTS:
        print("Exceeded corpus batch ceiling", file=sys.stderr)
        return 5

    ent_vecs = {u.unit_id: vectors[u.unit_id] for u in entities}
    asr_vecs = {u.unit_id: vectors[u.unit_id] for u in assertions}
    store = VectorStore(
        entities=build_collection(
            entities,
            ent_vecs,
            name=IndexCollection.ENTITIES,
            dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
            embedding_model=DEFAULT_EMBEDDING_MODEL,
            extra_metadata={"vector_source": "openai_paid", "dtype": "float64_numpy"},
        ),
        assertions=build_collection(
            assertions,
            asr_vecs,
            name=IndexCollection.ASSERTIONS,
            dimensions=DEFAULT_EMBEDDING_DIMENSIONS,
            embedding_model=DEFAULT_EMBEDDING_MODEL,
            extra_metadata={"vector_source": "openai_paid", "dtype": "float64_numpy"},
        ),
        freeze=freeze_meta,
        notes=[
            "Real OpenAI text-embedding-3-small corpus index for M5.3b.",
            "Scores are not calibrated probabilities.",
        ],
    )
    out = DEFAULT_INDEX_DIR / "real_v1"
    paths = save_vector_artifacts(store, out, entity_units=entities, assertion_units=assertions)
    meta = {
        "build_report": to_jsonable(report),
        "embedding_diagnostics": diag,
        "batch_plan": plan,
        "freeze": freeze_meta,
        "pricing": {
            "version": TEXT_EMBEDDING_3_SMALL_PRICING.version,
            "source": TEXT_EMBEDDING_3_SMALL_PRICING.source,
            "usd_per_million_input": TEXT_EMBEDDING_3_SMALL_PRICING.input_usd_per_million,
        },
        "ledger_after": {
            "estimated_spend_usd": ledger.estimated_spend_usd,
            "paid_requests": ledger.paid_requests,
        },
        "validation": {
            "n_vectors": len(vectors),
            "dims": DEFAULT_EMBEDDING_DIMENSIONS,
            "freeze_errors": validate_freeze_match(store, freeze_meta),
        },
    }
    (out / "real_index_build.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "paths": {k: str(v) for k, v in paths.items()}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
