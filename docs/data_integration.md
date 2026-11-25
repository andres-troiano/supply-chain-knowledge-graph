# M2 — Heterogeneous Data Integration

## Business problem

Enterprise supply-chain knowledge is fragmented across systems that use different identifiers, schemas, and naming conventions. Reconstructing a canonical dependency graph requires schema mapping, entity linking against master data, and conservative relationship construction when identity is uncertain.

## Source architecture

```text
ERP (master catalog + BOM + orders)
Procurement (vendors/sites + PRODUCES)
Risk monitoring (orgs/locations + AFFECTS)
        |
        v
  Source adapters / schema mapping
        |
        v
  Entity linking (Supplier, Facility)
        |
        v
  Canonical reconstruction → M1 Dataset
        |
        v
  M1 validation → Neo4j ingestion → Q1–Q7
```

The three systems contribute **complementary** facts:

| System | Authoritative / contributed knowledge |
|---|---|
| ERP | Supplier & facility master catalog, `OPERATES`, BOM (`USED_IN`), customers, orders, order lines |
| Procurement | Production/sourcing (`PRODUCES`) via opaque vendor/site ids |
| Risk | Incidents and facility impacts (`AFFECTS`) via opaque org/location ids |

Items, customers, orders, and incidents use shared deterministic identifiers or crosswalks. **Item entity resolution is out of scope for M2.**

## Master catalog policy

ERP is the sole master catalog for supplier and facility identity. Matching methods may read ERP master attributes (name, registration country, facility city/country/address/postal code, operator). They must not read evaluation-only source-to-canonical mappings.

External ownership assertions (procurement vendor↔site) are used as soft matching context and consistency checks. They **never** silently overwrite authoritative ERP `OPERATES` relationships; conflicts are quarantined.

## Source schemas

See `supply_chain_kg.integration.source_models` for field-level schemas. Opaque identifiers (`PV-*`, `PS-*`, `RO-*`, `RL-*`) are independent of canonical `SUP-*` / `FAC-*` ids.

## Adapters and reconstruction

- `integration.adapters` loads CSVs, builds the master catalog, and extracts matching records.
- `integration.reconstruction` maps accepted facility links into `PRODUCES` / `AFFECTS`, copies ERP entities/relationships, quarantines unresolved endpoints and ownership conflicts, and validates the result with M1 `validate_dataset`.

Incidents with **no** accepted facility mappings are not persisted (M1 invariant). Partially resolved multi-facility incidents keep valid `AFFECTS` edges and are flagged as incomplete.

## Minimal lineage

Reconstruction records lightweight lineage from accepted source records to canonical entities/relationships. **M4.2** persists that lineage into Neo4j as `ProvSourceRecord` nodes linked to shared `CanonicalFact` / `AttributeFact` identities (complete natural keys for PRODUCES and AFFECTS; see [`provenance.md`](provenance.md)). Quarantined records are not treated as accepted support. Not a general event-sourced rewrite.

## Database safety

Benchmark live Neo4j **parity** checks use only the isolated test instance (`bolt://127.0.0.1:7688`) with existing fail-closed cleanup. The development database is never reset by M2 automation. Development integrity uses a deterministic full-content graph fingerprint.

## Downstream evaluation note

Comparative business-query metrics are computed in Python over reconstructed datasets. Neo4j Cypher execution is used for optional parity verification, not as the primary published metric source.
