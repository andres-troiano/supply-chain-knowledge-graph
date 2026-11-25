# M5.1 Closure Report — Graph Retrieval Foundation

**Milestone status:** **CLOSED** (pending owner review)  
**Date:** 2026-11-25  
**Objective:** Deterministic structured retrieval over the frozen M5.0 non-oracle graph — **not** full GraphRAG.

---

## A. Executive summary

M5.1 delivers a typed retrieval contract and public Python API covering entity-by-ID lookup, Q1–Q7 adapters, bounded explanatory path selection, and provenance enrichment. Computed answers are independent of context limits. Reachability uses existing domain Cypher; explanations use multi-source BOM BFS. No NL interpretation, embeddings, Text-to-Cypher, or LLM generation.

**Blockers:** none for the M5.1 acceptance criteria as verified.

---

## B. Implementation architecture

| Module | Role |
|---|---|
| `src/supply_chain_kg/retrieval/models.py` | Request / answer / context / coverage types |
| `serialize.py` | JSON-compatible serialization |
| `entities.py` | Entity retrieval by canonical ID |
| `operations.py` | Q1–Q7 adapters |
| `paths.py` | BOM adjacency + BFS path selection |
| `evidence.py` | Fact enrichment, quote resolution, fact_evidence |
| `api.py` / `__init__.py` | Public dispatcher and exports |

Answer computation reuses `supply_chain_kg.queries` (Q1–Q7). Context enrichment is additive.

---

## C. Traversal and path selection

- **Approach:** multi-source BFS over `USED_IN` (component→parent); exposure paths prepend Incident→Facility→PRODUCES and append REQUIRED_BY (/PLACES).
- **Depth:** explicit `max_bom_depth`; historical default 10 unchanged; demos use up to 17 on M5.0.
- **Reachability ≠ path enumeration:** distinct order/customer/item sets from domain queries; paths only for selected explained entities.
- **Selection:** shortest-first, stable tie-break, `max_paths_per_entity`, path dedup.
- **Limitations:** `k>1` is not proven global top-k; Q3 domain query still enumerates paths for min_depth in the answer payload metadata.

---

## D. Provenance and evidence

Reused: `get_relationship_provenance`, `get_attribute_provenance`, `get_non_accepted_assertions`, `relational_fact_id`.

Combined structured + documentary support verified (e.g. `FACT-GFAC-003901-GITM-0068-PRODUCES`). Attribute conflicts without alternate AttributeFact nodes are exposed via non-accepted claims and optional `alternate_claims` enrichment. Dedup by fact_id / record_uid / assertion_uid / decision_uid. Remaining pattern: one provenance call per unique fact per request (acceptable).

---

## E. Representative M5.0 examples

From rematerialized test graph (`CanonicalFact` count **1620**). Demo output: `benchmark_output/m5_1_retrieval_demos.json`.

| # | Scenario | Result (actual) |
|---|---|---|
| 1 | Documentary incident entity | `DOCINC-GDOC007-EV1`; `type`/`status` unknown; description present |
| 2 | Facility production + provenance | `GFAC-000101` → 4 items; provenance_availability=`full` |
| 3 | Shallow exposure (depth 0) | Selected incident → **11** distinct pending orders |
| 4 | Deep exposure (depth 17) | Same incident → **140** orders; 5 explained; 9 paths; 32 facts; ~30 source records + 4 documentary assertions; ~70KB serialized; total wall ~180–270ms |
| 5 | Converging paths | Answer still **140**; multiple selected paths for several orders; facts deduped |
| 6 | Combined provenance | `FACT-GFAC-003901-GITM-0068-PRODUCES`: structured + documentary + attribute support |
| 7 | Alternate attribute claim | e.g. `FACT-GFAC-000301-GITM-0134-PRODUCES`: claimed lead time **9** vs canonical **23** (`attribute_conflict`, not canonical support) |
| 8 | Alternatives / single-sourced | Q6 sample with `no_known_unaffected_alternative`; Q7 **59** single-sourced items (graph-scoped) |

Selected deep-exposure incident: `DOCINC-GDOC035-EV1`.

---

## F. Verification

- Q1–Q7 answers match domain queries on M1 synthetic fixture.
- Diamond fixture: one distinct order; 1 vs 2 paths does not change answer; shared facts deduped; paths connected.
- Answer invariant under varying context limits.
- Depth 0 vs 10 changes reachability as expected.
- Unprovenanced M1 edges remain retrievable with explicit missing provenance.
- Serialization and determinism checked in unit/integration tests.

---

## G. Lightweight diagnostics

Deep exposure (`DOCINC-GDOC035-EV1`, depth 17, 5 entities × ≤2 paths, provenance on):

| Metric | Approx. |
|---|---|
| Answer computation | ~6 ms |
| Path retrieval | ~80–110 ms |
| Evidence enrichment | ~180 ms |
| Provenance calls | = unique facts (e.g. 32) |
| Serialized context | ~70 KB |

No formal benchmark. Path explosion avoided for explanations by BFS bounds; Q5 domain path_count may still be large if callers use the raw query.

---

## H. Tests and integrity

| Suite | Result |
|---|---|
| Unit `tests/unit/retrieval` | **9 passed** |
| Integration `tests/integration/test_retrieval_m51` | **9 passed** |
| Full `tests/unit` + `tests/integration` | **403 passed**, 0 failed, 0 skipped |

- Frozen M5.0 artifacts unchanged (offline rematerialize only on test DB `:7688`).
- No paid API calls; no OpenAI key required for retrieval.
- No Git staging/commits/pushes performed by the agent.

---

## I. Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Entity retrieval by known ID | **Met** |
| 2 | Q1–Q7 via retrieval foundation | **Met** |
| 3 | Domain semantics preserved | **Met** |
| 4 | Answer independent of context limits | **Met** |
| 5 | Converging-path distinct results | **Met** |
| 6 | Selected paths ordered/valid | **Met** |
| 7 | Effective traversal depth explicit | **Met** |
| 8 | Deterministic bounded path selection | **Met** |
| 9 | Avoid unnecessary exhaustive path enum / document limits | **Met** (context BFS; Q3 domain path enum noted) |
| 10 | Provenance enrichment | **Met** |
| 11 | Combined structured/documentary support | **Met** |
| 12 | Relationship vs attribute evidence | **Met** |
| 13 | Non-accepted / alternate separate | **Met** |
| 14 | Unknown / unavailable provenance | **Met** |
| 15 | Coverage limitations explicit | **Met** |
| 16 | Serializable typed contract | **Met** |
| 17 | M5.0 representative demos | **Met** |
| 18 | Relevant tests pass | **Met** (see H) |
| 19 | Frozen artifacts intact | **Met** |
| 20 | No paid LLM/embedding calls | **Met** |

---

## J. Next milestone (M5.2)

Recommended start: **controlled Text-to-Cypher** that emits operation parameters or bounded Cypher against the same `RetrievalResult` contract — reuse answer/context/coverage without claiming provenance completeness for arbitrary aggregations. Do not implement M5.2 in this milestone.

---

## Files created or modified (M5.1)

- `src/supply_chain_kg/retrieval/*` (new package)
- `tests/unit/retrieval/*`, `tests/integration/test_retrieval_m51.py`
- `scripts/m5_1_retrieval_demo.py`
- `docs/m5_1_graph_retrieval.md`, `docs/m5_1_closure_report.md`
- README / roadmap updates
