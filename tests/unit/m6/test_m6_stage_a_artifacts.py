"""Checks against generated M6 Stage A artifacts (skip if world absent)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.integration.adapters import load_heterogeneous_sources
from supply_chain_kg.validation import validate_dataset

M6_ROOT = REPO_ROOT / "data" / "m6_world"


pytestmark = pytest.mark.skipif(
    not (M6_ROOT / "FREEZE.json").exists(),
    reason="M6 Stage A world not generated",
)


def test_m6_stage_a_isolation_and_prefix():
    freeze = json.loads((M6_ROOT / "FREEZE.json").read_text(encoding="utf-8"))
    assert freeze["world_version"] == "m6.0-world-1.0.0"
    assert freeze["stage"] == "A"
    assert freeze["paid_extraction_executed"] is False
    docs = list((M6_ROOT / "development" / "documents").glob("EDOC*.json"))
    assert len(docs) == 110
    assert not (M6_ROOT / "development" / "annotations").exists()
    assert (M6_ROOT / "reference" / "ground_truth_mappings.json").exists()
    assert not (M6_ROOT / "development" / "ground_truth_mappings.json").exists()


def test_m6_observable_sources_round_trip():
    sources = load_heterogeneous_sources(M6_ROOT / "structured" / "observable_sources")
    counts = json.loads(
        (M6_ROOT / "structured" / "observable_source_counts.json").read_text(encoding="utf-8")
    )
    assert len(sources.procurement.sourcing) == counts["procurement_sourcing"]
    assert len(sources.risk.incidents) == counts["risk_incidents"]
    assert len(sources.erp.bom) == counts["erp_bom"]


def test_m6_reference_integrity():
    ds = load_dataset(M6_ROOT / "reference" / "reference_world")
    result = validate_dataset(ds)
    assert not result.errors
    assert ds.suppliers
    assert all(s.id.startswith("E") for s in ds.suppliers)


def test_m6_ledger_plan_is_m6_not_m5():
    plan = json.loads(
        (M6_ROOT / "reports" / "extraction_runner_plan.json").read_text(encoding="utf-8")
    )
    assert "m6_usage_ledger" in plan["ledger_path"]
    assert "m5_usage_ledger" not in plan["ledger_path"]
