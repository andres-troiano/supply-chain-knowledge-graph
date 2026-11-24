"""Unit tests for the SQLite relational baseline (no Neo4j)."""

from __future__ import annotations

from supply_chain_kg.models import Dataset
from supply_chain_kg.relational_baseline import (
    load_sqlite_from_dataset,
    pending_order_exposure_sql,
)
from tests.fixtures.ground_truth import INC_001_EXPOSED_PENDING_ORDERS


def test_pending_order_exposure_matches_ground_truth(dataset: Dataset) -> None:
    conn = load_sqlite_from_dataset(dataset)
    try:
        orders = pending_order_exposure_sql(conn, "INC-001", max_depth=10)
        order_ids = [o["order_id"] for o in orders]
        assert order_ids == INC_001_EXPOSED_PENDING_ORDERS
        assert all(o["status"] == "pending" for o in orders)
    finally:
        conn.close()


def test_unknown_incident_returns_empty(dataset: Dataset) -> None:
    conn = load_sqlite_from_dataset(dataset)
    try:
        assert pending_order_exposure_sql(conn, "INC-999") == []
    finally:
        conn.close()
