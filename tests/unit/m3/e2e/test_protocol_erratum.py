"""F2/F8: protocol erratum + construction hash verification for future protocols."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.e2e.protocol import (
    FROZEN_PROTOCOL_SHA256,
    load_protocol,
    protocol_hash,
    verify_construction_config_hash,
    verify_frozen_configs,
)

ERRATUM = REPO_ROOT / "configs" / "m3.4_protocol_erratum_1.0.0.json"
CFG_110 = REPO_ROOT / "configs" / "m3.3_frozen_construction_config_1.1.0.json"


def test_frozen_protocol_hash_unchanged() -> None:
    assert protocol_hash() == FROZEN_PROTOCOL_SHA256
    assert verify_frozen_configs() == []


def test_erratum_documents_retrospective_vs_frozen() -> None:
    err = json.loads(ERRATUM.read_text(encoding="utf-8"))
    assert err["does_not_replace_frozen_protocol"] is True
    assert err["frozen_protocol_sha256"] == FROZEN_PROTOCOL_SHA256
    frozen = err["contemporaneously_frozen"]
    assert frozen["construction_config_sha256_was_pinned_in_protocol"] is False
    retro = err["documented_retrospectively_by_audit"]
    actual = hashlib.sha256(CFG_110.read_bytes()).hexdigest()
    assert retro["construction_config_1_1_0_sha256"] == actual
    assert retro["heldout_effective_max_retries_per_document"] == 1
    assert retro["heldout_retries_consumed"] == 0
    assert retro["x4_alignment_policy"]["policy"] == "relaxed_first_then_strict_overlay"
    assert "originally_named_in_frozen_protocol" in retro["x4_alignment_policy"]
    assert retro["x4_alignment_policy"]["originally_named_in_frozen_protocol"] is False


def test_verify_construction_config_hash_detects_modification() -> None:
    actual = hashlib.sha256(CFG_110.read_bytes()).hexdigest()
    verify_construction_config_hash(CFG_110, expected_sha256=actual)
    with pytest.raises(ValueError, match="construction_config_hash_mismatch"):
        verify_construction_config_hash(CFG_110, expected_sha256="0" * 64)


def test_future_protocol_enforces_construction_sha_when_present() -> None:
    proto = load_protocol()
    # Frozen protocol omits sha256 — no construction hash error today.
    assert "sha256" not in proto["construction_config"] or not proto["construction_config"].get(
        "sha256"
    )
    assert verify_frozen_configs(proto) == []

    mutated = json.loads(json.dumps(proto))
    mutated["construction_config"]["sha256"] = "0" * 64
    errors = verify_frozen_configs(mutated)
    assert any("construction_config_hash_mismatch" in e for e in errors)


def test_modified_construction_file_fails_when_pinned() -> None:
    proto = load_protocol()
    actual = hashlib.sha256(CFG_110.read_bytes()).hexdigest()
    mutated = json.loads(json.dumps(proto))
    mutated["construction_config"]["sha256"] = actual
    assert verify_frozen_configs(mutated) == []

    # Simulate a byte change by pointing expected hash at a wrong digest while
    # keeping the path (detect modified config relative to pin).
    mutated["construction_config"]["sha256"] = "a" * 64
    errors = verify_frozen_configs(mutated)
    assert any("construction_config_hash_mismatch" in e for e in errors)
