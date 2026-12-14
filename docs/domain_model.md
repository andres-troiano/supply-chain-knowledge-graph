# Domain Model — Supply Chain Knowledge Graph (M1)

## Domain scope

This milestone models a fictional industrial equipment manufacturer and its multi-tier supply network. The graph answers dependency and disruption-exposure questions using stored facts and deterministic traversal. It does **not** predict confirmed operational impact, inventory feasibility, or mitigation capacity.

Out of scope for M1: entity resolution, document extraction, formal OWL ontologies, provenance systems, GraphRAG, and LLMs.

**Current-status note.** This document describes the canonical domain model introduced for the operational graph. Later complementary RDF/OWL representation of that accepted model is documented in [`formal_ontology.md`](formal_ontology.md) and [`rdf_knowledge_representation.md`](rdf_knowledge_representation.md). Those later layers do not change the operational meaning of unknown versus known-zero lead time, optional incident attributes, or structural exposure as distinct from confirmed operational impact.

## Entity definitions

| Label | Identity | Properties | Notes |
|---|---|---|---|
| `Supplier` | `id` (canonical) | `name` | Organization that may operate multiple facilities |
| `Facility` | `id` | `name`, `country`, `city` | Physical production site |
| `Item` | `id` | `name`, `category` | Unified type for components, subassemblies, finished products |
| `Customer` | `id` | `name` | Buying organization |
| `Order` | `id` | `status`, `due_date` | First-class order lifecycle entity |
| `Incident` | `id` | `type`, `start_date`, `status`, `description` (optional) | First-class disruption event; descriptive attrs may be unknown (M4.1) |

### Entity identity semantics

Canonical identifiers are stable, human-readable codes (`SUP-001`, `FAC-001`, …). Uniqueness is enforced within each label by Neo4j uniqueness constraints and by application validation of the source dataset.

### Item as a unified entity type

An `Item` may be a raw component, subassembly, or finished product. Role is contextual:

- An item may be sold on an order **and** used as a BOM constituent.
- Mutually exclusive subtypes are intentionally avoided in M1.

### Allowed property values

**Item.category**

- `component`
- `subassembly`
- `finished_product`
- `raw_material`

**Order.status**

- `pending` — included in exposure queries
- `completed` — excluded from pending exposure
- `cancelled` — excluded from pending exposure

**Incident.type** (optional under M4.1)

- `outage`
- `quality_issue`
- `natural_disaster`
- `labor_strike`
- absent / `None` — canonical classification unknown (preserve original description / raw label when available)

**Incident.status** (optional under M4.1)

- `open`
- `resolved`
- `mitigated`
- absent / `None` — status unknown (not evidence that the incident remains open)

**Incident.start_date** may also be unknown. **Incident.description** stores the original extracted event description when available; structured historical records typically omit it.

Exposure queries do **not** filter by incident status. Resolved incidents remain queryable for historical structural analysis. Unknown status is not treated as confirmed open or confirmed resolved. Callers must interpret status when assessing *current* operational risk.

**Dates** are ISO calendar dates (`date` in Neo4j / `date` in Python).  
**Quantities** are strictly positive floats.  
**Lead times** (`lead_time_days`) are non-negative integers when known; under M4.1 they may be absent on an otherwise valid `PRODUCES` edge. Absence is not zero.

## Relationship semantics

```text
(Supplier)-[:OPERATES]->(Facility)
(Facility)-[:PRODUCES]->(Item)
(Item)-[:USED_IN]->(Item)
(Item)-[:REQUIRED_BY]->(Order)
(Customer)-[:PLACES]->(Order)
(Incident)-[:AFFECTS]->(Facility)
```

### OPERATES

- Meaning: supplier organization operates the facility.
- Direction: Supplier → Facility.
- Cardinality (intended): Supplier 1..* Facility; Facility exactly 1 Supplier in the source model.
- Properties: none.
- Limitation: ownership/contractual nuances are not modeled.

### PRODUCES

- Meaning: known production source for an item at a facility.
- Direction: Facility → Item.
- Cardinality: many-to-many.
- Properties: `lead_time_days` (non-negative int when known; optional under M4.1).
- Limitation: does not encode capacity, qualification status, or allocation.
- Structural traversal includes edges with unknown lead time; queries that need a known lead time must require it explicitly.

### USED_IN

- Meaning: constituent item is used in a parent item (BOM edge).
- Direction: **constituent → parent** so exposure propagates along dependency direction.
- Example: `(Sensor)-[:USED_IN]->(Controller)-[:USED_IN]->(Pump)`.
- Cardinality: many-to-many; BOM must be acyclic; no self-loops.
- Properties: `quantity` (strictly positive).
- Limitation: does not encode substitutes, revisions, or effectivity windows.

### REQUIRED_BY

- Meaning: item is an **explicit order line**, not a transitive component requirement.
- Direction: Item → Order.
- Cardinality: Order 1..* Item lines; Item 0..* Orders.
- Properties: `quantity` (strictly positive).

### PLACES

- Meaning: customer placed the order.
- Direction: Customer → Order.
- Cardinality: each Order has exactly one Customer in the source dataset.
- Properties: none.

### AFFECTS

- Meaning: incident impacts a facility.
- Direction: Incident → Facility.
- Cardinality: Incident 1..* Facilities; Facility 0..* Incidents.
- Properties: none.
- Important: an incident affecting one facility does **not** imply impact on sibling facilities of the same supplier.

## Mermaid domain model diagram

```mermaid
erDiagram
    Supplier ||--o{ Facility : OPERATES
    Facility ||--o{ Item : PRODUCES
    Item ||--o{ Item : USED_IN
    Item ||--o{ Order : REQUIRED_BY
    Customer ||--o{ Order : PLACES
    Incident ||--o{ Facility : AFFECTS

    Supplier {
        string id PK
        string name
    }
    Facility {
        string id PK
        string name
        string country
        string city
    }
    Item {
        string id PK
        string name
        string category
    }
    Customer {
        string id PK
        string name
    }
    Order {
        string id PK
        string status
        date due_date
    }
    Incident {
        string id PK
        string type "optional"
        date start_date "optional"
        string status "optional"
        string description "optional"
    }
```

## Validation rules

### Neo4j constraints

- Unique `id` on Supplier, Facility, Item, Customer, Order, Incident.

### Application-level source validation

- Non-empty unique identifiers per entity type.
- Required identities and types (Pydantic); descriptive incident/lead-time fields may be unknown (M4.1).
- Controlled enums for statuses/categories/types **when present**; invalid non-null values are rejected.
- Referential integrity for relationship endpoints.
- Positive quantities; non-negative lead times when present.
- No self-referential or cyclic BOM edges.
- Every order has exactly one customer and ≥1 line item.
- Every incident affects ≥1 facility.
- Duplicate relationship rows detected; conflicting duplicates rejected.

### Graph-level consistency notes

BOM acyclicity and cardinality checks in M1 are applied to the **incoming source dataset**. They are not continuously re-validated against arbitrary concurrent graph mutations. Do not assume global graph consistency beyond what ingestion and constraints guarantee.

### Ownership consistency during ingestion (targeted M1 guarantee)

Under a single-writer assumption, ingestion rejects runs that would associate:

- an existing `Order` with a **different** `Customer` than an already stored `PLACES` edge, or
- an existing `Facility` with a **different** `Supplier` than an already stored `OPERATES` edge.

Rejected updates raise an error and roll back the ingestion write transaction. Existing ownership edges are **not** deleted. This is **not** full source synchronization, deletion propagation, temporal modeling, or concurrent-writer conflict resolution.

## Explicit versus derived knowledge

| Kind | Examples |
|---|---|
| Direct facts | OPERATES, PRODUCES, USED_IN, REQUIRED_BY, PLACES, AFFECTS, node properties |
| Derived facts | Transitive dependents, pending-order exposure, customer exposure, evidence paths, alternative unaffected producers, single-source classification |

Derived incident→order or incident→customer edges are **not stored**.

## Potential exposure versus confirmed impact

A production disruption creates **potential structural exposure** through supply dependencies. It does **not** by itself prove that:

- an order will be delayed,
- a product cannot be manufactured,
- inventory cannot cover demand,
- an alternative facility can absorb load.

Factors outside M1 scope include inventory, allocation, capacity, qualification, scheduling, transport lead times, disruption duration, and recovery plans.

## Known alternatives versus feasible mitigation

Q6 returns facilities that **also produce** a directly exposed item and are **not affected** by the same incident. This is a *known alternative source* in the graph, not verified mitigation capacity. Absence of alternatives in the graph does not prove that none exist in the real world.

## Completeness assumptions

Queries answer questions over **known recorded facts** only. Missing PRODUCES/USED_IN edges are treated as absence of knowledge in this dataset, not as negative proof about the physical supply chain.

Q3/Q4/Q5 additionally bound `USED_IN` traversal by a configurable `max_depth` (default 10). Results are exhaustive **within that bound**. A missing deeper dependent must not be read as proof that no deeper dependency exists beyond the bound or outside the graph.

## Lightweight domain model vs formal OWL ontology

This Neo4j labeled property graph is a lightweight operational domain model. It is **not** a formal OWL ontology: there are no RDF triples, class axioms, SHACL shapes, or SPARQL endpoints in M1.

## Modeling decisions and trade-offs

1. **Unified Item** — simpler BOM traversal; less rigid typing.
2. **Supplier ≠ Facility** — preserves facility-scoped incidents.
3. **Order and Incident as entities** — supports lifecycle and multi-endpoint links.
4. **Derived exposure only** — avoids stale stored conclusions as data changes.
5. **No inventory/capacity** — keeps M1 focused and auditable.

## Competency questions

1. Facility production (Q1)
2. Direct dependencies (Q2)
3. Transitive dependencies (Q3)
4. Pending order exposure (Q4)
5. Customer exposure with evidence paths (Q5)
6. Alternative production sources (Q6)
7. Single-source items (Q7)

Traversal depth defaults to 10 `USED_IN` hops (configurable via `MAX_TRAVERSAL_DEPTH` / `--max-depth`). Deeper dependencies are not returned; the limit is explicit.

**Executable Cypher source of truth:** `src/supply_chain_kg/queries.py`.  
Files in `queries/*.cypher` are illustrative Browser examples that hardcode the default depth.

**Q5 evidence reconstruction:** each evidence row provides incident, facility, directly affected item, `bom_path_item_ids`, `bom_relationship_types` (BOM segment only), ordered item, order, and customer. Reconstruct:

```text
Incident -AFFECTS-> Facility -PRODUCES-> directly_affected_item
  -USED_IN*-> … (bom_path_item_ids) …
  -REQUIRED_BY-> Order <-PLACES- Customer
```

## Current modeling limitations

- No temporal effectivity or revisioned BOMs.
- No deletion reconciliation on re-ingestion (removed source rows remain in Neo4j).
- Ownership conflicts are rejected; ownership edges are not auto-rewritten.
- No capacity, inventory, or substitution modeling.
- No formal ontology constraints beyond application validation + uniqueness.
