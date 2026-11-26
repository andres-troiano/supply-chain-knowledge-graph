"""Lightweight checks for M6.1 proposed R-source helpers (skip if world absent)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.m6_world.benchmark.r_source import (
    M6_BOM_DEPTH,
    load_structured_r_source,
    pending_order_exposure,
)
from supply_chain_kg.relational_baseline import (
    load_sqlite_from_dataset,
    pending_order_exposure_sql,
)

M6 = REPO_ROOT / "data" / "m6_world"
BENCH = M6 / "reference" / "benchmark"

pytestmark = pytest.mark.skipif(
    not (BENCH / "proposed_questions.json").exists(),
    reason="M6 proposed benchmark not built",
)


def test_m6_bom_depth_constant():
    assert M6_BOM_DEPTH == 10


def test_structured_r_source_q4_matches_relational_baseline():
    ds = load_structured_r_source(M6)
    assert len(ds.produces) == 210  # 230 ref − 20 documentary-only
    py = pending_order_exposure(ds, "EINC-001", M6_BOM_DEPTH)
    conn = load_sqlite_from_dataset(ds)
    sql = sorted(
        r["order_id"] for r in pending_order_exposure_sql(conn, "EINC-001", M6_BOM_DEPTH)
    )
    conn.close()
    assert py == sql
    assert len(py) == 23


def test_benchmark_artifacts_under_reference_only():
    proposed = json.loads((BENCH / "proposed_questions.json").read_text(encoding="utf-8"))
    assert proposed["frozen"] is False
    assert len(proposed["questions"]) == 40
    # Runtime tree must not contain benchmark answers
    assert not (M6 / "development" / "benchmark").exists()
    assert not list((M6 / "development").rglob("*proposed_questions*"))


def test_runtime_documents_lack_gold_mappings():
    assert not (M6 / "development" / "ground_truth_mappings.json").exists()
    assert not (M6 / "development" / "annotations").exists()
    assert (M6 / "reference" / "ground_truth_mappings.json").exists()
