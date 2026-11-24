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
    # Immutable protocol keeps authorization flags false.
    assert proto["heldout_execution_authorized"] is False
    assert proto["paid_api_authorized"] is False
    assert proto["experimental_matrix"]["X4"]["included"] is True
    errors = verify_frozen_configs(proto)
    assert errors == []
    assert protocol_hash() == (
        "a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d"
    )


def test_heldout_and_paid_gates_use_separate_authorization() -> None:
    from supply_chain_kg.evaluation.e2e.protocol import (
        DEFAULT_AUTHORIZATION_PATH,
        effective_authorization,
    )

    # Fixture/development always allowed.
    assert_partition_allowed("development")
    assert_partition_allowed("fixture")
    auth = effective_authorization()
    if DEFAULT_AUTHORIZATION_PATH.exists() and auth["heldout_execution_authorized"]:
        assert_partition_allowed("heldout_test")
        assert_paid_allowed()
        assert auth["authorization_source"] == "phase_b_authorization_file"
    else:
        with pytest.raises(PermissionError):
            assert_partition_allowed("heldout_test")
        with pytest.raises(PermissionError):
            assert_paid_allowed()


def test_x4_rationale_present() -> None:
    proto = load_protocol()
    x4 = proto["experimental_matrix"]["X4"]
    assert "aligned_oracle_partial" in x4["linking"]
    assert "align" in x4["rationale"].lower()
