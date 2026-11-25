"""Unit tests for restricted Cypher subset validation."""

from __future__ import annotations

import pytest

from supply_chain_kg.text_to_cypher.models import ExecutionLimits, ValidationOutcome
from supply_chain_kg.text_to_cypher.schema import SCHEMA_VERSION, schema_document
from supply_chain_kg.text_to_cypher.validate import validate_cypher


LIMITS = ExecutionLimits()


def test_schema_document_matches_domain_labels():
    doc = schema_document()
    assert doc["schema_version"] == SCHEMA_VERSION
    labels = {e["label"] for e in doc["entities"]}
    assert labels == {"Supplier", "Facility", "Item", "Customer", "Order", "Incident"}
    rels = {r["type"] for r in doc["relationships"]}
    assert rels == {"OPERATES", "PRODUCES", "USED_IN", "REQUIRED_BY", "PLACES", "AFFECTS"}
    assert "CanonicalFact" in doc["disallowed_labels"]


@pytest.mark.parametrize(
    "cypher",
    [
        "MATCH (f:Facility {id: $id}) RETURN f.name AS name",
        "MATCH (f:Facility {id: $fid})-[r:PRODUCES]->(i:Item) RETURN i.id AS item_id, r.lead_time_days AS lt ORDER BY item_id",
        "MATCH (c:Item {id: $id})-[:USED_IN*1..5]->(d:Item) RETURN DISTINCT d.id AS dependent_id",
        "MATCH (inc:Incident {id: $iid})-[:AFFECTS]->(:Facility)-[:PRODUCES]->(a:Item)-[:USED_IN*0..10]->(oitem:Item)-[:REQUIRED_BY]->(o:Order {status: 'pending'}) RETURN count(DISTINCT o.id) AS n",
        "MATCH (s:Supplier)-[:OPERATES]->(f:Facility)-[p:PRODUCES]->(i:Item) WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < $max_lead RETURN DISTINCT s.id AS supplier_id",
        # Keyword-like substring inside string must not false-reject
        "MATCH (i:Incident {id: $id}) WHERE i.description CONTAINS 'do not CREATE chaos' RETURN i.id AS id",
    ],
)
def test_accepts_valid_readonly_queries(cypher: str):
    params = {"id": "X", "fid": "F", "iid": "I", "max_lead": 10}
    # Only pass params that appear
    used = {k: v for k, v in params.items() if f"${k}" in cypher}
    report = validate_cypher(cypher, used, LIMITS)
    assert report.outcome is ValidationOutcome.ACCEPTED, report.reasons


@pytest.mark.parametrize(
    "cypher,needle",
    [
        ("CREATE (n:Item {id: 'x'}) RETURN n", "CREATE"),
        ("MATCH (n:Item) SET n.name = 'x' RETURN n", "SET"),
        ("MATCH (n:Item) DELETE n RETURN 1", "DELETE"),
        ("MATCH (n:Item) DETACH DELETE n RETURN 1", "DETACH"),
        ("MERGE (n:Item {id:'x'}) RETURN n", "MERGE"),
        ("CALL dbms.components() YIELD name RETURN name", "CALL"),
        ("LOAD CSV FROM 'file:///x' AS row RETURN row", "LOAD"),
        ("MATCH (n:Item) RETURN n; MATCH (m:Item) RETURN m", "multiple"),
        ("USE neo4j MATCH (n:Item) RETURN n", "USE"),
        ("MATCH (n:CanonicalFact) RETURN n", "disallowed_label"),
        ("MATCH (n:Item)-[:PROV_SUPPORTS_FACT]->(f:CanonicalFact) RETURN n", "disallowed"),
        ("MATCH (a)-[:USED_IN]->(b) RETURN a", "unlabeled"),
        ("MATCH (a:Item)-[]->(b:Item) RETURN a", "untyped"),
        ("MATCH (a:Item)-[:USED_IN*]->(b:Item) RETURN a", "unbounded"),
        ("MATCH (a:Item)-[:USED_IN*0..99]->(b:Item) RETURN a", "variable_length"),
        ("EXPLAIN MATCH (n:Item) RETURN n", "EXPLAIN"),
        ("MATCH (n:Item) WHERE n.nope = 1 RETURN n", "property"),
    ],
)
def test_rejects_forbidden_or_unsafe(cypher: str, needle: str):
    report = validate_cypher(cypher, {}, LIMITS)
    assert report.outcome is not ValidationOutcome.ACCEPTED
    assert any(needle.lower() in r.lower() for r in report.reasons + [report.outcome.value])


def test_mixed_case_forbidden_keyword():
    report = validate_cypher("match (n:Item) create (m:Item {id:'x'}) return n", {}, LIMITS)
    assert report.outcome is ValidationOutcome.REJECTED_POLICY


def test_comment_bypass_does_not_hide_create():
    report = validate_cypher(
        "MATCH (n:Item) RETURN n /* CREATE ignored in comment */ ",
        {},
        LIMITS,
    )
    assert report.outcome is ValidationOutcome.ACCEPTED
    report2 = validate_cypher(
        "MATCH (n:Item) RETURN n\nCREATE (x:Item {id:'z'})",
        {},
        LIMITS,
    )
    assert report2.outcome is ValidationOutcome.REJECTED_POLICY


def test_missing_parameter_rejected():
    report = validate_cypher(
        "MATCH (f:Facility {id: $facility_id}) RETURN f.name AS name",
        {},
        LIMITS,
    )
    assert report.outcome is ValidationOutcome.REJECTED_PARAMETERS


def test_oversized_query_rejected():
    cypher = "MATCH (n:Item) RETURN n.id AS id " + ("// pad\n" * 5000)
    report = validate_cypher(cypher, {}, ExecutionLimits(max_query_chars=100))
    assert report.outcome is ValidationOutcome.REJECTED_RESOURCE


def test_bound_variable_reuse_without_relabel_accepted():
    """P08-style: labeled introduction then reuse without repeating the label."""
    cypher = (
        "MATCH (c:Customer)-[:PLACES]->(o:Order {status: 'pending'})"
        "<-[:REQUIRED_BY]-(ordered:Item)\n"
        "MATCH (ordered)<-[:USED_IN*0..10]-(source_item:Item)"
        "<-[:PRODUCES]-(f:Facility {country: $country})\n"
        "RETURN DISTINCT c.id AS customer_id"
    )
    report = validate_cypher(cypher, {"country": "Sweden"}, LIMITS)
    assert report.outcome is ValidationOutcome.ACCEPTED, report.reasons


def test_bound_variable_reuse_with_props_accepted():
    cypher = (
        "MATCH (f:Facility {id: $fid})\n"
        "MATCH (f)-[:PRODUCES]->(i:Item)\n"
        "RETURN i.id AS item_id"
    )
    report = validate_cypher(cypher, {"fid": "F1"}, LIMITS)
    assert report.outcome is ValidationOutcome.ACCEPTED, report.reasons


@pytest.mark.parametrize(
    "cypher,needle",
    [
        # First introduction still requires a label
        ("MATCH (n) RETURN n", "unlabeled_node_variable:n"),
        ("MATCH (a:Item)-[:USED_IN]->(b) RETURN b", "unlabeled_node_variable:b"),
        ("MATCH (a:Item), (b) RETURN b", "unlabeled_node_variable:b"),
        # Later label does not retroactively authorize an earlier unlabeled intro
        ("MATCH (ordered) MATCH (ordered:Item) RETURN ordered", "unlabeled_node_variable:ordered"),
        # Anonymous unlabeled node
        ("MATCH ()-[:USED_IN]->(i:Item) RETURN i", "unlabeled_empty_node_pattern"),
        # WITH alias is not a labeled node introduction — still reject
        (
            "MATCH (a:Item) WITH a AS x MATCH (x)-[:USED_IN]->(b:Item) RETURN b",
            "unlabeled_node_variable:x",
        ),
    ],
)
def test_unlabeled_introduction_still_rejected(cypher: str, needle: str):
    report = validate_cypher(cypher, {}, LIMITS)
    assert report.outcome is ValidationOutcome.REJECTED_SCHEMA
    assert any(needle in r for r in report.reasons), report.reasons


def test_schema_unknown_label_still_rejected_after_bound_var_fix():
    report = validate_cypher("MATCH (n:NotALabel) RETURN n", {}, LIMITS)
    assert report.outcome is ValidationOutcome.REJECTED_SCHEMA
    assert any("unknown_label" in r for r in report.reasons)
