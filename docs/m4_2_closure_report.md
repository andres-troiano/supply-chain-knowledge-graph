# M4.2 — Persistent Assertions & Provenance Closure Report

**Status:** Implementation complete; pending owner review  
**Date:** 2026-11-25  
**Architecture reference:** [`provenance.md`](provenance.md), [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md)

No Git staging, commits, or pushes were performed.

---

## 1. Objective

Extend the canonical knowledge graph with persistent assertions, construction decisions, and granular provenance for documentary (M3) and basic structured (M2) sources, using a hybrid representation that preserves direct domain relationships.

---

## 2. Implementation summary

| Area | Change |
|---|---|
| Package | New `supply_chain_kg.provenance` (identity, models, structured, documentary, write, retrieve) |
| M2 lineage | Additive `LineageEntry` fields: complete natural keys, `object_canonical_id`, `record_type`, `attribute_contributions` |
| Persistence | `ingest_dataset_with_provenance` — single write txn for Dataset + ProvenanceBundle |
| CLI | `integrate-fixture` / `evaluate-oracle-fixture` emit structured provenance; construct `materialize --construction-run` emits documentary provenance |
| Retrieval | Relationship / attribute / non-accepted / path helpers |
| Tests | Unit (identity, lineage, documentary splits) + Neo4j integration (six rel types, cross-source, path, idempotence) |
| Docs | `docs/provenance.md`; README / integration / construction / design status updates |

Previous architecture stored M3 assertions in JSONL/artifacts and M2 lineage only in-memory/artifacts. Neo4j held direct canonical edges only. M4.2 adds selective reification and Prov* nodes without changing promotion policy or Q1–Q7 Cypher semantics.

---

## 3. Architectural decisions

### Previously approved

- Hybrid direct relationships + selective reification (B1 structured provenance)
- Shared fact IDs across M2/M3
- Attribute vs relationship evidence separation
- Non-accepted assertions preserved without promotion
- Atomic Neo4j persistence; no new database
- Owner-approved M2 lineage micro-extension when simpler than retrospective reconstruction

### Implementation choices introduced here

| Topic | Choice |
|---|---|
| Fact identity | Reuse M3 AFFECTS/PRODUCES patterns; suffix other M2 predicates |
| Assertion / decision IDs | `{doc}:{assertion}`; `DEC-{candidate_id}`; document content_hash guard |
| Attribute representation | Separate `AttributeFact` nodes (value-specific); not every domain property |
| Structured lineage | Build from accepted `ReconstructionResult.lineage` only |
| Existing-fact support | Eligible corroboration dispositions → `PROV_SUPPORTS_FACT` without duplicate edges |
| Non-accepted | `PROV_RELATES_TO_FACT` / `PROV_NEGATES_FACT`; unresolved without fabricated entities |
| Transaction boundary | Extend existing session write txn wrapping `_ingest_tx` + provenance MERGEs |
| Candidate/decision nodes | Single `ProvDecision` node carries candidate + promotion fields (cardinality 1:1) |
| Evidence spans | JSON properties on `ProvAssertion` (not separate span nodes) |

---

## 4. Structured provenance coverage

| Relationship | Source record key | Lineage micro-extension | Coverage |
|---|---|---|---|
| `OPERATES` | `{supplier}:{plant}` | Added object endpoint | Full for accepted ERP affiliations |
| `PRODUCES` | `{site_id}:{item_code}` | **item_code added** to key; lead_time contribution | Full for accepted sourcing |
| `USED_IN` | `{constituent}:{parent}` | Quantity contribution | Full for accepted BOM |
| `REQUIRED_BY` | `{order}:{item}` | Quantity contribution | Full for accepted lines |
| `PLACES` | `{order_number}` | — | Full for accepted orders |
| `AFFECTS` | `{incident_ref}:{location_id}` | **location_id added**; incident attrs separate | Full for accepted impacts |

**Micro-extension:** implemented (PRODUCES site:item; AFFECTS incident:location; ERP endpoints/attrs). Quarantined records excluded. M1 synthetic path intentionally has no structured provenance.

---

## 5. Representative examples

| Example | Origin | What it shows |
|---|---|---|
| Six-rel structured ingest | M1 heterogeneous fixture + oracle ER | Complete keys; fact_id on edges; no quarantine as support |
| Lead-time split | Controlled documentary unit fixture | Rel support without LT vs LT AttributeFact |
| Negative assertion | Controlled documentary unit fixture | `PROV_NEGATES_FACT`; excluded from supporting retrieval |
| Cross-source PRODUCES | Integration fixture | Structured + documentary → one `CanonicalFact`, one edge |
| Path provenance | Integration fixture | Incident→Facility→Item with enriched fact provenance |
| Unresolved assertion | Controlled unit fixture | Assertion+decision persisted; no fabricated fact |

---

## 6. Verification results

```text
uv run pytest -q
# 367 passed (0 skipped, 0 failed)
```

Includes focused closure tests in `tests/integration/test_provenance_closure.py`. Isolated test Neo4j (`neo4j-test`); development DB not cleared. Frozen M3 artifacts untouched. No new LLM calls.

---

## 7. Scope and limitations

Deferred: GraphRAG, conflict resolution, decision versioning across extractors, retraction, full field-level lineage, M4.3 updates.

Deviations: none material. Documentary fact reification focuses on AFFECTS/PRODUCES (current construction surface). Partial attribute coverage beyond the mandated descriptive fields is intentional (same-record quantity where trivial).

---

## 8. Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Direct + reified facts coexist | Satisfied |
| 2 | Shared fact IDs M2/M3 | Satisfied |
| 3 | Documents/assertions/spans recoverable | Satisfied |
| 4 | Construction decisions recoverable | Satisfied |
| 5 | Accepted facts ↔ supporting evidence | Satisfied |
| 6 | Existing facts can gain documentary support | Satisfied |
| 7 | Non-accepted recoverable, not promoted | Satisfied |
| 8 | Attribute vs relationship evidence | Satisfied |
| 9 | Basic M2 structured provenance | Satisfied |
| 10 | Actual contributing records only | Satisfied |
| 11 | No fabricated M1 structured provenance | Satisfied |
| 12 | Atomic canonical+provenance writes | Satisfied |
| 13 | Idempotent repeated ingest | Satisfied |
| 14 | Retrieval for GraphRAG prep | Satisfied |
| 15 | Q1–Q7 / promotion / M4.1 preserved | Satisfied (363 tests) |
| 16 | Tests pass / gaps reported | Satisfied |
| 17 | Frozen artifacts unchanged | Satisfied |
| 18 | Within agreed scope | Satisfied |

---

## 9. Focused closure verification (2026-11-25)

Narrow post-implementation checks (not a new milestone). Artifact: `construction_output/verification/m4_2_closure_demo.json`.

### Attribute semantics

- `AttributeFact` ≠ acceptance; canonical property decides the live value.
- `get_attribute_provenance` now exposes `canonical_value`, `canonical_support`, and `alternate_claims`.
- Evidence for value `99` is not returned inside support for canonical `15` (`tests/integration/test_provenance_closure.py::test_attribute_canonical_vs_alternate_evidence`).
- Conflict dispositions do not create AttributeFact support for the rejected value (`test_attribute_conflict_does_not_support_canonical_value`).
- `PROV_NEGATES_FACT` = negative proposition link, not verified contradiction.

### Pipeline corroboration

`construct_partition` on fixture oracle yields `FXDOC10:A1` as attribute corroboration of existing `FAC-001`→`ITM-001`. After structured+documentary merge ingest: shared `FACT-FAC-001-ITM-001-PRODUCES`, one edge, structured records preserved, FXDOC10 in supporting assertions; negatives excluded from supporting retrieval.

### Archived X0 fixture demo (isolated test Neo4j)

| Case | IDs | Outcome |
|---|---|---|
| Accepted PRODUCES | `FXDOC09:A1` → `FACT-FAC-002-ITM-004-PRODUCES` | Evidence quote + qualifiers recovered |
| Accepted AFFECTS + status | `FXDOC01:A2` → `FACT-DOCINC-FXDOC01-EV1-FAC-004`; status=`open` | Attribute support from same assertion |
| Negative | `FXDOC02:A2` (`negative_assertion`, withheld) | Recoverable via non-accepted retrieval; not supporting |
| Withheld conditional | `FXDOC04:A1` (`planned_or_conditional`) | Recoverable; not promoted |

Origin: archived `construction_output/runs/x0_fixture` (X0 oracle construction over fixture annotations). No new LLM calls.

### Historical evaluation isolation

`benchmark.py` change is confined to optional `materialize --construction-run`. `cmd_run`, metrics writers, frozen configs, and e2e paths that pass `FROZEN_PROMOTION_CONTROLS` are untouched. Default without `--construction-run` remains canonical-only `ingest_dataset`.

### Verification

```text
uv run pytest -q  →  367 passed
```

---

## 10. Completion status

**M4.2 remains ready for owner review and closure.** Owner should commit changes personally after review.
