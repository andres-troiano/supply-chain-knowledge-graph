"""Competency question implementations (parameterized Cypher).

Return schemas and unknown-entity behavior are documented per function.

**Executable source of truth:** the Cypher strings and Python wrappers in this
module. Files under ``queries/*.cypher`` are illustrative examples that hardcode
the default traversal depth (10) for readability in Neo4j Browser; they are not
executed by the application.

Traversal completeness: Q3/Q4/Q5 explore ``USED_IN`` only up to the configured
``max_depth``. Results are exhaustive within that bound and the available graph
knowledge. Absence of a deeper dependent must not be interpreted as proof that
no deeper dependency exists outside the bound.
"""

from __future__ import annotations

from typing import Any

from neo4j import Session

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _records(result) -> list[dict[str, Any]]:
    return [dict(record) for record in result]


def entity_exists(session: Session, label: str, entity_id: str) -> bool:
    """Return whether a node with the given label and id exists."""
    allowed = {"Supplier", "Facility", "Item", "Customer", "Order", "Incident"}
    if label not in allowed:
        raise ValueError(f"Unsupported label: {label}")
    query = f"MATCH (n:{label} {{id: $id}}) RETURN count(n) AS c"
    record = session.run(query, id=entity_id).single()
    return bool(record and record["c"] > 0)


# ---------------------------------------------------------------------------
# Q1 — Facility production
# ---------------------------------------------------------------------------

Q1_CYPHER = """
MATCH (f:Facility {id: $facility_id})-[r:PRODUCES]->(i:Item)
RETURN i.id AS item_id,
       i.name AS item_name,
       i.category AS category,
       r.lead_time_days AS lead_time_days
ORDER BY i.id
"""


def facility_production(session: Session, facility_id: str) -> dict[str, Any]:
    """Q1: Which items are produced by a given facility?

    ``lead_time_days`` may be null when the production relationship is known
    but the lead time is unknown. Null is not interpreted as zero.

    Returns
    -------
    dict with keys:
      - facility_id
      - found (bool): False if the facility id is unknown
      - items: list of {item_id, item_name, category, lead_time_days}
    """
    if not entity_exists(session, "Facility", facility_id):
        return {"facility_id": facility_id, "found": False, "items": []}
    items = _records(session.run(Q1_CYPHER, facility_id=facility_id))
    return {"facility_id": facility_id, "found": True, "items": items}


# ---------------------------------------------------------------------------
# Q2 — Direct dependencies
# ---------------------------------------------------------------------------

Q2_CYPHER = """
MATCH (component:Item {id: $item_id})-[r:USED_IN]->(parent:Item)
RETURN parent.id AS item_id,
       parent.name AS item_name,
       parent.category AS category,
       r.quantity AS quantity
ORDER BY parent.id
"""


def direct_dependencies(session: Session, item_id: str) -> dict[str, Any]:
    """Q2: Which items directly contain a given component? (single USED_IN hop)

    Returns
    -------
    dict with keys:
      - item_id
      - found (bool)
      - parents: list of {item_id, item_name, category, quantity}
    """
    if not entity_exists(session, "Item", item_id):
        return {"item_id": item_id, "found": False, "parents": []}
    parents = _records(session.run(Q2_CYPHER, item_id=item_id))
    return {"item_id": item_id, "found": True, "parents": parents}


# ---------------------------------------------------------------------------
# Q3 — Transitive dependencies
# ---------------------------------------------------------------------------

def _q3_cypher(max_depth: int) -> str:
    # Neo4j requires literal bounds for variable-length paths; max_depth is
    # validated as a positive int before interpolation.
    return f"""
MATCH path = (component:Item {{id: $item_id}})-[:USED_IN*1..{max_depth}]->(dependent:Item)
WITH dependent,
     [n IN nodes(path) | n.id] AS item_path,
     length(path) AS depth
ORDER BY dependent.id, depth, item_path
WITH dependent,
     collect({{item_path: item_path, depth: depth}}) AS paths
RETURN dependent.id AS item_id,
       dependent.name AS item_name,
       dependent.category AS category,
       paths
ORDER BY item_id
"""


def transitive_dependencies(
    session: Session,
    item_id: str,
    max_depth: int = 10,
) -> dict[str, Any]:
    """Q3: Items that directly or indirectly depend on a given component.

    Traversal uses ``USED_IN*1..max_depth``. Dependencies deeper than
    ``max_depth`` are not returned; this limit is intentional and documented.
    Multiple paths to the same dependent are preserved in ``paths``.

    Returns
    -------
    dict with keys:
      - item_id
      - found
      - max_depth
      - dependents: list of {item_id, item_name, category, paths}
    """
    if not isinstance(max_depth, int) or max_depth < 1:
        raise ValueError("max_depth must be an integer >= 1")
    if not entity_exists(session, "Item", item_id):
        return {
            "item_id": item_id,
            "found": False,
            "max_depth": max_depth,
            "dependents": [],
        }
    dependents = _records(session.run(_q3_cypher(max_depth), item_id=item_id))
    return {
        "item_id": item_id,
        "found": True,
        "max_depth": max_depth,
        "dependents": dependents,
    }


# ---------------------------------------------------------------------------
# Q4 — Order exposure
# ---------------------------------------------------------------------------

def _q4_cypher(max_depth: int) -> str:
    return f"""
MATCH (inc:Incident {{id: $incident_id}})-[:AFFECTS]->(f:Facility)
      -[:PRODUCES]->(affected:Item)
MATCH (affected)-[:USED_IN*0..{max_depth}]->(ordered:Item)
MATCH (ordered)-[:REQUIRED_BY]->(o:Order {{status: 'pending'}})
RETURN DISTINCT
       o.id AS order_id,
       o.status AS status,
       toString(o.due_date) AS due_date
ORDER BY order_id
"""


def order_exposure(
    session: Session,
    incident_id: str,
    max_depth: int = 10,
) -> dict[str, Any]:
    """Q4: Pending orders potentially exposed to a given incident.

    Structural exposure only. Existence of alternative producers does not
    exclude an order. Historical/resolved incidents are still queryable; a
    non-open incident status does not filter results — callers must interpret
    status when assessing current operational risk. Unknown (absent) status
    is not treated as confirmed open or confirmed resolved.

    ``USED_IN*0..max_depth`` includes direct order lines (depth 0) and
    transitive BOM exposure up to ``max_depth`` hops from the produced item.

    Returns
    -------
    dict with keys:
      - incident_id
      - found
      - max_depth
      - orders: list of {order_id, status, due_date}
    """
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be an integer >= 0")
    if not entity_exists(session, "Incident", incident_id):
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "orders": [],
        }
    orders = _records(session.run(_q4_cypher(max_depth), incident_id=incident_id))
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "orders": orders,
    }


# ---------------------------------------------------------------------------
# Q5 — Customer exposure and evidence
# ---------------------------------------------------------------------------

def _q5_cypher(max_depth: int) -> str:
    return f"""
MATCH (inc:Incident {{id: $incident_id}})-[:AFFECTS]->(f:Facility)
      -[:PRODUCES]->(affected:Item)
MATCH bom = (affected)-[:USED_IN*0..{max_depth}]->(ordered:Item)
MATCH (ordered)-[:REQUIRED_BY]->(o:Order {{status: 'pending'}})
      <-[:PLACES]-(c:Customer)
WITH inc, f, affected, ordered, o, c, bom,
     [n IN nodes(bom) | n.id] AS bom_item_ids
RETURN
  inc.id AS incident_id,
  f.id AS facility_id,
  f.name AS facility_name,
  affected.id AS directly_affected_item_id,
  affected.name AS directly_affected_item_name,
  bom_item_ids AS bom_path_item_ids,
  ordered.id AS ordered_item_id,
  ordered.name AS ordered_item_name,
  o.id AS order_id,
  c.id AS customer_id,
  c.name AS customer_name,
  [rel IN relationships(bom) | type(rel)] AS bom_relationship_types
ORDER BY customer_id, order_id, ordered_item_id, facility_id,
         directly_affected_item_id, bom_item_ids
"""


def customer_exposure(
    session: Session,
    incident_id: str,
    max_depth: int = 10,
) -> dict[str, Any]:
    """Q5: Customers potentially exposed to an incident, with evidence paths.

    Each row in ``evidence_paths`` is one supporting path. Unique customers
    and unique orders are summarized separately from path counts.

    Reconstruct a full supporting path from one evidence row as::

        Incident -[AFFECTS]-> Facility -[PRODUCES]-> directly_affected_item
          then follow bom_path_item_ids along bom_relationship_types (USED_IN*)
          then ordered_item -[REQUIRED_BY]-> Order <-[PLACES]- Customer

    ``bom_relationship_types`` covers only the BOM segment; AFFECTS, PRODUCES,
    REQUIRED_BY, and PLACES are implied by the structured fields.

    Returns
    -------
    dict with keys:
      - incident_id, found, max_depth
      - unique_customer_ids, unique_order_ids
      - evidence_paths: list of structured path dicts
      - path_count
    """
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be an integer >= 0")
    if not entity_exists(session, "Incident", incident_id):
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "unique_customer_ids": [],
            "unique_order_ids": [],
            "path_count": 0,
            "evidence_paths": [],
        }

    paths = _records(session.run(_q5_cypher(max_depth), incident_id=incident_id))
    customer_ids = sorted({p["customer_id"] for p in paths})
    order_ids = sorted({p["order_id"] for p in paths})
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "unique_customer_ids": customer_ids,
        "unique_order_ids": order_ids,
        "path_count": len(paths),
        "evidence_paths": paths,
    }


# ---------------------------------------------------------------------------
# Q6 — Alternative sources
# ---------------------------------------------------------------------------

Q6_CYPHER = """
MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(af:Facility)
      -[:PRODUCES]->(item:Item)
WITH inc, collect(DISTINCT af.id) AS affected_facility_ids, collect(DISTINCT item) AS items
UNWIND items AS item
OPTIONAL MATCH (alt:Facility)-[r:PRODUCES]->(item)
WHERE NOT alt.id IN affected_facility_ids
OPTIONAL MATCH (supplier:Supplier)-[:OPERATES]->(alt)
WITH item,
     collect(DISTINCT {
       facility_id: alt.id,
       facility_name: alt.name,
       country: alt.country,
       city: alt.city,
       supplier_id: supplier.id,
       supplier_name: supplier.name,
       lead_time_days: r.lead_time_days
     }) AS raw_alts
WITH item,
     [a IN raw_alts WHERE a.facility_id IS NOT NULL | a] AS alternatives
RETURN item.id AS item_id,
       item.name AS item_name,
       item.category AS category,
       alternatives,
       size(alternatives) = 0 AS no_known_unaffected_alternative
ORDER BY item_id
"""


def alternative_sources(session: Session, incident_id: str) -> dict[str, Any]:
    """Q6: Known unaffected facilities producing directly exposed items.

    Distinguishes known alternative sources from verified mitigation capacity.
    Alternatives operated by the same supplier are allowed when that facility
    is not affected by the incident. Alternative PRODUCES edges with unknown
    lead time remain included; ``lead_time_days`` may be null.

    Returns
    -------
    dict with keys:
      - incident_id, found
      - items: list of {item_id, item_name, category, alternatives,
        no_known_unaffected_alternative}
    """
    if not entity_exists(session, "Incident", incident_id):
        return {"incident_id": incident_id, "found": False, "items": []}
    items = _records(session.run(Q6_CYPHER, incident_id=incident_id))
    return {"incident_id": incident_id, "found": True, "items": items}


# ---------------------------------------------------------------------------
# Q7 — Single-source dependency
# ---------------------------------------------------------------------------

Q7_CYPHER = """
MATCH (f:Facility)-[:PRODUCES]->(i:Item)
WITH i, count(DISTINCT f) AS facility_count
WHERE facility_count = 1
MATCH (f:Facility)-[r:PRODUCES]->(i)
OPTIONAL MATCH (s:Supplier)-[:OPERATES]->(f)
RETURN i.id AS item_id,
       i.name AS item_name,
       i.category AS category,
       f.id AS facility_id,
       f.name AS facility_name,
       s.id AS supplier_id,
       s.name AS supplier_name,
       r.lead_time_days AS lead_time_days
ORDER BY item_id
"""


def single_source_items(session: Session) -> dict[str, Any]:
    """Q7: Items with exactly one known producing facility.

    Items with zero PRODUCES relationships are excluded. Missing sourcing
    data is not interpreted as proof that no real-world alternative exists.
    Unknown lead time does not exclude an item; ``lead_time_days`` may be null.

    Returns
    -------
    dict with key:
      - items: list of single-source item dicts
    """
    items = _records(session.run(Q7_CYPHER))
    return {"items": items}
