"""Unit tests for destructive-operation safety (no Neo4j connection)."""

from __future__ import annotations

import pytest

from supply_chain_kg.config import Settings
from supply_chain_kg.safety import (
    UnsafeTestTargetError,
    assert_approved_test_settings,
    parse_bolt_uri,
)


def _settings(**overrides: str) -> Settings:
    base = {
        "NEO4J_URI": "bolt://127.0.0.1:7688",
        "NEO4J_USER": "neo4j",
        "NEO4J_PASSWORD": "changeme-test-password",
        "NEO4J_DATABASE": "neo4j",
    }
    base.update(overrides)
    return Settings(**base)


def test_approved_test_configuration_accepted() -> None:
    target = assert_approved_test_settings(_settings())
    assert target.host == "127.0.0.1"
    assert target.port == 7688


def test_localhost_alias_accepted() -> None:
    target = assert_approved_test_settings(_settings(NEO4J_URI="bolt://localhost:7688"))
    assert target.host == "localhost"
    assert target.port == 7688


def test_reject_development_port_7687() -> None:
    with pytest.raises(UnsafeTestTargetError, match="7687"):
        assert_approved_test_settings(_settings(NEO4J_URI="bolt://127.0.0.1:7687"))


def test_reject_remote_host_with_test_port() -> None:
    with pytest.raises(UnsafeTestTargetError, match="Host"):
        assert_approved_test_settings(_settings(NEO4J_URI="bolt://evil.example.com:7688"))


def test_reject_port_17688() -> None:
    with pytest.raises(UnsafeTestTargetError, match="17688"):
        assert_approved_test_settings(_settings(NEO4J_URI="bolt://127.0.0.1:17688"))


def test_reject_7688_only_in_unrelated_uri_fragment() -> None:
    # Would have matched the old substring check ("7688" in uri).
    with pytest.raises(UnsafeTestTargetError):
        assert_approved_test_settings(
            _settings(NEO4J_URI="bolt://127.0.0.1:7687?note=7688")
        )


def test_reject_unexpected_database_name() -> None:
    with pytest.raises(UnsafeTestTargetError, match="Database"):
        assert_approved_test_settings(_settings(NEO4J_DATABASE="system"))


def test_reject_missing_explicit_port() -> None:
    with pytest.raises(UnsafeTestTargetError, match="explicit port"):
        parse_bolt_uri("bolt://127.0.0.1")


def test_reject_embedded_credentials() -> None:
    with pytest.raises(UnsafeTestTargetError, match="credentials"):
        parse_bolt_uri("bolt://neo4j:secret@127.0.0.1:7688")
