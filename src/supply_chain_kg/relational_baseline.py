"""Illustrative SQLite relational baseline for multi-hop exposure.

This is intentionally minimal: the same synthetic dataset is loaded into
normalized tables, and a recursive CTE computes pending-order exposure
equivalent to competency question Q4.

It is not a second ingestion platform and is not a performance benchmark.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from supply_chain_kg.models import Dataset


SCHEMA_SQL = """
CREATE TABLE suppliers (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE facilities (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    country TEXT NOT NULL,
    city TEXT NOT NULL,
    supplier_id TEXT NOT NULL REFERENCES suppliers(id)
);
CREATE TABLE items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL
);
CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE orders (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL,
    due_date TEXT NOT NULL
);
CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    type TEXT,
    start_date TEXT,
    status TEXT,
    description TEXT
);
CREATE TABLE produces (
    facility_id TEXT NOT NULL REFERENCES facilities(id),
    item_id TEXT NOT NULL REFERENCES items(id),
    lead_time_days INTEGER,
    PRIMARY KEY (facility_id, item_id)
);
CREATE TABLE used_in (
    constituent_item_id TEXT NOT NULL REFERENCES items(id),
    parent_item_id TEXT NOT NULL REFERENCES items(id),
    quantity REAL NOT NULL,
    PRIMARY KEY (constituent_item_id, parent_item_id)
);
CREATE TABLE order_items (
    order_id TEXT NOT NULL REFERENCES orders(id),
    item_id TEXT NOT NULL REFERENCES items(id),
    quantity REAL NOT NULL,
    PRIMARY KEY (order_id, item_id)
);
CREATE TABLE incident_facilities (
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    facility_id TEXT NOT NULL REFERENCES facilities(id),
    PRIMARY KEY (incident_id, facility_id)
);
"""


def load_sqlite_from_dataset(dataset: Dataset) -> sqlite3.Connection:
    """Create an in-memory SQLite database populated from the dataset."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)

    conn.executemany(
        "INSERT INTO suppliers(id, name) VALUES (?, ?)",
        [(s.id, s.name) for s in dataset.suppliers],
    )
    conn.executemany(
        "INSERT INTO facilities(id, name, country, city, supplier_id) VALUES (?, ?, ?, ?, ?)",
        [(f.id, f.name, f.country, f.city, f.supplier_id) for f in dataset.facilities],
    )
    conn.executemany(
        "INSERT INTO items(id, name, category) VALUES (?, ?, ?)",
        [(i.id, i.name, i.category.value) for i in dataset.items],
    )
    conn.executemany(
        "INSERT INTO customers(id, name) VALUES (?, ?)",
        [(c.id, c.name) for c in dataset.customers],
    )
    conn.executemany(
        "INSERT INTO orders(id, customer_id, status, due_date) VALUES (?, ?, ?, ?)",
        [(o.id, o.customer_id, o.status.value, o.due_date.isoformat()) for o in dataset.orders],
    )
    conn.executemany(
        "INSERT INTO incidents(id, type, start_date, status, description) VALUES (?, ?, ?, ?, ?)",
        [
            (
                i.id,
                i.type.value if i.type is not None else None,
                i.start_date.isoformat() if i.start_date is not None else None,
                i.status.value if i.status is not None else None,
                i.description,
            )
            for i in dataset.incidents
        ],
    )
    conn.executemany(
        "INSERT INTO produces(facility_id, item_id, lead_time_days) VALUES (?, ?, ?)",
        [(p.facility_id, p.item_id, p.lead_time_days) for p in dataset.produces],
    )
    conn.executemany(
        "INSERT INTO used_in(constituent_item_id, parent_item_id, quantity) VALUES (?, ?, ?)",
        [(u.constituent_item_id, u.parent_item_id, u.quantity) for u in dataset.used_in],
    )
    conn.executemany(
        "INSERT INTO order_items(order_id, item_id, quantity) VALUES (?, ?, ?)",
        [(oi.order_id, oi.item_id, oi.quantity) for oi in dataset.order_items],
    )
    conn.executemany(
        "INSERT INTO incident_facilities(incident_id, facility_id) VALUES (?, ?)",
        [(af.incident_id, af.facility_id) for af in dataset.incident_facilities],
    )
    conn.commit()
    return conn


PENDING_ORDER_EXPOSURE_SQL = """
WITH RECURSIVE
affected_items(item_id) AS (
    SELECT p.item_id
    FROM incident_facilities af
    JOIN produces p ON p.facility_id = af.facility_id
    WHERE af.incident_id = :incident_id
),
reachable(item_id, depth) AS (
    SELECT item_id, 0 AS depth FROM affected_items
    UNION
    SELECT u.parent_item_id, r.depth + 1
    FROM reachable r
    JOIN used_in u ON u.constituent_item_id = r.item_id
    WHERE r.depth < :max_depth
)
SELECT DISTINCT o.id AS order_id, o.status AS status, o.due_date AS due_date
FROM reachable r
JOIN order_items oi ON oi.item_id = r.item_id
JOIN orders o ON o.id = oi.order_id
WHERE o.status = 'pending'
ORDER BY o.id
"""


def pending_order_exposure_sql(
    conn: sqlite3.Connection,
    incident_id: str,
    max_depth: int = 10,
) -> list[dict[str, Any]]:
    """Q4-equivalent pending order exposure using a recursive CTE.

    Depth semantics match Neo4j ``USED_IN*0..max_depth``: the seed depth is 0
    (directly produced items), and expansion continues while
    ``depth < max_depth``, so the deepest reached depth equals ``max_depth``.
    """
    rows = conn.execute(
        PENDING_ORDER_EXPOSURE_SQL,
        {"incident_id": incident_id, "max_depth": max_depth},
    ).fetchall()
    return [dict(row) for row in rows]
