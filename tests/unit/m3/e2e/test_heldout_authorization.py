"""F9: centralized held-out authorization across extract/construct/e2e entry points."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.e2e.protocol import (
    FROZEN_PROTOCOL_SHA256,
    assert_heldout_access,
    load_authorization,
    load_protocol,
    protocol_hash,
)


def test_non_heldout_always_allowed_without_flag() -> None:
    out = assert_heldout_access("development", allow_heldout_eval=False)
    assert out["heldout"] is False
    out2 = assert_heldout_access("fixture", allow_heldout_eval=False)
    assert out2["heldout"] is False


def test_heldout_refused_without_cli_flag() -> None:
    with pytest.raises(PermissionError, match="--allow-heldout-eval"):
        assert_heldout_access("heldout_test", allow_heldout_eval=False)


def test_heldout_refused_when_authorization_missing() -> None:
    with patch(
        "supply_chain_kg.evaluation.e2e.protocol.load_authorization",
        return_value=None,
    ):
        with pytest.raises(PermissionError, match="Phase B authorization"):
            assert_heldout_access("heldout_test", allow_heldout_eval=True)


def test_heldout_refused_when_authorization_inactive() -> None:
    inactive = {
        "status": "revoked",
        "heldout_execution_authorized": True,
        "paid_api_authorized": True,
        "frozen_protocol_sha256": FROZEN_PROTOCOL_SHA256,
    }
    with patch(
        "supply_chain_kg.evaluation.e2e.protocol.load_authorization",
        return_value=inactive,
    ):
        with pytest.raises(PermissionError, match="Phase B authorization"):
            assert_heldout_access("heldout_test", allow_heldout_eval=True)


def test_heldout_refused_on_protocol_hash_mismatch() -> None:
    with pytest.raises(PermissionError, match="Protocol hash mismatch"):
        assert_heldout_access(
            "heldout_test",
            allow_heldout_eval=True,
            expected_protocol_sha256="0" * 64,
        )


def test_heldout_refused_when_auth_pins_different_protocol() -> None:
    auth = dict(load_authorization() or {})
    auth["frozen_protocol_sha256"] = "1" * 64
    auth["status"] = "authorized"
    with patch(
        "supply_chain_kg.evaluation.e2e.protocol.load_authorization",
        return_value=auth,
    ):
        with pytest.raises(PermissionError, match="Authorization file protocol hash"):
            assert_heldout_access("heldout_test", allow_heldout_eval=True)


def test_paid_heldout_requires_paid_flag_and_auth() -> None:
    with pytest.raises(PermissionError, match="--allow-paid-api"):
        assert_heldout_access(
            "heldout_test",
            allow_heldout_eval=True,
            require_paid=True,
            allow_paid_api=False,
            expected_protocol_sha256=FROZEN_PROTOCOL_SHA256,
        )


def test_valid_heldout_offline_authorization() -> None:
    """Valid offline held-out path (no paid). Matches historical e2e run-offline gate."""
    auth = load_authorization()
    assert auth is not None
    assert auth["status"] == "authorized"
    assert auth["frozen_protocol_sha256"] == protocol_hash() == FROZEN_PROTOCOL_SHA256
    out = assert_heldout_access(
        "heldout_test",
        allow_heldout_eval=True,
        require_paid=False,
        expected_protocol_sha256=FROZEN_PROTOCOL_SHA256,
    )
    assert out["heldout"] is True
    assert out["paid"] is False
    assert out["authorization_source"] == "phase_b_authorization_file"


def test_valid_paid_heldout_authorization() -> None:
    out = assert_heldout_access(
        "heldout_test",
        allow_heldout_eval=True,
        require_paid=True,
        allow_paid_api=True,
        expected_protocol_sha256=FROZEN_PROTOCOL_SHA256,
    )
    assert out["heldout"] is True
    assert out["paid"] is True


def test_extract_cli_refuse_helper_uses_central_gate() -> None:
    from supply_chain_kg.evaluation.extraction.benchmark import _refuse_heldout

    with pytest.raises(SystemExit):
        _refuse_heldout("heldout_test", allow_heldout_eval=False)
    # With flag + live Phase B auth, offline held-out is permitted (no paid).
    _refuse_heldout("heldout_test", allow_heldout_eval=True)


def test_construct_cli_refuse_helper_uses_central_gate() -> None:
    from supply_chain_kg.evaluation.construction.benchmark import _refuse_heldout

    with pytest.raises(SystemExit):
        _refuse_heldout("heldout_test", allow=False)
    _refuse_heldout("heldout_test", allow=True)


def test_historical_auth_evidence_vs_enforcement_gap() -> None:
    """Document confirmed historical path vs audit-discovered CLI gap.

    Confirmed: Phase B authorization file exists, pins frozen protocol hash,
    and e2e run-offline historically double-gated (CLI + auth file).
    Gap (remediated): extract/construct CLIs previously checked only the CLI flag.
    """
    auth_path = REPO_ROOT / "configs" / "m3.4_phase_b_authorization.json"
    auth = json.loads(auth_path.read_text(encoding="utf-8"))
    proto = load_protocol()
    assert proto["heldout_execution_authorized"] is False
    assert proto["paid_api_authorized"] is False
    assert auth["heldout_execution_authorized"] is True
    assert auth["paid_api_authorized"] is True
    assert auth["frozen_protocol_sha256"] == FROZEN_PROTOCOL_SHA256
    heldout_run = REPO_ROOT / "extraction_output" / "runs" / "l2_heldout_m34"
    assert heldout_run.exists(), "historical held-out extraction archive must remain"
