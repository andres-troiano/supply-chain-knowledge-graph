# M6.2 Comparative Execution Report

**Status:** Primary comparative execution complete. 200/200 question-system outcomes captured. Formal correctness evaluation, rubric scoring, comparative interpretation, and the graph expansion experiment are deferred to M6.3.  
**World freeze (unchanged):** `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`  
**Benchmark freeze (unchanged):** `ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe`  
**Authority:** owner approval of `docs/m6_2_baseline_readiness_report.md` and the M6.2 primary execution brief.

This report records captured experimental outcomes. It does not score answers against references.

---

## 1. Frozen configuration

A/B freeze: `artifacts/m6_2_run/config/ab_frozen_config.json`  
SHA-256: `16d55516fca0d203b1fcd561f63ec089c54ee15285f11c930d485c0c3038884f`

| Parameter | Frozen value |
|---|---|
| Embedding model | `text-embedding-3-small`, 1536 dimensions |
| Similarity | exact cosine |
| Top-k | 12 |
| Lexical exact-ID boost | enabled for A and B |
| Retrieval unit | one record / card / document / catalog entry |
| Documents | whole-document units |
| Context budget | 3500 estimated tokens (`chars_div_4`) |
| Generation model | `gpt-5.4-mini-2026-03-17` |
| A/B prompt | `m6.2-rag-answer-v1` |
| Graph fallback | none |

**Exact-ID lexical boost policy (A and B):** extract IDs with `\b(?:[A-Z]{1,6}-[A-Z0-9]+|[A-Z]{3,5}\d{3}|[A-Z]{1,4}\d{2,}[A-Z0-9\-:]*)\b`. A unit matches when a query ID is a substring of `unit_id`, `embedding_text`, or metadata `source_ids`. Lexical hits are placed first with score `1.0`, then exact-cosine hits, deduplicated, and capped at top-k 12.

C1–C3 freeze: `artifacts/m6_2_run/config/c_systems_config.json`  
SHA-256: `112614ddedc27c3680b8667f5d9d5bf151511f19450bd44d6f9e703a25c698a0`

Preserved existing C configurations, with M6 world resources and `M6_BOM_DEPTH=10`. C2 communicated generator depth 10; validator ceiling remained 17. Generation `max_output_tokens` was set to 2048 for all five systems so complete set-valued answers could be communicated. Retrieval parameters were not searched.

No further parameter search was performed.

---

## 2. Preflight

`artifacts/m6_2_run/preflight_report.json` — **ok**.

| Check | Result |
|---|---|
| M6 world integrity vs manifest | 0 mismatches / 0 missing; freeze hash unchanged |
| M6 extra unlisted files | 61, all under `reference/benchmark/` added after world freeze |
| M5 artifact integrity | 0 mismatches / 777 files; freeze `fbbdbf11…` unchanged |
| Benchmark file hashes vs `BENCHMARK_FREEZE.json` | 0 mismatches; recomputed aggregate matches freeze |
| Runtime paths | explicit M6 catalog, provenance, graph, sources, documents |
| Accidental M5 defaults | none |
| Runtime questions | 40 items with only `question_id` + `question` |
| `M6_BOM_DEPTH` | 10 |
| Neo4j target | `bolt://127.0.0.1:7688`, live 5533 nodes / 5957 rels, CSV label counts match |
| Credentials | test user `neo4j`; password from compose default unless `NEO4J_TEST_PASSWORD` is set |
| Read-only credentials | Community user is writable. Write probe was allowed and rolled back; 0 leftover probe nodes. Execution used driver `READ_ACCESS`, Cypher validation, and EXPLAIN read-only checks |
| Pricing | generation USD 0.75 / 4.50 per 1M in/out; embeddings USD 0.02 / 1M; model snapshot visible |
| Network | OpenAI reachable |
| Isolated ledgers | embed and primary started at USD 0.00; development ledger USD 0.059665 was **not** treated as credit |
| Default T2C live gate | `False` before and after the run |

The isolated test database was down at first probe. `sckg-neo4j-test` was started without recreating volumes. Dev Neo4j on 7687 was not used.

---

## 3. Retrieval artifacts

Built only from legitimate M6 runtime information. Frozen after index construction and before held-out execution.

| System | Units | Manifest |
|---|---:|---|
| A corpus | 2507 (2197 structured, 110 documents, 200 catalog) | `artifacts/m6_2_run/corpus_a/` |
| A index | 2507, exact cosine, `m6.2-rag-unit-text-v1` | `artifacts/m6_2_run/indexes/A/` |
| B corpus | 2680 (727 entity, 1607 fact, 146 assertion, 200 catalog) | `artifacts/m6_2_run/corpus_b/` |
| B index | 2680, exact cosine, `m6.2-rag-unit-text-v1` | `artifacts/m6_2_run/indexes/B/` |
| C3 index | 337 entities + 146 assertions = 483; representation `m5.3-embed-text-v1` | `artifacts/m6_2_run/indexes/C3/` |

C3 freeze identity is the M6 world hash, not the M5 default. Combined index manifest: `artifacts/m6_2_run/index_manifest.json`.

B corpus embedding reused 200 identical catalog texts already embedded for A under the same representation. C3 used a separate representation and did not share those vectors.

Corpus design was not changed after benchmark execution.

---

## 4. Primary execution

Runner: `scripts/run_m6_2_primary.py`  
Outcomes: `artifacts/m6_2_run/outcomes/{A,B,C1,C2,C3}/`  
Runtime questions: `artifacts/m6_2_run/runtime_questions.json`  
Progress: `artifacts/m6_2_run/execution_progress.json`

Exactly 40 frozen questions × 5 systems. No extra retries beyond the existing C2 single repair. No cross-strategy fallback. Reference answers were not loaded into runtime inputs.

Unsupported questions, abstentions, validation failures, generation failures, and empty results remain explicit outcomes.

### Per-system status counts

These are delivered-status counts, not correctness scores.

| System | n | Status counts |
|---|---:|---|
| A | 40 | answered 17; answered_with_qualifications 14; abstained_insufficient_context 9 |
| B | 40 | answered_with_qualifications 17; answered 13; abstained_insufficient_context 10 |
| C1 | 40 | abstained_unsupported 28; answered_with_qualifications 10; answered 2 |
| C2 | 40 | abstained_insufficient_context 21; answered_with_qualifications 18; empty_result 1 |
| C3 | 40 | answered_with_qualifications 33; empty_result 5; answered 1; generation_invalid 1 |

C1: 28 questions produced deterministic non-answers after selection failure; 12 proceeded to generation.  
C2 generation: query_generated 19; unsupported 10; ambiguous 7; unresolved_entity 4. Live execution: success 18; empty 1; not_executed 21.  
C3 `M6Q-E02`: generated answer failed validation (`answered_without_empty_or_qualification_on_empty_set`); delivered text is the deterministic fallback.

A/B `computed_results` remained empty. Context assembly did not mutate complete retrieval results on any C outcome. A/B context budget held with no recorded truncation. C truncation metadata is stored per outcome.

After the run, C outcomes were patched only to copy `rendered.text` into `final_answer_text` and to record `used_deterministic_fallback`. No regeneration occurred.

---

## 5. Spend, tokens, cache, latency

Hard limits: embeddings USD 1.00; primary execution USD 10.00; combined new spend USD 11.00.

| Ledger | Paid requests | Tokens in / out | Estimated USD | Uncertain events |
|---|---:|---|---:|---:|
| Corpus embeddings A+B+C3 | 6 | 513549 / 0 | **0.010271** | 0 |
| Primary execution | 413 | 906352 / 61488 | **0.954992** | 0 |
| Combined new spend | 419 | — | **0.965263** | 0 |

All paid primary requests recorded `success`. Development spend remains separate.

Primary paid mix: A query embeds 40; A/B RAG answers 80; C1 operation selection 40; answer generation 92 (C1 12 + C2 40 + C3 40); C2 Cypher generation 41 (40 + 1 repair); C3 interpret 40; C3 relevance 40; C3 query embeds 40.

B query embeddings were cache hits of the identical A question texts under the shared A/B representation. Those cache hits cost USD 0.00 and are distinguished in each B outcome.

End-to-end latency sums (ms): A 99996; B 79330; C1 76327; C2 131329; C3 190806. Wall-clock execution was about 580 seconds. Cached components are recorded on the outcome diagnostics; live paid calls are on the primary ledger.

---

## 6. Integrity and completeness

`artifacts/m6_2_run/integrity_report.json` — **ok**.

| Check | Result |
|---|---|
| One primary outcome per question-system pair | pass |
| 40 outcomes per system | pass |
| Total outcomes | 200 |
| Silently omitted failures | none; 0 interruption files |
| Artifact capture | required fields present after delivered-text patch |
| Frozen configuration hashes | unchanged |
| World and benchmark integrity | unchanged |
| M5 artifact mutation | none |
| Generated-query database writes | none observed; post-run graph still 5533 / 5957; 0 leftover probe nodes |
| Default T2C live gate restored | `False` (`artifacts/m6_2_run/config/t2c_live_gate_status.json`) |
| Spend within each limit | embeddings 0.010271 ≤ 1.00; execution 0.954992 ≤ 10.00 |

Unit tests: **430 passed**. Includes the new C2 generator-depth check (`tests/unit/text_to_cypher/test_m6_generator_depth.py`).

---

## 7. Closure

Primary M6.2 execution is complete and ready for owner review.

Stopped here. M6.3 remains responsible for formal correctness evaluation, manual rubric scoring, comparative interpretation, and the graph expansion experiment.
