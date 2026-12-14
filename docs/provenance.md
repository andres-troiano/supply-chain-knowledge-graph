# Provenance Architecture (M4.2 / M4.3)

**Status:** Implemented  
**Closure:** [`m4_2_closure_report.md`](m4_2_closure_report.md), [`m4_3_closure_report.md`](m4_3_closure_report.md)  
**Primary package:** `supply_chain_kg.provenance`

M4.2 adds a hybrid provenance layer on top of the existing canonical Neo4j graph. Direct domain relationships remain the primary traversal surface (Q1–Q7). Selectively reified facts, documentary assertions, construction decisions, and structured source records are persisted so evidence is recoverable for future GraphRAG without replacing the M1–M3 construction pipelines.

M4.3 adds a **narrowly scoped authorized incident-status update** on top of that layer (enrichment and revision), distinct from ordinary Dataset upserts.

**Current-status note.** The operational provenance overlay remains Neo4j-based. A later complementary RDF representation of the same persisted assertions, decisions, and provenance is documented in [`semantic_provenance.md`](semantic_provenance.md). That overlay is offline and does not replace this architecture.

---

## 1. Hybrid representation

```text
Canonical (unchanged for domain queries)
  (Subject)-[:PREDICATE {fact_id}]->(Object)

Provenance overlay (Prov* / CanonicalFact / AttributeFact)
  ProvDocument -[:PROV_HAS_ASSERTION]-> ProvAssertion
               -[:PROV_HAS_DECISION]-> ProvDecision
  ProvDecision -[:PROV_SUPPORTS_FACT|PROV_RELATES_TO_FACT|PROV_NEGATES_FACT]-> CanonicalFact
  ProvDecision -[:PROV_SUPPORTS_ATTRIBUTE]-> AttributeFact
  ProvSourceRecord -[:PROV_SUPPORTS_FACT]-> CanonicalFact
  ProvSourceRecord -[:PROV_SUPPORTS_ATTRIBUTE]-> AttributeFact
  CanonicalFact -[:PROV_HAS_ATTRIBUTE]-> AttributeFact
```

- **Direct edges** answer structural questions.
- **`CanonicalFact`** reifies a relational proposition `(subject, predicate, object)` for evidence attachment.
- **`AttributeFact`** reifies a typed value on an entity or relational fact so relationship-level support is not confused with attribute-level support.
- Provenance relationship types use the `PROV_` prefix and are excluded from domain query patterns.

The ASCII sketch is schematic. The implemented write path attaches construction decisions to assertions (`ProvAssertion -[:PROV_HAS_DECISION]-> ProvDecision`). Documents remain the source of assertions (`ProvDocument -[:PROV_HAS_ASSERTION]-> ProvAssertion`).

---

## 2. Physical Neo4j schema

### Node labels

| Label | Identity property | Role |
|---|---|---|
| `ProvDocument` | `document_id` | Source document metadata (+ optional text / content_hash) |
| `ProvAssertion` | `assertion_uid` | Extracted assertion (`{document_id}:{local_assertion_id}`) |
| `ProvDecision` | `decision_uid` | Construction / promotion outcome (`DEC-{candidate_id}`) |
| `CanonicalFact` | `fact_id` | Reified relational fact |
| `AttributeFact` | `attr_fact_id` | Value-specific attribute evidence target |
| `ProvSourceRecord` | `record_uid` | Structured source row contribution |

Uniqueness constraints are created by `ensure_provenance_constraints` when provenance is written.

### Relationship types (provenance only)

| Type | From → To | Meaning |
|---|---|---|
| `PROV_HAS_ASSERTION` | Document → Assertion | Document contains assertion |
| `PROV_HAS_DECISION` | Assertion → Decision | Construction evaluation of that assertion |
| `PROV_SUPPORTS_FACT` | Decision or SourceRecord → Fact | Accepted supporting evidence |
| `PROV_RELATES_TO_FACT` | Decision → Fact | Resolved but non-supporting / withheld / unresolved-with-endpoints |
| `PROV_NEGATES_FACT` | Decision → Fact | Negative polarity linked to a proposition |
| `PROV_SUPPORTS_ATTRIBUTE` | Decision or SourceRecord → AttributeFact | Evidence for that exact value |
| `PROV_HAS_ATTRIBUTE` | CanonicalFact → AttributeFact | Ownership when attribute lives on a fact |

Canonical domain labels (`Supplier`, `Facility`, `Item`, `Order`, `Customer`, `Incident`) and relationship types (`OPERATES`, `PRODUCES`, `USED_IN`, `REQUIRED_BY`, `PLACES`, `AFFECTS`) are unchanged. Covered edges receive an optional `fact_id` property linking to `CanonicalFact`.

### Compact schema diagram

```mermaid
flowchart LR
  Doc[ProvDocument] -->|PROV_HAS_ASSERTION| Asrt[ProvAssertion]
  Asrt -->|PROV_HAS_DECISION| Dec[ProvDecision]
  Dec -->|PROV_SUPPORTS_FACT| Fact[CanonicalFact]
  Dec -->|PROV_RELATES_TO_FACT / PROV_NEGATES_FACT| Fact
  Dec -->|PROV_SUPPORTS_ATTRIBUTE| Attr[AttributeFact]
  Src[ProvSourceRecord] -->|PROV_SUPPORTS_FACT| Fact
  Src -->|PROV_SUPPORTS_ATTRIBUTE| Attr
  Fact -->|PROV_HAS_ATTRIBUTE| Attr
  Subj((Canonical entity)) -->|PREDICATE fact_id| Obj((Canonical entity))
  Fact -. fact_id .- Subj
```

---

## 3. Identities

### Relational fact identity

Shared by M2 structured and M3 documentary paths via `relational_fact_id`:

| Predicate | Fact ID pattern |
|---|---|
| `AFFECTS` | `FACT-{incident}-{facility}` (matches existing M3) |
| `PRODUCES` | `FACT-{facility}-{item}-PRODUCES` (matches existing M3) |
| `OPERATES` | `FACT-{supplier}-{facility}-OPERATES` |
| `USED_IN` | `FACT-{constituent}-{parent}-USED_IN` |
| `REQUIRED_BY` | `FACT-{item}-{order}-REQUIRED_BY` |
| `PLACES` | `FACT-{customer}-{order}-PLACES` |

Identity depends only on `(subject, predicate, object)`. Descriptive attributes (e.g. lead time) do not change fact identity. Neo4j internal IDs are never used.

### Assertion and decision identity

- Assertion: `assertion_uid = {document_id}:{local_assertion_id}`
- Decision: `decision_uid = DEC-{candidate_id}` where `candidate_id` is already `{document_id}:{assertion_id}` in the construction pipeline

**Scope limitation:** identical candidate IDs with incompatible content are rejected at write time for documents (content_hash mismatch). Multi-run experiment versioning of alternate extractors/policies is out of scope; repeated identical ingestion is idempotent.

### Attribute fact identity

`ATTR-{owner_kind}-{owner_id}-{attribute_name}-{value}` where `owner_kind` is `entity` or `fact`.

### Structured source record identity

`SRC-{dataset_id}-{source_system}-{record_type}-{record_key}` using natural/composite keys (not opaque row numbers).

---

## 4. Documentary provenance

Built by `build_documentary_provenance(ConstructionRunResult, documents)`:

1. Persist every evaluated assertion (accepted, withheld, rejected, unresolved, negative).
2. Persist the construction decision and reason codes.
3. Link **supporting** decisions to `CanonicalFact` / `AttributeFact` only when the promotion disposition is an eligible corroboration/novel path.
4. Link negative / non-supporting resolved decisions without treating them as accepted support.
5. Attribute contributions are recorded only for values the candidate actually states (incident type/start_date/status/description; PRODUCES lead_time_days when known and non-ambiguous).

Entry point: `supply-chain-kg-construct materialize --construction-run <path>` (optional). Without a construction run, materialization remains canonical-only.

---

## 5. Structured-source lineage

Built by `build_structured_provenance(ReconstructionResult, sources, resolution=...)`.

M2 `LineageEntry` was micro-extended so accepted contributions carry complete natural keys and optional `attribute_contributions`:

| Relationship | Source | Record key |
|---|---|---|
| `OPERATES` | ERP affiliation | `{supplier_code}:{plant_code}` |
| `PRODUCES` | Procurement sourcing | `{site_id}:{item_code}` |
| `USED_IN` | ERP BOM | `{constituent}:{parent}` |
| `REQUIRED_BY` | ERP order line | `{order_number}:{item_code}` |
| `PLACES` | ERP order | `{order_number}` |
| `AFFECTS` | Risk impact | `{incident_ref}:{location_id}` |

Incident attributes (`type`, `start_date`, `status`) are attributed to the **incident** record, not the impact row. Quarantined / rejected records are not written as supporting evidence. M1 synthetic ingestion does not invent ERP/procurement/risk provenance (`ingest_dataset` / provenance=None).

Entry points: `supply-chain-kg integrate-fixture` and `evaluate-oracle-fixture` write structured provenance atomically with the reconstructed dataset.

---

## 6. Attribute-level provenance

Relationship existence and attribute values have independent evidence links.

Example:

- Assertion A supports `FAC produces ITM` without lead time → `PROV_SUPPORTS_FACT` only.
- Assertion B supports the same fact **and** `lead_time_days=15` → fact support plus `PROV_SUPPORTS_ATTRIBUTE` to `ATTR-fact-FACT-…-lead_time_days-15`.

**Acceptance vs `AttributeFact`:** an `AttributeFact` node is a value-specific evidence target. It does **not** imply that the value is the accepted canonical state. Acceptance is the property on the canonical entity or relationship. Retrieval (`get_attribute_provenance`) returns:

- `canonical_value` — live graph property (may be null → unknown)
- `canonical_support` — evidence linked only to the AttributeFact matching that value
- `alternate_claims` — other AttributeFacts for the same slot (never merged into canonical support)

Supporting dispositions create AttributeFacts only for values they actually contribute. Conflicting or non-accepted claims (e.g. `attribute_conflict`) remain on `ProvDecision` JSON and may link via `PROV_RELATES_TO_FACT` / `PROV_NEGATES_FACT`, without becoming attribute support for the wrong value.

`PROV_NEGATES_FACT` records a negative polarity assertion about a proposition; it is not a verified semantic contradiction.

M4.1 semantics are preserved: missing attributes stay unknown; missing incoming values do not erase known values or invent attribute facts.

---

## 7. Accepted vs non-supporting evidence

| Role | Link type | Retrieval |
|---|---|---|
| Accepted support | `PROV_SUPPORTS_FACT` / `PROV_SUPPORTS_ATTRIBUTE` | `get_relationship_provenance` / `get_attribute_provenance` |
| Negative | `PROV_NEGATES_FACT` | `get_non_accepted_assertions` |
| Withheld / rejected / non-supporting (resolved) | `PROV_RELATES_TO_FACT` | `get_non_accepted_assertions` |
| Unresolved (no endpoints) | Decision only; no fact node fabricated | Document-scoped non-accepted retrieval |

There is no automatic contradiction detection or truth discovery.

---

## 8. Persistence and consistency

- `ingest_dataset_with_provenance(session, dataset, bundle)` writes canonical entities/relationships and provenance in **one** Neo4j write transaction.
- Idempotent MERGEs on all provenance identities; repeated identical ingest does not duplicate nodes or erase known attributes.
- Direct relationships receive `fact_id` via `COALESCE(r.fact_id, $fact_id)` so existing bindings are preserved.
- Document content_hash mismatch raises `ProvenanceIntegrityError` (no silent overwrite).
- Default / M1 path with `provenance=None` remains valid and unprovenanced.

---

## 9. Retrieval API

Module: `supply_chain_kg.provenance.retrieve`

| Helper | Use |
|---|---|
| `get_relationship_provenance` | Fact id or `(predicate, subject, object)` → supporting assertions + structured records |
| `get_attribute_provenance` | `(owner_kind, owner_id, attribute_name)` → value-specific evidence |
| `get_non_accepted_assertions` | By `fact_id` or `document_id` |
| `get_path_provenance` | Demo: Incident→Facility→Item path enriched with fact provenance |

### Example Cypher

```cypher
MATCH (f:CanonicalFact {fact_id: $fact_id})
OPTIONAL MATCH (dec:ProvDecision)-[:PROV_SUPPORTS_FACT]->(f)
OPTIONAL MATCH (a:ProvAssertion {assertion_uid: dec.assertion_uid})
OPTIONAL MATCH (d:ProvDocument)-[:PROV_HAS_ASSERTION]->(a)
OPTIONAL MATCH (s:ProvSourceRecord)-[:PROV_SUPPORTS_FACT]->(f)
RETURN f, collect(DISTINCT a) AS assertions, collect(DISTINCT s) AS sources, collect(DISTINCT d) AS documents
```

```cypher
MATCH (af:AttributeFact {owner_kind: 'fact', owner_id: $fact_id, attribute_name: 'lead_time_days'})
OPTIONAL MATCH (x)-[:PROV_SUPPORTS_ATTRIBUTE]->(af)
RETURN af.value AS value, labels(x) AS evidence_labels, x
```

```cypher
MATCH (inc:Incident {id: $incident_id})-[r:AFFECTS]->(fac:Facility)
RETURN r.fact_id AS fact_id, fac.id AS facility_id
```

---

## 10. Coverage and limitations

**In scope / implemented**

- Hybrid direct + reified facts for six M2 relationship types + M3 AFFECTS/PRODUCES documentary path
- Documentary assertions, decisions, evidence spans / qualifiers
- Structured natural-key lineage with M2 micro-extension
- Attribute provenance for incident descriptive fields and PRODUCES lead time
- Atomic idempotent ingest; retrieval helpers for GraphRAG prep

**Out of scope / deferred**

- General event sourcing, retraction, versioning of decisions across extractor/policy experiments
- Automatic conflict / contradiction resolution
- Exhaustive field-level lineage for every domain property
- GraphRAG, embeddings, answer generation (M5)
- Fabricated provenance for M1 synthetic baseline

A complementary RDF representation of this overlay is documented in `docs/semantic_provenance.md`. That representation does not change Neo4j retrieval, promotion, or authorization behavior.

**Known limitations**

- Documentary construction currently materializes AFFECTS/PRODUCES facts; other predicates are not documentary construction targets today.
- AttributeFact identity encodes the value string; conflicting claimed values coexist as separate AttributeFact nodes without automatic reconciliation.
- Unprovenanced M1 edges remain valid; absence of `fact_id` means provenance unavailable, not “false.”

---

## 11. Authorized incident-status update (M4.3)

Elementary knowledge maintenance for one attribute: `Incident.status`.

### Operation

```python
from supply_chain_kg.provenance import (
    update_incident_status,
    UpdateAuthorization,
    StatusUpdateEvidence,
)

update_incident_status(
    session,
    incident_id=...,
    expected_status=...,   # None = unknown; else IncidentStatus
    new_status=...,
    evidence=StatusUpdateEvidence(...),
    authorization=UpdateAuthorization(...),
)
```

**Preconditions:** existing canonical incident; valid target status; explicit authorization; positive endorsed asserted evidence whose `asserted_status` and `incident_id` match the target; current graph status equals `expected_status`.

**Enrichment vs revision:** unknown→known (e.g. `None`→`open`) and known→known (e.g. `open`→`resolved`) both require this path when authorization and evidence are needed. Construction still does **not** apply attribute updates to existing incidents.

**Decision metadata:** `ProvDecision` with disposition `authorized_attribute_update`, plus `update_attribute`, `previous_value`, `new_value`, `authorization_json`. Stable decision uid via `status_update_decision_uid`.

**Atomicity / idempotence:** validation + provenance + status SET in one write transaction. Identical successful updates are no-ops (decision already present) and will **not** revert a later status. Wrong expected-status fails with no writes. Assumption: single-writer / sequential processing.

**Retrieval after revision:** `get_attribute_provenance` — `canonical_value` / `canonical_support` for the current status; prior values remain under `alternate_claims` with their original decisions. This is retained evidence, not a full acceptance timeline.

**Historical AFFECTS:** resolving status does not delete AFFECTS; Q4/Q5 remain structural exposure queries (not confirmed current operational impact).

### Ordinary ingestion safeguard

Ordinary `ingest_dataset` **rejects** incompatible known→known incident-status overwrites (`IncidentStatusMutationError`) and directs callers to `update_incident_status`.

Still allowed without the update API:

- Initial incident creation
- Unknown→known status via Dataset upsert
- Identical status re-ingest
- Missing incoming status (preserves known via COALESCE)
- Other attributes / relationship types (unchanged)

Other attributes can still be overwritten by Dataset ingest where applicable; only incident `status` has this narrow gate.
