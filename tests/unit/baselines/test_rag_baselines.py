"""Offline unit checks for M6.2 A/B RAG baselines (no paid calls)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from supply_chain_kg.baselines.assemble import assemble_from_text_hits
from supply_chain_kg.baselines.corpus_a import build_raw_source_corpus
from supply_chain_kg.baselines.corpus_b import build_canonical_corpus
from supply_chain_kg.baselines.index import build_collection
from supply_chain_kg.baselines.retrieve import extract_query_ids, retrieve_units
from supply_chain_kg.baselines.units import RagUnit
from supply_chain_kg.config import REPO_ROOT, portable_repo_path

M5 = REPO_ROOT / "data" / "m5_world"
DEV = REPO_ROOT / "artifacts" / "m6_2_m5_dev"
M6_FREEZE = REPO_ROOT / "data" / "m6_world" / "FREEZE.json"
BENCH_FREEZE = REPO_ROOT / "data" / "m6_world" / "reference" / "benchmark" / "BENCHMARK_FREEZE.json"


def test_portable_repo_path_is_repository_relative():
    rel = portable_repo_path(REPO_ROOT / "artifacts" / "m6_2_run" / "indexes" / "A")
    assert rel == "artifacts/m6_2_run/indexes/A"
    assert not rel.startswith("/")
    assert str(REPO_ROOT) not in rel


def test_benchmark_and_world_freezes_are_separate():
    world = json.loads(M6_FREEZE.read_text(encoding="utf-8"))
    bench = json.loads(BENCH_FREEZE.read_text(encoding="utf-8"))
    assert world["aggregate_sha256"] == (
        "6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2"
    )
    assert bench["status"] == "frozen"
    assert bench["n_questions"] == 40
    assert bench["M6_BOM_DEPTH"] == 10
    assert bench["world_freeze_aggregate_sha256"] == world["aggregate_sha256"]
    assert bench["benchmark_aggregate_sha256"] != world["aggregate_sha256"]


@pytest.mark.skipif(
    not (DEV / "observable_sources").exists(),
    reason="M5 regenerated sources not built",
)
def test_a_corpus_has_no_construction_cards():
    units = build_raw_source_corpus(
        sources_root=DEV / "observable_sources",
        documents_dir=M5 / "development" / "documents",
        catalog_path=M5 / "development" / "item_catalog.json",
    )
    assert units
    blob = "\n".join(u.embedding_text for u in units)
    assert "KNOWLEDGE_CARD" not in blob
    assert "DISPOSITION" not in blob
    assert any(u.unit_type == "document" for u in units)
    assert any(u.unit_type == "catalog_entry" for u in units)
    assert any("SOURCE procurement" in u.embedding_text for u in units)


def test_b_corpus_marks_non_accepted_assertions():
    units = build_canonical_corpus(
        combined_graph_dir=M5 / "development" / "combined_graph",
        provenance_path=M5 / "development" / "provenance" / "combined_provenance_bundle.json",
        catalog_path=M5 / "development" / "item_catalog.json",
    )
    assertions = [u for u in units if u.unit_type == "assertion_card"]
    assert assertions
    assert any("EPISTEMIC_STATUS non_accepted" in u.embedding_text for u in assertions)
    assert any(u.unit_type == "fact_card" for u in units)
    assert any(u.unit_type == "entity_card" for u in units)
    assert not any("SOURCE erp\nRECORD_TYPE" in u.embedding_text for u in units)


def test_assemble_has_empty_computed_results_and_budget():
    units = [
        RagUnit(
            unit_id="A:document:GDOC001",
            system_id="A",
            unit_type="document",
            embedding_text="SOURCE narrative_document\nDOCUMENT_ID GDOC001\nTEXT:\nhello " + ("x" * 200),
            source_ids=["GDOC001"],
            metadata={"unit_type": "document", "source_ids": ["GDOC001"]},
        )
    ]
    rng = np.random.default_rng(0)
    vecs = [rng.normal(size=8).tolist()]
    coll = build_collection(
        units,
        vecs,
        model="test",
        dimensions=8,
        representation_version="test",
    )
    hits, _ = retrieve_units(
        coll,
        question="What happened in GDOC001?",
        query_vector=vecs[0],
        top_k=12,
        lexical_exact_id_boost=True,
    )
    assembled, registry, diag = assemble_from_text_hits(
        question="What happened in GDOC001?",
        system_id="A",
        collection=coll,
        hits=hits,
        max_context_tokens=3500,
    )
    assert assembled.computed_results == {}
    assert diag["computed_results_empty"] is True
    assert diag["used_tokens"] <= 3500
    assert registry.entries
    assert "GDOC001" in extract_query_ids("What happened in GDOC001?")
