"""Fail-closed guards for destructive Neo4j operations in local tests.

Protection guarantees
---------------------
Destructive graph cleanup is permitted only when *all* of the following hold:

1. URI scheme is ``bolt`` or ``neo4j`` (not ``bolt+s`` to a remote, etc. for M1).
2. Host is exactly a local loopback address (``127.0.0.1`` or ``localhost``).
3. Port is exactly ``7688`` (Compose-mapped Bolt port for ``neo4j-test``).
4. Database name is exactly ``neo4j``.
5. Optional Docker identity checks (when enabled) confirm container
   ``sckg-neo4j-test`` publishes host port 7688 and mounts the test data volume.

These checks are intentionally fail-closed: any ambiguity rejects the operation
*before* any ``DETACH DELETE`` Cypher runs.

Remaining limitations
---------------------
- Guarantees apply to the configured target identity, not to concurrent writers
  remapping ports after the check.
- Docker inspection requires a reachable Docker daemon; when Docker is
  unavailable, callers that require Docker identity must fail closed.
- This module does not authorize wiping the development instance on port 7687.
- Application CLI must not expose unrestricted database wipe operations.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from urllib.parse import urlparse

from neo4j import Session

from supply_chain_kg.config import Settings

ALLOWED_TEST_HOSTS = frozenset({"127.0.0.1", "localhost"})
ALLOWED_TEST_SCHEMES = frozenset({"bolt", "neo4j"})
ALLOWED_TEST_PORT = 7688
ALLOWED_TEST_DATABASE = "neo4j"
EXPECTED_TEST_CONTAINER = "sckg-neo4j-test"
EXPECTED_TEST_VOLUME_SUBSTRING = "neo4j_test_data"


class UnsafeTestTargetError(ValueError):
    """Raised when a destructive operation targets a non-approved database."""


@dataclass(frozen=True)
class ParsedBoltTarget:
    scheme: str
    host: str
    port: int


def parse_bolt_uri(uri: str) -> ParsedBoltTarget:
    """Parse a Bolt/Neo4j URI into scheme, host, and port.

    Rejects URIs that are missing an explicit port or that embed credentials
    in ways that obscure the host/port identity check.
    """
    if not uri or not isinstance(uri, str):
        raise UnsafeTestTargetError("Neo4j URI must be a non-empty string")

    parsed = urlparse(uri)
    if parsed.scheme not in ALLOWED_TEST_SCHEMES:
        raise UnsafeTestTargetError(
            f"Unsupported or disallowed URI scheme {parsed.scheme!r}; "
            f"expected one of {sorted(ALLOWED_TEST_SCHEMES)}"
        )
    if not parsed.hostname:
        raise UnsafeTestTargetError(f"Neo4j URI is missing a host: {uri!r}")
    if parsed.port is None:
        raise UnsafeTestTargetError(
            f"Neo4j URI must include an explicit port: {uri!r}"
        )
    if parsed.username or parsed.password:
        raise UnsafeTestTargetError(
            "Neo4j URI must not embed credentials; pass auth separately"
        )
    return ParsedBoltTarget(scheme=parsed.scheme, host=parsed.hostname, port=parsed.port)


def assert_approved_test_settings(settings: Settings) -> ParsedBoltTarget:
    """Validate that settings identify the approved local test database.

    Does not open a network connection. Raises ``UnsafeTestTargetError`` on
    any mismatch (fail-closed).
    """
    target = parse_bolt_uri(settings.neo4j_uri)
    if target.host not in ALLOWED_TEST_HOSTS:
        raise UnsafeTestTargetError(
            f"Host {target.host!r} is not an approved local test host"
        )
    if target.port != ALLOWED_TEST_PORT:
        raise UnsafeTestTargetError(
            f"Port {target.port} is not the approved test Bolt port "
            f"{ALLOWED_TEST_PORT}"
        )
    if settings.neo4j_database != ALLOWED_TEST_DATABASE:
        raise UnsafeTestTargetError(
            f"Database {settings.neo4j_database!r} is not the approved test "
            f"database {ALLOWED_TEST_DATABASE!r}"
        )
    return target


def assert_docker_test_identity() -> None:
    """Confirm the local Docker test container and volume isolation.

    Fail-closed: any inspection error or mismatch raises
    ``UnsafeTestTargetError``. Does not mutate containers or volumes.
    """
    try:
        inspect = subprocess.run(
            [
                "docker",
                "inspect",
                EXPECTED_TEST_CONTAINER,
                "--format",
                "{{json .}}",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UnsafeTestTargetError(
            f"Unable to inspect Docker test container identity: {exc}"
        ) from exc

    if inspect.returncode != 0:
        raise UnsafeTestTargetError(
            f"Docker inspect failed for {EXPECTED_TEST_CONTAINER}: "
            f"{inspect.stderr.strip() or inspect.stdout.strip()}"
        )

    try:
        payload = json.loads(inspect.stdout)
    except json.JSONDecodeError as exc:
        raise UnsafeTestTargetError(
            "Docker inspect returned non-JSON output"
        ) from exc

    ports = payload.get("NetworkSettings", {}).get("Ports") or {}
    bolt_bindings = ports.get("7687/tcp") or []
    host_ports = {binding.get("HostPort") for binding in bolt_bindings}
    if str(ALLOWED_TEST_PORT) not in host_ports:
        raise UnsafeTestTargetError(
            f"Container {EXPECTED_TEST_CONTAINER} does not publish host port "
            f"{ALLOWED_TEST_PORT}; bindings={bolt_bindings!r}"
        )

    mounts = payload.get("Mounts") or []
    volume_names = [m.get("Name", "") for m in mounts if m.get("Type") == "volume"]
    if not any(EXPECTED_TEST_VOLUME_SUBSTRING in name for name in volume_names):
        raise UnsafeTestTargetError(
            f"Container {EXPECTED_TEST_CONTAINER} is not mounted on a "
            f"{EXPECTED_TEST_VOLUME_SUBSTRING!r} volume; mounts={volume_names!r}"
        )

    # Refuse if the same container also appears to bind the development Bolt port.
    if "7687" in host_ports:
        raise UnsafeTestTargetError(
            f"Container {EXPECTED_TEST_CONTAINER} unexpectedly publishes "
            "development host port 7687"
        )


def clear_test_graph(
    session: Session,
    settings: Settings,
    *,
    require_docker_identity: bool = True,
) -> None:
    """Delete all nodes/relationships only after approved-target checks pass.

    When ``require_docker_identity`` is True (default for integration tests),
    Docker container/volume identity is verified before Cypher runs.
    """
    assert_approved_test_settings(settings)
    if require_docker_identity:
        assert_docker_test_identity()
    session.run("MATCH (n) DETACH DELETE n").consume()
