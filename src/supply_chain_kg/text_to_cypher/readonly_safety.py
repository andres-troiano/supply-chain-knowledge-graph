"""Neo4j Community Edition read-only safeguards for Text-to-Cypher (M5.2).

Community Edition does not provide per-user RBAC. Available layers:

1. Restricted Cypher subset validator (application).
2. EXPLAIN + ResultSummary.query_type == 'r' (driver/server).
3. Driver session default_access_mode=READ / execute_read.
4. Optional server-wide read-only mode via Neo4j config
   ``server.databases.default_to_read_only=true`` (requires restart;
   affects the entire DBMS instance).

Live model-generated query execution remains gated by
``ExecutionLimits.allow_live_generated_execution`` until the owner reviews
these safeguards.
"""

from __future__ import annotations

from typing import Any

from neo4j import Session
from neo4j.exceptions import ClientError, Neo4jError


def probe_server_readonly(session: Session) -> dict[str, Any]:
    """Best-effort probe of whether writes are rejected by the server."""
    report: dict[str, Any] = {
        "write_probe": "not_run",
        "write_rejected": None,
        "error": None,
        "notes": [
            "Neo4j Community 5.26.4: enable server.databases.default_to_read_only=true "
            "on a disposable/test instance after materialization for DB-level enforcement.",
            "Do not enable read-only on the shared development database without owner approval.",
        ],
    }
    try:
        session.run(
            "CREATE ( __t2c_ro_probe:__TextToCypherReadOnlyProbe {id: $id} ) RETURN 1",
            id="__t2c_probe__",
        ).consume()
        # If we got here, DB is writable — clean up probe node
        try:
            session.run(
                "MATCH (n:__TextToCypherReadOnlyProbe {id: $id}) DETACH DELETE n",
                id="__t2c_probe__",
            ).consume()
        except Neo4jError:
            pass
        report["write_probe"] = "allowed"
        report["write_rejected"] = False
    except ClientError as exc:
        report["write_probe"] = "rejected"
        report["write_rejected"] = True
        report["error"] = f"{exc.code}:{exc.message}"
    except Neo4jError as exc:
        report["write_probe"] = "error"
        report["error"] = f"{exc.code}:{exc.message}"
    return report


READONLY_COMPOSE_SNIPPET = """
# Disposable read-only overlay for neo4j-test (owner-approved verification only).
# After materializing the M5.0 graph, restart neo4j-test with:
#
#   environment:
#     NEO4J_server_databases_default__to__read__only: "true"
#
# Then confirm CREATE fails via probe_server_readonly().
# Do not apply this to the development database (7687) during normal work.
""".strip()
