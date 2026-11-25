"""Unit tests for M5.0 Stage A dataset generation (offline, no paid APIs)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supply_chain_kg.evaluation.generator import generate_world
from supply_chain_kg.evaluation.m5_world.aliases import build_item_aliases
from supply_chain_kg.evaluation.m5_world.config import M5_DEV_CONFIG
from supply_chain_kg.evaluation.m5_world.coverage import (
    apply_source_coverage,
    build_source_coverage,
)
from supply_chain_kg.evaluation.m5_world.documents import generate_documentary_corpus
from supply_chain_kg.evaluation.m5_world.topology import (
    analyze_topology,
    enrich_topology,
    needs_topology_extension,
)
from supply_chain_kg.knowledge_extraction.evidence import validate_evidence_against_text
from supply_chain_kg.validation import validate_dataset

from random import Random


@pytest.fixture(scope="module")
def small_world():
    # Use the real M5 config but tests should stay fast; generate once per module.
    return generate_world(M5_DEV_CONFIG)


def test_m5_config_namespace_independent():
    assert M5_DEV_CONFIG.id_prefix == "G"
    assert M5_DEV_CONFIG.seed == 20261125
    assert M5_DEV_CONFIG.partition == "development"


def test_generate_world_valid(small_world):
    result = validate_dataset(small_world.canonical)
    assert not result.errors
    assert small_world.canonical.suppliers
    assert len(small_world.sources.procurement.sourcing) == len(small_world.canonical.produces)


def test_topology_extension_creates_converging_paths(small_world):
    before = analyze_topology(small_world.canonical)
    if needs_topology_extension(before):
        enriched, meta = enrich_topology(small_world, seed=99, n_families=12)
        assert meta.get("applied") is True
        after = analyze_topology(enriched.canonical)
        assert after.n_multi_path_item_order_pairs >= 5
        assert after.n_used_in > before.n_used_in
        # ERP BOM stays consistent with canonical USED_IN
        assert len(enriched.sources.erp.bom) == len(enriched.canonical.used_in)
        validate_dataset(enriched.canonical).raise_if_invalid()


def test_source_coverage_withholds_observations(small_world):
    coverage = build_source_coverage(
        small_world, seed=1, n_doc_only_produces=10, n_doc_only_incidents=8, n_corroboration=10
    )
    observable = apply_source_coverage(small_world, coverage)
    assert len(observable.sources.procurement.sourcing) == len(
        small_world.sources.procurement.sourcing
    ) - len(coverage.documentary_only_produces)
    assert len(observable.sources.risk.incidents) == len(
        small_world.sources.risk.incidents
    ) - len(coverage.documentary_only_incident_ids)
    # Reference unchanged
    assert len(observable.ground_truth.reference_dataset.produces) == len(
        small_world.canonical.produces
    )
    assert len(observable.ground_truth.reference_dataset.incidents) == len(
        small_world.canonical.incidents
    )


def test_documentary_corpus_evidence_spans(small_world):
    world = small_world
    before = analyze_topology(world.canonical)
    if needs_topology_extension(before):
        world, _ = enrich_topology(world, seed=99, n_families=8)
    coverage = build_source_coverage(world, seed=2, n_doc_only_produces=8, n_doc_only_incidents=6)
    aliases = build_item_aliases(world.canonical, Random(3))
    corpus = generate_documentary_corpus(
        reference=world.canonical,
        coverage=coverage,
        item_aliases=aliases,
        seed=4,
        target_documents=40,
    )
    assert 35 <= len(corpus.documents) <= 40
    by_id = {b.extraction.document_id: b for b in corpus.bundles}
    for doc in corpus.documents:
        bundle = by_id[doc.document_id]
        for assertion in bundle.extraction.assertions:
            for span in assertion.evidence_spans:
                issues = validate_evidence_against_text(doc.text, span)
                assert not issues, (doc.document_id, span.quote, issues)


def test_frozen_dataset_artifacts_if_present():
    root = Path("data/m5_world")
    if not (root / "FREEZE.json").exists():
        pytest.skip("M5 world not built")
    freeze = json.loads((root / "FREEZE.json").read_text(encoding="utf-8"))
    assert freeze.get("stage") in {"A", "A+B_preflight", "B_pilot", "B_full", "M5.0_closed"}
    runtime_ann = root / "development" / "annotations"
    assert not runtime_ann.exists()
    docs = list((root / "development" / "documents").glob("*.json"))
    assert len(docs) >= 100
    assert (root / "development" / "base_graph" / "suppliers.csv").exists()
    assert (root / "reference" / "annotations").exists()
    assert (root / "structured" / "reconstruction_report.json").exists()
    # No unsupported AFFECTS corroboration gold after Stage B preflight
    for path in (root / "reference" / "annotations").glob("*.json"):
        bundle = json.loads(path.read_text(encoding="utf-8"))
        assert "corroboration_affects" not in bundle["extraction"].get("scenarios", [])


def test_planner_omits_affects_corroboration_and_uses_missing_lead_time(small_world):
    from supply_chain_kg.evaluation.m5_world.documents.scenarios import plan_scenarios

    world = small_world
    before = analyze_topology(world.canonical)
    if needs_topology_extension(before):
        world, _ = enrich_topology(world, seed=99, n_families=8)
    coverage = build_source_coverage(world, seed=2, n_doc_only_produces=8, n_doc_only_incidents=6)
    aliases = build_item_aliases(world.canonical, Random(3))
    scenarios = plan_scenarios(
        reference=world.canonical,
        coverage=coverage,
        rng=Random(4),
        target_documents=40,
        item_aliases=aliases,
    )
    assert not any("corroboration_affects" in sc.scenarios for sc in scenarios)
    for sc in scenarios:
        if "unknown_lead_time" not in sc.scenarios:
            continue
        for assertion in sc.assertions:
            if assertion.predicate.value == "PRODUCES":
                assert assertion.attributes.get("lead_time_status") == "missing"
