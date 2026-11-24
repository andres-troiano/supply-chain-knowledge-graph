"""Deterministic Neo4j ingestion for the synthetic supply-chain dataset.

Update semantics
----------------
- **Repeated ingestion of the same unchanged dataset**: idempotent. Nodes are
  merged on ``id``; relationships are matched on endpoint ids and property
  values are set. No duplicate relationships are created for the same
  endpoint pair of a given type.
- **Entity property changes**: MERGE + SET updates node properties to the
  latest source values.
- **Relationship property changes**: matched relationships are updated
  (``SET``) to the latest source values.
- **New entities/relationships**: created on subsequent ingestion.
- **Disappeared source records**: **not deleted**. Ingestion is additive /
  upsert-only. Full synchronization and deletion reconciliation are out of
  scope for M1.
- **Validation failure**: no Neo4j writes occur; an error is raised before
  the write transaction begins.
- **Write failure mid-ingestion**: all writes for a single ingestion run
  occur in **one explicit write transaction**. On failure the transaction
  is rolled back and the database remains unchanged for that run.

Transaction boundary
--------------------
``ingest_dataset`` opens one write transaction that:
1. Ensures uniqueness constraints (auto-commit schema statements are run
   before the data transaction).
2. Upserts all nodes, then all relationships, inside a single
   ``session.execute_write`` callback.

Idempotency for relationships relies on matching existing relationships by
endpoint pair (one relationship per pair per type). Conflicting duplicate
source rows are rejected during validation before any write.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from neo4j import Session

from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.database import ensure_constraints
from supply_chain_kg.models import Dataset
from supply_chain_kg.validation import validate_dataset


@dataclass(frozen=True)
class IngestionStats:
    suppliers: int
    facilities: int
    items: int
    customers: int
    orders: int
    incidents: int
    operates: int
    produces: int
    used_in: int
    places: int
    required_by: int
    affects: int


def _ingest_tx(tx, dataset: Dataset) -> IngestionStats:
    # Nodes first
    for supplier in dataset.suppliers:
        tx.run(
            """
            MERGE (s:Supplier {id: $id})
            SET s.name = $name
            """,
            id=supplier.id,
            name=supplier.name,
        )

    for facility in dataset.facilities:
        tx.run(
            """
            MERGE (f:Facility {id: $id})
            SET f.name = $name, f.country = $country, f.city = $city
            """,
            id=facility.id,
            name=facility.name,
            country=facility.country,
            city=facility.city,
        )

    for item in dataset.items:
        tx.run(
            """
            MERGE (i:Item {id: $id})
            SET i.name = $name, i.category = $category
            """,
            id=item.id,
            name=item.name,
            category=item.category.value,
        )

    for customer in dataset.customers:
        tx.run(
            """
            MERGE (c:Customer {id: $id})
            SET c.name = $name
            """,
            id=customer.id,
            name=customer.name,
        )

    for order in dataset.orders:
        tx.run(
            """
            MERGE (o:Order {id: $id})
            SET o.status = $status, o.due_date = date($due_date)
            """,
            id=order.id,
            status=order.status.value,
            due_date=order.due_date.isoformat(),
        )

    for incident in dataset.incidents:
        tx.run(
            """
            MERGE (inc:Incident {id: $id})
            SET inc.type = $type, inc.start_date = date($start_date), inc.status = $status
            """,
            id=incident.id,
            type=incident.type.value,
            start_date=incident.start_date.isoformat(),
            status=incident.status.value,
        )

    # Relationships
    for facility in dataset.facilities:
        tx.run(
            """
            MATCH (s:Supplier {id: $supplier_id})
            MATCH (f:Facility {id: $facility_id})
            MERGE (s)-[:OPERATES]->(f)
            """,
            supplier_id=facility.supplier_id,
            facility_id=facility.id,
        )

    for row in dataset.produces:
        tx.run(
            """
            MATCH (f:Facility {id: $facility_id})
            MATCH (i:Item {id: $item_id})
            MERGE (f)-[r:PRODUCES]->(i)
            SET r.lead_time_days = $lead_time_days
            """,
            facility_id=row.facility_id,
            item_id=row.item_id,
            lead_time_days=row.lead_time_days,
        )

    for row in dataset.used_in:
        tx.run(
            """
            MATCH (constituent:Item {id: $constituent_item_id})
            MATCH (parent:Item {id: $parent_item_id})
            MERGE (constituent)-[r:USED_IN]->(parent)
            SET r.quantity = $quantity
            """,
            constituent_item_id=row.constituent_item_id,
            parent_item_id=row.parent_item_id,
            quantity=row.quantity,
        )

    for order in dataset.orders:
        tx.run(
            """
            MATCH (c:Customer {id: $customer_id})
            MATCH (o:Order {id: $order_id})
            MERGE (c)-[:PLACES]->(o)
            """,
            customer_id=order.customer_id,
            order_id=order.id,
        )

    for row in dataset.order_items:
        tx.run(
            """
            MATCH (i:Item {id: $item_id})
            MATCH (o:Order {id: $order_id})
            MERGE (i)-[r:REQUIRED_BY]->(o)
            SET r.quantity = $quantity
            """,
            item_id=row.item_id,
            order_id=row.order_id,
            quantity=row.quantity,
        )

    for row in dataset.incident_facilities:
        tx.run(
            """
            MATCH (inc:Incident {id: $incident_id})
            MATCH (f:Facility {id: $facility_id})
            MERGE (inc)-[:AFFECTS]->(f)
            """,
            incident_id=row.incident_id,
            facility_id=row.facility_id,
        )

    return IngestionStats(
        suppliers=len(dataset.suppliers),
        facilities=len(dataset.facilities),
        items=len(dataset.items),
        customers=len(dataset.customers),
        orders=len(dataset.orders),
        incidents=len(dataset.incidents),
        operates=len(dataset.facilities),
        produces=len(dataset.produces),
        used_in=len(dataset.used_in),
        places=len(dataset.orders),
        required_by=len(dataset.order_items),
        affects=len(dataset.incident_facilities),
    )


def prepare_dataset(data_dir: Path) -> Dataset:
    """Load and validate the dataset without writing to Neo4j."""
    dataset = load_dataset(data_dir)
    validate_dataset(dataset).raise_if_invalid()
    return dataset


def ingest_dataset(session: Session, dataset: Dataset) -> IngestionStats:
    """Upsert a validated dataset into Neo4j.

    Constraints are applied before the data write transaction. All node and
    relationship upserts run in a single write transaction.
    """
    ensure_constraints(session)
    return session.execute_write(_ingest_tx, dataset)


def ingest_from_directory(session: Session, data_dir: Path) -> IngestionStats:
    """Load, validate, and ingest the synthetic dataset from ``data_dir``."""
    dataset = prepare_dataset(data_dir)
    return ingest_dataset(session, dataset)
