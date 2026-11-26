"""Focused tests: M6 paths must not resolve to M5 defaults."""

from __future__ import annotations

from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.m5_world.world_spec import m5_world_spec, resolve_world_spec
from supply_chain_kg.evaluation.m6_world.config import (
    M6_DEV_CONFIG,
    M6_WORLD_SPEC,
    default_m6_root,
)


def test_m6_seeds_and_prefix_distinct_from_m5():
    m5 = m5_world_spec()
    assert M6_WORLD_SPEC.generator_config.seed != m5.generator_config.seed
    assert M6_WORLD_SPEC.generator_config.id_prefix == "E"
    assert m5.generator_config.id_prefix == "G"
    assert M6_WORLD_SPEC.document_id_prefix == "EDOC"
    assert m5.document_id_prefix == "GDOC"
    assert M6_DEV_CONFIG.n_items == m5.generator_config.n_items


def test_m6_root_and_ledger_not_m5():
    m5 = m5_world_spec()
    assert default_m6_root() == REPO_ROOT / "data" / "m6_world"
    assert default_m6_root() != m5.default_root()
    assert M6_WORLD_SPEC.ledger_rel == "extraction_output/m6_usage_ledger.json"
    assert M6_WORLD_SPEC.ledger_path() != m5.ledger_path()
    assert M6_WORLD_SPEC.extraction_out_rel == "extraction_output/m6_full"
    assert "m5_world" not in str(M6_WORLD_SPEC.archive_dir())
    assert M6_WORLD_SPEC.archive_dir().parts[-3] == "m6_world"


def test_resolve_world_spec_by_root_name():
    m5_root = REPO_ROOT / "data" / "m5_world"
    m6_root = REPO_ROOT / "data" / "m6_world"
    assert resolve_world_spec(m5_root).dataset_root_name == "m5_world"
    assert resolve_world_spec(m6_root).dataset_root_name == "m6_world"
    assert resolve_world_spec(m6_root).ledger_rel.startswith("extraction_output/m6_")


def test_m6_build_entrypoint_refuses_m5_root(tmp_path: Path):
    from supply_chain_kg.evaluation.m6_world.build import main

    fake_m5 = tmp_path / "m5_world"
    fake_m5.mkdir()
    with pytest.raises(SystemExit) as exc:
        main(["--root", str(fake_m5), "--force"])
    assert "Refusing" in str(exc.value)


def test_stage_b_ledger_helper_selects_m6():
    from supply_chain_kg.evaluation.m5_world.stage_b import _ledger_for_world

    path, rel = _ledger_for_world(REPO_ROOT / "data" / "m6_world")
    assert rel == "extraction_output/m6_usage_ledger.json"
    assert path.name == "m6_usage_ledger.json"
    path5, rel5 = _ledger_for_world(REPO_ROOT / "data" / "m5_world")
    assert rel5 == "extraction_output/m5_usage_ledger.json"
