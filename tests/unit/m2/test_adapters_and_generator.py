"""Source adapters, fixture identity separation, and generator reproducibility."""

from __future__ import annotations

import inspect

from supply_chain_kg.entity_resolution import resolver as resolver_mod
from supply_chain_kg.evaluation.generator import DEV_CONFIG, TEST_CONFIG, generate_world
from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
    write_m1_fixture,
)
from supply_chain_kg.integration.adapters import (
    assert_unique_source_ids,
    build_master_catalog,
    extract_matching_records,
    load_heterogeneous_sources,
)
from supply_chain_kg.validation import validate_dataset


def test_m1_fixture_roundtrip(tmp_path) -> None:
    root = write_m1_fixture(tmp_path / "fixture")
    loaded = load_heterogeneous_sources(root)
    assert_unique_source_ids(loaded)
    assert len(loaded.erp.suppliers) == 4
    assert len(loaded.procurement.vendors) == 5  # includes no-match
    assert len(loaded.risk.incidents) == 3


def test_identical_local_ids_across_systems_remain_distinct() -> None:
    # Ensure source_key includes system — same local id string different systems
    sources = build_m1_heterogeneous_sources()
    records = extract_matching_records(sources)
    keys = [r.source_key for r in records]
    assert len(keys) == len(set(keys))


def test_master_catalog_does_not_include_ground_truth_mappings() -> None:
    sources = build_m1_heterogeneous_sources()
    catalog = build_master_catalog(sources.erp)
    # Catalog only has canonical ERP ids
    assert all(c.canonical_id.startswith(("SUP-", "FAC-")) for c in catalog)


def test_generator_deterministic() -> None:
    a = generate_world(DEV_CONFIG)
    b = generate_world(DEV_CONFIG)
    assert a.metadata["content_fingerprint"] == b.metadata["content_fingerprint"]
    assert len(a.canonical.suppliers) == len(b.canonical.suppliers)
    assert [s.id for s in a.canonical.suppliers] == [s.id for s in b.canonical.suppliers]


def test_dev_test_identity_separation() -> None:
    dev = generate_world(DEV_CONFIG)
    test = generate_world(TEST_CONFIG)
    assert validate_dataset(dev.canonical).ok
    assert validate_dataset(test.canonical).ok
    dev_ids = {s.id for s in dev.canonical.suppliers} | {
        f.id for f in dev.canonical.facilities
    }
    test_ids = {s.id for s in test.canonical.suppliers} | {
        f.id for f in test.canonical.facilities
    }
    assert not (dev_ids & test_ids)
    assert all(i.startswith("D") for i in dev_ids)
    assert all(i.startswith("T") for i in test_ids)


def test_opaque_source_ids_not_canonical() -> None:
    world = generate_world(DEV_CONFIG)
    for vendor in world.sources.procurement.vendors:
        assert not vendor.vendor_id.startswith("DSUP-")
        assert vendor.vendor_id.startswith("PV-")
    for site in world.sources.procurement.sites:
        assert site.site_id.startswith("PS-")


def test_resolver_module_does_not_import_ground_truth() -> None:
    source = inspect.getsource(resolver_mod)
    assert "evaluation.ground_truth" not in source
    assert "EvaluationGroundTruth" not in source


def test_ground_truth_resolvable_vs_no_match() -> None:
    gt = build_m1_ground_truth()
    resolvable = gt.resolvable_keys()
    assert ("procurement", "supplier", "PV-89999") not in resolvable
    assert ("procurement", "supplier", "PV-88101") in resolvable
