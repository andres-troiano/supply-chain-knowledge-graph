"""Neo4j EXPLAIN planning and read-only query-type verification (M5.2)."""

from __future__ import annotations

import time
from typing import Any

from neo4j import Session
from neo4j.exceptions import ClientError, Neo4jError

from supply_chain_kg.text_to_cypher.models import ExecutionLimits, ValidationOutcome, ValidationReport


def explain_readonly(
    session: Session,
    cypher: str,
    parameters: dict[str, Any],
    limits: ExecutionLimits,
    prior: ValidationReport,
) -> ValidationReport:
    """Run EXPLAIN and require ResultSummary.query_type == 'r'."""
    if prior.outcome is not ValidationOutcome.ACCEPTED:
        return prior
    t0 = time.perf_counter()
    try:
        # Transaction timeout via session configuration is limited; use server hint where available.
        result = session.run(f"EXPLAIN {cypher}", parameters)
        list(result)  # consume plan rows
        summary = result.consume()
    except ClientError as exc:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_EXPLAIN,
            reasons=[f"explain_client_error:{exc.code}:{exc.message}"],
            labels_found=prior.labels_found,
            relationship_types_found=prior.relationship_types_found,
            properties_found=prior.properties_found,
            max_variable_length_observed=prior.max_variable_length_observed,
            explain_ms=(time.perf_counter() - t0) * 1000,
        )
    except Neo4jError as exc:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_EXPLAIN,
            reasons=[f"explain_neo4j_error:{exc.code}:{exc.message}"],
            labels_found=prior.labels_found,
            relationship_types_found=prior.relationship_types_found,
            properties_found=prior.properties_found,
            max_variable_length_observed=prior.max_variable_length_observed,
            explain_ms=(time.perf_counter() - t0) * 1000,
        )

    ms = (time.perf_counter() - t0) * 1000
    if limits.planning_timeout_ms and ms > limits.planning_timeout_ms:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_RESOURCE,
            reasons=[f"planning_timeout_observed_ms:{ms:.1f}"],
            labels_found=prior.labels_found,
            relationship_types_found=prior.relationship_types_found,
            properties_found=prior.properties_found,
            max_variable_length_observed=prior.max_variable_length_observed,
            explain_query_type=getattr(summary, "query_type", None),
            explain_ms=ms,
        )

    qtype = getattr(summary, "query_type", None)
    if limits.require_explain_readonly:
        if qtype != "r":
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_NOT_READONLY,
                reasons=[f"explain_query_type_not_readonly:{qtype!r}"],
                labels_found=prior.labels_found,
                relationship_types_found=prior.relationship_types_found,
                properties_found=prior.properties_found,
                max_variable_length_observed=prior.max_variable_length_observed,
                explain_query_type=qtype,
                explain_ms=ms,
            )

    return ValidationReport(
        outcome=ValidationOutcome.ACCEPTED,
        reasons=prior.reasons,
        labels_found=prior.labels_found,
        relationship_types_found=prior.relationship_types_found,
        properties_found=prior.properties_found,
        max_variable_length_observed=prior.max_variable_length_observed,
        explain_query_type=qtype,
        explain_ms=ms,
    )
