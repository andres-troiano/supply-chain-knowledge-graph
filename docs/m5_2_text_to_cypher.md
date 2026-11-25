# M5.2 — Controlled Text-to-Cypher Retrieval

Offline implementation stage for dynamically generated, validated, read-only Cypher over the frozen M5.0 graph.

**Status:** Closed pending owner review (offline foundation + authorized real-model pilot).  
**Pilot artifacts:** `retrieval_output/text_to_cypher/pilot_m5_2/` · Closure: [`m5_2_closure_report.md`](m5_2_closure_report.md)

Distinct from M5.1 structured Q1–Q7 adapters: Text-to-Cypher generates Cypher dynamically; it does not select predefined domain operations.

---

## Architecture

```text
NL question → schema/semantics + entity candidates
           → structured LLM generation (or simulated/fixed input)
           → restricted-subset validation
           → Neo4j EXPLAIN + query_type == 'r'
           → controlled read execution
           → result normalization
           → optional M5.1 evidence enrichment
           → RetrievalResult
```

Package: `supply_chain_kg.text_to_cypher`

Public entry: `retrieve_text_to_cypher(...)`

Independently testable: candidates, prompt, generator, `validate_cypher`, EXPLAIN, execute, enrich.

---

## Schema and domain semantics

- Versioned schema: `SCHEMA_VERSION = m5.2-canonical-schema-1.0.0` (`schema.py`)
- Canonical labels only: Supplier, Facility, Item, Customer, Order, Incident
- Relationships: OPERATES, PRODUCES, USED_IN, REQUIRED_BY, PLACES, AFFECTS
- Provenance / CanonicalFact / AttributeFact labels are **disallowed** in generated queries
- Domain semantics: `semantics.py` (USED_IN direction, pending filter, exposure ≠ disruption, DISTINCT counts, unknown ≠ zero, …)

---

## Entity identification

1. **Known-entity mode** — caller supplies verified IDs (`KnownEntity`); existence/type checked.
2. **Natural-language mode** — lexical candidates: exact ID, exact name, item-catalog aliases, substring, RapidFuzz fuzzy. Scores are **not** calibrated probabilities. Ambiguity is preserved.

No embeddings. No oracle/reference-world IDs.

---

## Generation

- Structured output: `ProviderCypherGeneration` (status, cypher, parameters, assumptions, abstentions)
- Statuses: `query_generated` | `ambiguous` | `unresolved_entity` | `unsupported`
- Config/cache/ledger isolated under `retrieval_output/text_to_cypher/` (not M3/M5.0 ledgers)
- Prompt id: `t2c-schema-v1` (hashed with schema/semantics/subset versions)
- Recommended initial model (pilot): `gpt-5.4-mini-2026-03-17` (existing repo snapshot)
- Default offline mode: `simulated` with injectable responder or `fixed_generation`

---

## Supported Cypher subset

Documented in `validate.subset_documentation()` / `SUPPORTED_SUBSET_VERSION`.

**Allow:** MATCH, OPTIONAL MATCH, WHERE, WITH, RETURN, DISTINCT, aggregations, ORDER BY, LIMIT/SKIP, UNWIND, CASE, bounded `*n..m` traversals, limited scalar functions.

**Reject:** CREATE/MERGE/SET/REMOVE/DELETE/DETACH, FOREACH, LOAD CSV, CALL, UNION, USE/admin, EXPLAIN/PROFILE in user query, backticks, unlabeled nodes, untyped relationships, unbounded `[*]`, provenance labels, oversized queries/params, nested parameter structures.

Validator is **token-aware and conservative**, not a complete Cypher parser. Uninterpretable syntax is rejected.

---

## Security and execution controls

| Layer | Mechanism |
|---|---|
| 1 | Restricted subset + schema allowlists |
| 2 | EXPLAIN + `ResultSummary.query_type == 'r'` |
| 3 | Driver `READ_ACCESS` / `execute_read` |
| 4 | Optional DBMS `server.databases.default_to_read_only=true` on disposable/test instance |

Neo4j **Community 5.26.4** has no per-user RBAC. DB-level read-only is instance-wide and requires restart.

**Live model-generated execution is gated** by `ExecutionLimits.allow_live_generated_execution` (default `False`). Future authorized runs must keep this default off and re-verify server-side read-only (`server.databases.default_to_read_only=true` on a disposable test instance after materialization) before enabling the gate.

Resource limits: query length, param size, max variable-length depth (default 17), planning/execution timeouts, row cap, serialized size, collection cell cap. Truncation and timeouts are explicit; timeouts prefer failure over partial-as-complete.

Repair: **at most one** attempt for eligible syntax/schema/parameter/EXPLAIN errors. No repair for policy/write/resource/empty results.

---

## Retrieval contract

Extends M5.1 `RetrievalResult` with optional Text-to-Cypher fields on `RetrievalRequest` / `RetrievalCoverage`.

- Answer payload: `{columns, rows, row_count, ...}` — not forced into Q1–Q7 shapes
- `semantic_correctness` defaults to `not_assessed`
- Aggregations without recoverable fact IDs: `supporting_fact_coverage=not_established`
- Evidence enrichment reuses M5.1 and does not change answer rows

---

## Offline demos

`scripts/m5_2_text_to_cypher_demo.py` → `benchmark_output/m5_2_text_to_cypher_demos.json`

Inputs are **hand-authored / simulated**, not measured LLM quality.

---

## Real-model pilot

See closure/pilot section in `docs/m5_2_pilot_proposal.md`. **Do not execute paid pilot without owner authorization.**

---

## Limitations

- Validator residual gaps vs full Cypher grammar
- Community Edition lacks fine-grained DB RBAC
- Lexical entity ID may fail descriptive references (M5.3)
- Executable ≠ semantically correct
- Query trace ≠ source evidence
