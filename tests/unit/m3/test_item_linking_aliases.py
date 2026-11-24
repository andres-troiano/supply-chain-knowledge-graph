"""F7: item identifier alias policy (construction 1.1.0 vs 1.2.0)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_construction.item_linking import (
    ItemCatalogEntry,
    collect_identifier_aliases,
    resolve_item,
)
from supply_chain_kg.knowledge_construction.models import (
    ITEM_LINKING_VERSION_1_0_0,
    ITEM_LINKING_VERSION_1_1_0,
    ResolutionStatus,
)

CATALOG = [
    ItemCatalogEntry("ITM-1", "Drive Unit", "ITM-1", ("Unit",)),
    ItemCatalogEntry("ITM-2", "Logic Board", "ITM-2", ("Board",)),
    ItemCatalogEntry("ITM-3", "Spare Board", None, ("Board",)),
]

CFG_110 = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.1.0.json"
CFG_120 = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.2.0.json"
CFG_110_SHA = "d7bf992b2aba277eea8ce28ad61b6337340219e8276ed1caa3983f40528a02ce"
CFG_120_SHA = "1f29434494701c8abb52d5a5bb08fc23efbbff2c0f61810d2acfda29ab3c9c04"


def test_valid_product_code_v1_1() -> None:
    r = resolve_item(
        surface_form="x",
        extracted_attributes={"product_code": "ITM-1"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.ACCEPTED
    assert r.canonical_id == "ITM-1"
    assert r.reason == "explicit_code"


def test_valid_item_code_and_code() -> None:
    for key in ("item_code", "code"):
        for version in (ITEM_LINKING_VERSION_1_0_0, ITEM_LINKING_VERSION_1_1_0):
            r = resolve_item(
                surface_form="x",
                extracted_attributes={key: "ITM-2"},
                entries=CATALOG,
                linking_version=version,
            )
            assert r.status == ResolutionStatus.ACCEPTED
            assert r.canonical_id == "ITM-2"


def test_multiple_agreeing_aliases_v1_1() -> None:
    r = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={
            "item_code": "ITM-1",
            "code": "ITM-1",
            "product_code": "itm-1",
            "name": "Drive Unit",
        },
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.ACCEPTED
    assert r.canonical_id == "ITM-1"


def test_conflicting_aliases_v1_1() -> None:
    r = resolve_item(
        surface_form="x",
        extracted_attributes={"item_code": "ITM-1", "product_code": "ITM-2"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.UNRESOLVED
    assert r.reason == "conflicting_identifier_aliases"
    assert r.canonical_id is None


def test_unknown_code_no_name_fallback() -> None:
    r = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={"product_code": "ITM-UNKNOWN", "name": "Drive Unit"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.UNRESOLVED
    assert r.reason == "explicit_code_invalid"
    assert r.canonical_id is None


def test_missing_code_falls_back_to_unique_name() -> None:
    r = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={"name": "Drive Unit"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.ACCEPTED
    assert r.canonical_id == "ITM-1"
    assert r.reason == "unique_name_or_alias"


def test_code_name_conflict() -> None:
    r = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={"product_code": "ITM-2", "name": "Drive Unit"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.UNRESOLVED
    assert r.reason == "conflicting_code_and_name"


def test_ambiguous_names() -> None:
    r = resolve_item(
        surface_form="Board",
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_1_0,
    )
    assert r.status == ResolutionStatus.AMBIGUOUS


def test_historical_v1_0_ignores_product_code() -> None:
    """Construction config 1.1.0 / item-link-1.0.0 must not read product_code."""
    r = resolve_item(
        surface_form="Unknown Surface",
        extracted_attributes={"product_code": "ITM-1"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_0_0,
    )
    # product_code ignored → no code → unknown name → unresolved
    assert r.status == ResolutionStatus.UNRESOLVED
    assert r.reason == "unknown_item"
    assert r.canonical_id is None

    # With unique name, name match still works (product_code still ignored)
    r2 = resolve_item(
        surface_form="Drive Unit",
        extracted_attributes={"product_code": "ITM-2", "name": "Drive Unit"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_0_0,
    )
    assert r2.status == ResolutionStatus.ACCEPTED
    assert r2.canonical_id == "ITM-1"
    assert r2.reason == "unique_name_or_alias"


def test_historical_v1_0_first_present_no_conflict_among_aliases() -> None:
    code, used, conflict = collect_identifier_aliases(
        {"item_code": "ITM-1", "code": "ITM-2"},
        version=ITEM_LINKING_VERSION_1_0_0,
    )
    assert conflict is None
    assert code == "ITM-1"
    assert used == {"item_code": "ITM-1"}


def test_construction_configs_version_and_hashes() -> None:
    assert hashlib.sha256(CFG_110.read_bytes()).hexdigest() == CFG_110_SHA
    assert hashlib.sha256(CFG_120.read_bytes()).hexdigest() == CFG_120_SHA
    c110 = json.loads(CFG_110.read_text(encoding="utf-8"))
    c120 = json.loads(CFG_120.read_text(encoding="utf-8"))
    assert c110["item_linking_version"] == ITEM_LINKING_VERSION_1_0_0
    assert c120["item_linking_version"] == ITEM_LINKING_VERSION_1_1_0
    assert c120["configuration_version"] == "m3.3-construction-config-1.2.0"


def test_default_resolve_item_preserves_historical_behavior() -> None:
    """Omitting linking_version must equal 1.0.0 (config ≤1.1.0)."""
    r_default = resolve_item(
        surface_form="x",
        extracted_attributes={"product_code": "ITM-1"},
        entries=CATALOG,
    )
    r_hist = resolve_item(
        surface_form="x",
        extracted_attributes={"product_code": "ITM-1"},
        entries=CATALOG,
        linking_version=ITEM_LINKING_VERSION_1_0_0,
    )
    assert r_default.status == r_hist.status == ResolutionStatus.UNRESOLVED
    assert r_default.reason == r_hist.reason == "unknown_item"
