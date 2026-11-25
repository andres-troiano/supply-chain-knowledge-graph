"""Controlled read-only Cypher execution (M5.2)."""

from __future__ import annotations

import re
import time
from typing import Any

from neo4j import READ_ACCESS, Session
from neo4j.exceptions import ClientError, Neo4jError, TransientError

from supply_chain_kg.text_to_cypher.models import (
    ExecutionLimits,
    ExecutionOutcome,
    ExecutionReport,
    ValidationOutcome,
    ValidationReport,
)
from supply_chain_kg.text_to_cypher.normalize import normalize_record, serialized_size

_LIMIT_RE = re.compile(r"\bLIMIT\b", re.IGNORECASE)


def execute_validated_query(
    session: Session,
    cypher: str,
    parameters: dict[str, Any],
    limits: ExecutionLimits,
    validation: ValidationReport,
    *,
    source_is_model_generated: bool = False,
) -> ExecutionReport:
    """Execute only after local + EXPLAIN validation accepted.

    Live model-generated queries require ``allow_live_generated_execution``.
    Hand-authored / simulated offline queries may execute under driver READ_ACCESS.
    """
    if validation.outcome is not ValidationOutcome.ACCEPTED:
        return ExecutionReport(
            outcome=ExecutionOutcome.NOT_EXECUTED,
            error=f"validation_not_accepted:{validation.outcome}",
        )
    if source_is_model_generated and not limits.allow_live_generated_execution:
        return ExecutionReport(
            outcome=ExecutionOutcome.NOT_EXECUTED,
            error=(
                "live_model_generated_execution_blocked: "
                "owner must review DB read-only safeguards and set "
                "allow_live_generated_execution=True"
            ),
        )

    generated_limit = bool(_LIMIT_RE.search(cypher))
    t0 = time.perf_counter()
    rows: list[dict[str, Any]] = []
    columns: list[str] = []
    truncated = False
    truncation_reason = None
    external_cap = False

    def _work(tx):
        nonlocal rows, columns, truncated, truncation_reason, external_cap
        result = tx.run(cypher, parameters)
        keys = list(result.keys())
        columns = keys
        count = 0
        for record in result:
            count += 1
            if count > limits.max_returned_rows:
                truncated = True
                external_cap = True
                truncation_reason = f"external_row_cap:{limits.max_returned_rows}"
                break
            data = {k: record[k] for k in keys}
            norm, cell_trunc = normalize_record(data, limits)
            if cell_trunc:
                truncated = True
                truncation_reason = truncation_reason or "collection_cell_cap"
            rows.append(norm)
            if serialized_size(rows) > limits.max_serialized_result_bytes:
                truncated = True
                truncation_reason = truncation_reason or "serialized_result_cap"
                break
        return True

    try:
        # Prefer explicit read transaction when driver supports it.
        if limits.require_driver_read_access and hasattr(session, "execute_read"):
            session.execute_read(_work)
        else:
            # Fallback: still run, but mark limitation
            _work(session)
    except (ClientError, TransientError, Neo4jError) as exc:
        ms = (time.perf_counter() - t0) * 1000
        code = getattr(exc, "code", "") or ""
        msg = getattr(exc, "message", str(exc))
        if "Timeout" in code or "timeout" in msg.lower() or ms > limits.execution_timeout_ms:
            return ExecutionReport(
                outcome=ExecutionOutcome.TIMEOUT,
                error=f"{code}:{msg}",
                execution_ms=ms,
                generated_limit_present=generated_limit,
            )
        return ExecutionReport(
            outcome=ExecutionOutcome.FAILED,
            error=f"{code}:{msg}",
            execution_ms=ms,
            generated_limit_present=generated_limit,
        )
    except Exception as exc:  # noqa: BLE001
        return ExecutionReport(
            outcome=ExecutionOutcome.FAILED,
            error=str(exc),
            execution_ms=(time.perf_counter() - t0) * 1000,
            generated_limit_present=generated_limit,
        )

    ms = (time.perf_counter() - t0) * 1000
    if ms > limits.execution_timeout_ms:
        # Prefer failure over presenting partial as complete
        return ExecutionReport(
            outcome=ExecutionOutcome.TIMEOUT,
            error=f"execution_wall_timeout_ms:{ms:.1f}",
            columns=columns,
            rows=[],
            row_count=0,
            execution_ms=ms,
            generated_limit_present=generated_limit,
        )

    ser = serialized_size(rows)
    if not rows:
        return ExecutionReport(
            outcome=ExecutionOutcome.EMPTY,
            columns=columns,
            rows=[],
            row_count=0,
            truncated=False,
            execution_ms=ms,
            serialized_bytes=ser,
            generated_limit_present=generated_limit,
            external_row_cap_applied=external_cap,
        )
    outcome = ExecutionOutcome.TRUNCATED if truncated else ExecutionOutcome.SUCCESS
    return ExecutionReport(
        outcome=outcome,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        truncation_reason=truncation_reason,
        execution_ms=ms,
        serialized_bytes=ser,
        generated_limit_present=generated_limit,
        external_row_cap_applied=external_cap,
    )


def open_read_session(driver, database: str = "neo4j") -> Session:
    """Open a session with default access mode READ."""
    return driver.session(database=database, default_access_mode=READ_ACCESS)
