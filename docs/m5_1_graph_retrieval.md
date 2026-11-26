# M5.1 — Graph Retrieval Foundation

Deterministic structured retrieval over the frozen M5.0 non-oracle development graph.

**Status:** Implemented foundation for subsequent GraphRAG strategies.  
**Does not implement:** natural-language query interpretation, embeddings, Text-to-Cypher, LLM answer generation, or semantic ranking.

---

## Objectives

Given an explicitly specified retrieval operation, known canonical entity IDs, and explicit traversal / context-selection parameters, recover:

1. A **computed answer** independent of explanatory context limits.
2. Optional **supporting context** (entities, facts, bounded paths, evidence).
3. Explicit **coverage and limitations**.

---

## Public interface

Package: `supply_chain_kg.retrieval`

| Function | Operation |
|---|---|
| `retrieve_entity` | Canonical entity + attributes by ID |
| `retrieve_facility_production` | Q1 |
| `retrieve_direct_dependencies` | Q2 |
| `retrieve_transitive_dependencies` | Q3 |
| `retrieve_exposed_orders` | Q4 |
| `retrieve_exposed_customers` | Q5 |
| `retrieve_alternative_sources` | Q6 |
| `retrieve_single_sourced_items` | Q7 |
| `retrieve_fact_evidence` | Relationship / attribute / non-accepted evidence |
| `retrieve(...)` | Typed dispatcher |

All operations are **read-only**. Use existing Neo4j session conventions.

Context selection is controlled by `ContextLimits`:

- `include_paths`
- `include_provenance`
- `include_non_accepted`
- `max_explained_entities`
- `max_paths_per_entity`

---

## Common retrieval contract

```text
RetrievalResult
  query: RetrievalRequest      # operation, IDs, effective scope, context limits
  answer: OperationAnswer      # operation-specific payload + qualifications
  context: RetrievedContext    # entities, facts, paths, evidence, alternate/non-accepted claims
  coverage: RetrievalCoverage  # answer completeness, path bounds, provenance availability
```

Serialization: `RetrievalResult.to_dict()` → JSON-compatible (dates, enums, Neo4j temporals).

Distinguish:

| Concept | Representation |
|---|---|
| Answer completeness within executed scope | `coverage.answer_complete_within_scope` |
| Path coverage | `supporting_paths_exhaustive` (`false` when bounded; `null` if not assessed) |
| Evidence availability | `provenance_availability` |
| Real-world knowledge completeness | never claimed; see `knowledge_scope_qualification` / answer qualifications |

Empty result sets do not imply false coverage ratios.

---

## Answer computation vs context selection

Domain answers reuse historical Q1–Q7 (`supply_chain_kg.queries`). Changing `max_explained_entities` or `max_paths_per_entity` must not change the computed answer set or counts.

Example: 140 distinct exposed orders with five explained paths still reports `distinct_order_count=140`.

---

## Reachability vs path enumeration

- **Reachability / distinct counts:** existing parameterized Cypher (Q3–Q5).
- **Explanatory paths:** multi-source BFS over a compact BOM adjacency (`retrieval/paths.py`), reconstructing ordered hops. Not “enumerate all Cypher paths then LIMIT”.

Historical Q3 still enumerates paths inside the domain query for `min_depth`; the retrieval adapter’s **context** uses bounded BFS and does not claim exhaustive alternate paths.

Default historical `max_bom_depth` remains **10**. Callers may pass a higher bound (e.g. 17) for M5.0 deep-exposure verification. Depth bounds are recorded in `coverage.max_bom_depth` / `query.effective_max_bom_depth`.

---

## Path-selection policy

1. Prefer shortest valid BOM paths (BFS).
2. Stable ordering by depth, facility id, start item, node sequence.
3. Up to `max_paths_per_entity` distinct paths per explained entity.
4. Deduplicate identical paths; share `CanonicalFactRef` / evidence by stable IDs.

Does **not** claim globally top-k shortest paths among all alternatives when `k > 1` unless that property is established. Selected paths remain connected.

---

## Evidence retrieval

Reuses:

- `get_relationship_provenance`
- `get_attribute_provenance`
- `get_non_accepted_assertions`
- `relational_fact_id` / stored `fact_id`
- `lookup_canonical_edge` / `ensure_fact_ref`

Behavior:

- Relationship existence evidence ≠ attribute-value support.
- Alternate / conflict claims stay in `alternate_claims` / `non_accepted_claims`.
- Documentary quotes resolved from document text + spans when available.
- Missing provenance is reported; canonical edges remain retrievable.
- Per-request fact-ID deduplication before provenance calls (N+1 across unique facts only).
- **`retrieve_fact_evidence` path parity:** `fact_id=...` and `(predicate, subject_id, object_id)` expose the same `relationship_attributes` and accurate `edge.exists` / `relationship_exists`. A provenance-only `CanonicalFact` anchor (e.g. withheld non-accepted claim) does **not** imply a positive canonical relationship.

Offline graph↔bundle consistency checks: `evaluation.provenance_consistency.check_graph_provenance_consistency`.

---

## Domain qualifications (preserved)

- Structural exposure ≠ operational disruption; incident status is not an automatic filter.
- Unknown lead time ≠ 0; unknown attributes remain unknown.
- `no_known_unaffected_alternative` ≠ proof that no alternative exists.
- Single-sourcing is within the represented graph only.
- Bounded traversal is not global exhaustiveness.

---

## Representative M5.0 demos

Script: `scripts/m5_1_retrieval_demo.py` (test Neo4j only; no paid APIs).

Offline rematerialization: [`m5_0_offline_materialization.md`](m5_0_offline_materialization.md).

Artifacts: `benchmark_output/m5_1_retrieval_demos.json`.

---

## Known limitations

- Q3/Q5 domain queries may still do heavy path collection for answer metadata; retrieval context is separately bounded.
- Multi-path BFS (`k > 1`) is a simple deterministic collector, not diversity-optimized.
- Entity attribute provenance is largely unsupported outside AttributeFact owners (reported as such).
- Attribute conflicts without persisted alternate `AttributeFact` nodes are surfaced via non-accepted assertions (+ optional `alternate_claims` enrichment).
- No token-budget assembly, NL routing, or generation.

---

## Tests

- Unit: `tests/unit/retrieval/`
- Integration: `tests/integration/test_retrieval_m51.py` (M1 fixture + diamond BOM + structured provenance)
