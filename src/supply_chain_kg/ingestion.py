"""Deterministic Neo4j ingestion for the synthetic supply-chain dataset.

Update semantics
----------------
- **Repeated ingestion of the same unchanged dataset**: idempotent. Nodes are
  merged on ``id``; relationships are matched on endpoint ids and property
  values are set. No duplicate relationships are created for the same
  endpoint pair of a given type.
- **Entity property changes**: MERGE + SET updates node properties to the
  latest source values. For optional incident attributes (M4.1), a missing
  incoming value does **not** erase a previously known graph value
  (``COALESCE`` / conditional date assignment). For incident ``status`` (M4.3),
  ordinary ingestion rejects incompatible known→known changes; use
  ``update_incident_status`` for authorized enrichment/revision. Unknown→known
  and identical re-ingest remain allowed.
- **Relationship property changes**: matched relationships are updated
  (``SET``) to the latest source values. Missing incoming
  ``lead_time_days`` does not erase a known lead time.
- **New entities/relationships**: created on subsequent ingestion.
- **Disappeared source records**: **not deleted**. Ingestion is additive /
  upsert-only. Full synchronization and deletion reconciliation are out of
  scope for M1.
- **Ownership conflicts (PLACES / OPERATES)**: if the graph already associates
  an order with a *different* customer, or a facility with a *different*
  supplier, ingestion **rejects** the run with ``OwnershipConflictError``.
  Existing ownership edges are **not** deleted or rewritten. This is a
  targeted M1 consistency guard under a single-writer assumption — not global
  graph validation or full source reconciliation.
- **Validation failure**: no Neo4j writes occur; an error is raised before
  the write transaction begins.
- **Write failure mid-ingestion** (including ownership conflicts detected
  inside the write transaction): the single write transaction is rolled back
  and the database remains unchanged for that run.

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


class OwnershipConflictError(ValueError):
    """Raised when incoming ownership conflicts with existing graph edges."""


class IncidentStatusMutationError(ValueError):
    """Raised when ordinary ingestion attempts a known→known incident status change.

    M4.3: incompatible non-null status changes must use
    ``provenance.update.update_incident_status``. Unknown→known enrichment and
    identical re-ingest remain allowed through ordinary ingestion.
    """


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


def _assert_facility_operator(tx, facility_id: str, supplier_id: str) -> None:
    record = tx.run(
        """
        MATCH (existing:Supplier)-[:OPERATES]->(f:Facility {id: $facility_id})
        WHERE existing.id <> $supplier_id
        RETURN existing.id AS supplier_id
        LIMIT 1
        """,
        facility_id=facility_id,
        supplier_id=supplier_id,
    ).single()
    if record is not None:
        raise OwnershipConflictError(
            f"Facility {facility_id} is already operated by supplier "
            f"{record['supplier_id']}; refusing to associate supplier "
            f"{supplier_id} without deleting the existing OPERATES edge "
            "(M1 does not reconcile ownership automatically)."
        )


def _assert_order_customer(tx, order_id: str, customer_id: str) -> None:
    record = tx.run(
        """
        MATCH (existing:Customer)-[:PLACES]->(o:Order {id: $order_id})
        WHERE existing.id <> $customer_id
        RETURN existing.id AS customer_id
        LIMIT 1
        """,
        order_id=order_id,
        customer_id=customer_id,
    ).single()
    if record is not None:
        raise OwnershipConflictError(
            f"Order {order_id} is already placed by customer "
            f"{record['customer_id']}; refusing to associate customer "
            f"{customer_id} without deleting the existing PLACES edge "
            "(M1 does not reconcile ownership automatically)."
        )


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
        # M4.3: reject known→known status changes via ordinary ingestion.
        # Unknown→known, identical values, and missing incoming (preserve) remain allowed.
        incoming_status = (
            incident.status.value if incident.status is not None else None
        )
        if incoming_status is not None:
            existing = tx.run(
                """
                MATCH (inc:Incident {id: $id})
                RETURN inc.status AS status
                """,
                id=incident.id,
            ).single()
            if (
                existing is not None
                and existing["status"] is not None
                and str(existing["status"]) != incoming_status
            ):
                raise IncidentStatusMutationError(
                    f"Incident {incident.id} already has status "
                    f"{existing['status']!r}; ordinary ingestion refuses to "
                    f"overwrite with {incoming_status!r}. Use "
                    "update_incident_status for authorized enrichment/revision."
                )
        # Missing incoming attributes must not erase previously known values.
        # COALESCE keeps existing graph properties when the incoming value is null.
        tx.run(
            """
            MERGE (inc:Incident {id: $id})
            SET inc.type = COALESCE($type, inc.type),
                inc.start_date = CASE
                    WHEN $start_date IS NULL THEN inc.start_date
                    ELSE date($start_date)
                END,
                inc.status = COALESCE($status, inc.status),
                inc.description = COALESCE($description, inc.description)
            """,
            id=incident.id,
            type=incident.type.value if incident.type is not None else None,
            start_date=(
                incident.start_date.isoformat() if incident.start_date is not None else None
            ),
            status=incoming_status,
            description=incident.description,
        )

    # Relationships — ownership edges check for conflicts before MERGE
    for facility in dataset.facilities:
        _assert_facility_operator(tx, facility.id, facility.supplier_id)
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
        # Unknown lead time does not erase a previously known value on upsert.
        tx.run(
            """
            MATCH (f:Facility {id: $facility_id})
            MATCH (i:Item {id: $item_id})
            MERGE (f)-[r:PRODUCES]->(i)
            SET r.lead_time_days = COALESCE($lead_time_days, r.lead_time_days)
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
        _assert_order_customer(tx, order.id, order.customer_id)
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
    relationship upserts run in a single write transaction. Ownership
    conflicts abort and roll back that transaction.
    """
    ensure_constraints(session)
    return session.execute_write(_ingest_tx, dataset)


def ingest_from_directory(session: Session, data_dir: Path) -> IngestionStats:
    """Load, validate, and ingest the synthetic dataset from ``data_dir``."""
    dataset = prepare_dataset(data_dir)
    return ingest_dataset(session, dataset)
