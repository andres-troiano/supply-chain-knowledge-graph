// Illustrative competency queries for M1 (Neo4j Browser / documentation).
// AUTHORITATIVE executable source: supply_chain_kg.queries (Python).
// Bounds below hardcode the default max_depth=10 for readability.
// Variable-length path bounds are literals in Neo4j; the Python API
// interpolates a validated integer max_depth (default 10, configurable).

// Q1 — Facility production
// Parameters: $facility_id
MATCH (f:Facility {id: $facility_id})-[r:PRODUCES]->(i:Item)
RETURN i.id AS item_id,
       i.name AS item_name,
       i.category AS category,
       r.lead_time_days AS lead_time_days
ORDER BY i.id;

// Q2 — Direct dependencies
// Parameters: $item_id
MATCH (component:Item {id: $item_id})-[r:USED_IN]->(parent:Item)
RETURN parent.id AS item_id,
       parent.name AS item_name,
       parent.category AS category,
       r.quantity AS quantity
ORDER BY parent.id;

// Q3 — Transitive dependencies
// Parameters: $item_id; path bound max_depth is a validated literal
MATCH path = (component:Item {id: $item_id})-[:USED_IN*1..10]->(dependent:Item)
WITH dependent,
     [n IN nodes(path) | n.id] AS item_path,
     length(path) AS depth
ORDER BY dependent.id, depth, item_path
WITH dependent, collect({item_path: item_path, depth: depth}) AS paths
RETURN dependent.id AS item_id,
       dependent.name AS item_name,
       dependent.category AS category,
       paths
ORDER BY item_id;

// Q4 — Pending order exposure
// Parameters: $incident_id; path bound max_depth is a validated literal
MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(f:Facility)
      -[:PRODUCES]->(affected:Item)
MATCH (affected)-[:USED_IN*0..10]->(ordered:Item)
MATCH (ordered)-[:REQUIRED_BY]->(o:Order {status: 'pending'})
RETURN DISTINCT
       o.id AS order_id,
       o.status AS status,
       toString(o.due_date) AS due_date
ORDER BY order_id;

// Q5 — Customer exposure with evidence paths
// Parameters: $incident_id; path bound max_depth is a validated literal
MATCH (inc:Incident {id: $incident_id})-[:AFFECTS]->(f:Facility)
      -[:PRODUCES]->(affected:Item)
MATCH bom = (affected)-[:USED_IN*0..10]->(ordered:Item)
MATCH (ordered)-[:REQUIRED_BY]->(o:Order {status: 'pending'})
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
         directly_affected_item_id, bom_item_ids;

// Q6 — Alternative production sources for directly exposed items
// Parameters: $incident_id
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
WITH item, [a IN raw_alts WHERE a.facility_id IS NOT NULL | a] AS alternatives
RETURN item.id AS item_id,
       item.name AS item_name,
       item.category AS category,
       alternatives,
       size(alternatives) = 0 AS no_known_unaffected_alternative
ORDER BY item_id;

// Q7 — Single-source items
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
ORDER BY item_id;
