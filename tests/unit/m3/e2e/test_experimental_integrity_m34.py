"""Experimental integrity gates for M3.4."""

from __future__ import annotations

import pytest

from supply_chain_kg.evaluation.e2e.protocol import (
    assert_paid_allowed,
    assert_partition_allowed,
    load_protocol,
    protocol_hash,
    verify_frozen_configs,
)


def test_protocol_loads_and_verifies() -> None:
    proto = load_protocol()
    assert proto["protocol_version"].startswith("m3.4-")
    assert proto["heldout_execution_authorized"] is False
    assert proto["paid_api_authorized"] is False
    assert proto["experimental_matrix"]["X4"]["included"] is True
    errors = verify_frozen_configs(proto)
    assert errors == []
    assert len(protocol_hash()) == 64


def test_heldout_refused_before_authorization() -> None:
    with pytest.raises(PermissionError):
        assert_partition_allowed("heldout_test")
    assert_partition_allowed("development")
    assert_partition_allowed("fixture")


def test_paid_refused_by_default() -> None:
    with pytest.raises(PermissionError):
        assert_paid_allowed()


def test_x4_rationale_present() -> None:
    proto = load_protocol()
    x4 = proto["experimental_matrix"]["X4"]
    assert "aligned_oracle_partial" in x4["linking"]
    assert "align" in x4["rationale"].lower()
