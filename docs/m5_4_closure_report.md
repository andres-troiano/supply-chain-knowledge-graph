# M5.4 Closure Report — Real Question-Answering Pilot & M5 Functional Closure

**Date:** 2026-11-25  
**Status:** M5.4 **closed** for owner review; functional **M5 architecture closed**.  
**Pilot type:** Development (not formal M6).  
**Git:** No staging, commit, push, or branch operations.

---

## A. Security preflight and pilot configuration

| Field | Value |
|---|---|
| Model | `gpt-5.4-mini-2026-03-17` (no substitution) |
| Embeddings | Frozen `text-embedding-3-small` corpus (`artifacts/m5_3_pilot/real_v1_index/`); **0** corpus re-embeds |
| Query embeddings | Reused saved M5.3 vectors for M1/M2/M3 |
| Answer / op-select prompts | `m5.4-answer-gen-v1` / `m5.4-op-select-v1` |
| Context policy | `m5.4-context-assemble-v1` (`chars_div_4` estimator) |
| USD spend | **0.088672** (ceiling 2.00) |
| Paid requests | **20** (answer_gen 14, op_select 3, t2c 3; relevance **cache hits** from M5.3) |

**Text-to-Cypher security**

1. Materialized frozen M5.0 on neo4j-test while writable.  
2. Enabled `docker-compose.t2c-readonly.override.yml` (`server.databases.default_to_read_only=true`).  
3. `probe_server_readonly` → **write_rejected=true**.  
4. Live `allow_live_generated_execution=True` **only** for authorized T1–T3.  
5. Overlay removed afterward; probe showed writable restored.  
6. Default live-execution gate remains **False**.

Artifact: `artifacts/m5_4_pilot/pilot_run/security_preflight.json`.

---

## B. Generation-only results

| Case | Source | Outcome |
|---|---|---|
| G01 | Live capture GINC-013 exposure (**168** orders) | Count preserved (`168`); truncation metadata echoed |
| G02 | Fact evidence canonical **23** vs alternate **9** | Raw gen distinguished values; cited `N1` → **deterministic fallback** (validation caught non-accepted as answer support) |
| G03 | Incident DOCINC-GDOC007-EV1 unknowns | Generated with qualifications; unknowns not zeroed |
| G04 | Frozen M5.2 P04 | Computed rows communicated without fabricated facts |
| G05 | Frozen M5.3 S01 multi-seed | Completeness limitations mentioned; mandatory quals appended in render |
| G06 | Frozen M5.3 S08 rejected claim | Non-accepted framing preserved |
| G07 | Frozen M5.2 P13 unresolved | **No** answer-gen call; deterministic abstention |
| G08 | Same 168-order capture as list question | Partial ID list + explicit truncation disclosure in render |

---

## C. End-to-end results (all three strategies)

| Case | Strategy | Retrieval | Answer |
|---|---|---|---|
| ST1 | structured | Paid op-select → `exposed_pending_orders` / GINC-013 | 168 orders |
| ST2 | structured | Paid op-select → `facility_production` / GFAC-000201 | 3 items |
| ST3 | structured | Paid op-select → `unsupported_composition` | Deterministic abstention; **no** strategy fallback |
| T1 | text_to_cypher | Live Cypher accepted+executed (RO DB) | 3 items |
| T2 | text_to_cypher | Live aggregation → **168** | Count answered; fact coverage not established |
| T3 | text_to_cypher | `unsupported` (capacity) | Deterministic non-exec presentation |
| M1 | semantic | Saved S01 vector + relevance **cache hit** + expansion | Multi-seed exposure (46 orders) |
| M2 | semantic | Saved S06 vector + similarity-only | Facility production answered |
| M3 | semantic | Saved S08 vector + relevance cache hit | Rejected flood claim framed as non-accepted |

---

## D. Context assembly observations

Representative G01-class exposure:

- Authoritative count **168** retained independently of context ID bounds.  
- Context included bounded ID subsets (e.g. 15–25) with `result_ids_truncated` and omitted counts.  
- Budget trimming may drop optional evidence while **mandatory qualifications** remain.  
- `chars_div_4` is approximate; provider input tokens for answer generation were often higher (system + schema + registry).

---

## E. Retrieval correctness vs generation faithfulness

These remain distinct:

- **ST1/ST2/T1/T2:** retrieval matched intended operations/results; generation communicated them (faithful to assembled context).  
- **G02:** retrieval correct; raw generation largely faithful on 23 vs 9 but **invalid citation role** → fallback.  
- **G08:** retrieval complete (168); raw prose listed a partial ID set that could read as complete before renderer truncation notes — faithfulness to truncation metadata was partial in raw text, improved in final render.  
- **M1:** semantic retrieval reused prior seeds; generation faithful to selected storm facilities while global semantic completeness remains unknown.

---

## F. Citation validity and evidence-support limits

- Valid reference IDs ≠ semantic entailment (`semantic_entailment=not_assessed`).  
- **G02** demonstrated role checking: `N1` (non-accepted) rejected as answer support despite correct 23/9 prose.  
- Aggregate counts cited via **R1** (computational trace), not as documentary quotes.  
- T2 aggregations retain unavailable fact-level provenance limitations.

---

## G. Raw generation vs deterministic rendering

| Behavior | Observed |
|---|---|
| Insert authoritative counts | Yes (echo + render injection) |
| Append missing mandatory quals | Yes (esp. semantic cases) |
| Reject invalid refs / roles | **G02** → deterministic fallback |
| Non-answerable without LLM | **G07**, **ST3** |
| Conceal raw failures | **No** — G02 fallback explicitly reports issues |

---

## H. Representative failures / attribution

| Case | Attribution |
|---|---|
| G02 | Generation citation-role error (not retrieval) |
| G08 | Possible raw over-complete list framing (mitigated in render) |
| T3 | Unsupported capacity (correct abstention; presentation path deterministic) |
| M2 | Semantic seed breadth can inflate identity lists vs strict facility-only expectation (retrieval-side scope; preserved) |

No prompt/threshold tuning was performed.

---

## I. Cost and latency

| Metric | Value |
|---|---:|
| Paid requests | 20 |
| Answer-generation | 14 |
| Op-select | 3 |
| T2C generation | 3 |
| T2C repair | 0 |
| Semantic interpret (paid) | 0 (explicit) |
| Semantic relevance | cache hits (0 new paid) |
| Query embeds | 0 (saved vectors) |
| Corpus re-embed | 0 |
| Input / output tokens (ledger) | 92 957 / 4 212 |
| Total USD | **0.088672** |

Per-case wall times typically ~1–5 s dominated by provider latency; local assembly/validation ≪ 50 ms.

---

## J. Artifacts and offline replay

`artifacts/m5_4_pilot/`:

- `pilot_run/` — per-case traces, captures, security preflight, summary  
- `usage_ledger_sanitized.json`  
- `analysis.json` — question-level table  
- `offline_replay.json`  
- `MANIFEST.json`

Replay: saved RetrievalResults + saved generation raw outputs revalidated without paid calls.  
**14/14** generation cases replayed; **11/14** exact validation-issue matches on the *original* packaging-time full-pipeline reassembly path.

### Corrected explanation of the 11/14 mismatch (integrity remediation)

The original packaging-time offline replay reassembled context from saved `retrieval_result` payloads. Context assembly (`qa/assemble.py` `_computed_projection`) used a **shallow** `dict(...)` copy and then bounded nested `aggregated_answer.*_ids` lists **in place**, mutating the live `RetrievalResult`. Semantic cases that assembled under an ID budget therefore **saved already-truncated** retrieval payloads into the historical pilot artifacts.

| Case | Historical retrieval payload | Original validation | Packaging-time reassembly effect |
|---|---|---|---|
| **G05** | `distinct_order_ids` truncated 46→40 (`*_total=46`) | MQ soft-issues only; **no** fallback | Reassembly totals 40/0 → `computed_field_mismatch` vs echoed 46/6 → **fallback** |
| **M1** | truncated 46→25 | MQ soft-issues only; **no** fallback | same class → **fallback** |
| **M2** | truncated 31→25 | MQ soft-issues only; **no** fallback | same class → **fallback** |

Reference-validity still matched. The earlier note that mismatches were “mandatory-qualification soft diffs” was **incorrect**.

**Preserved historical artifacts** (including truncated retrieval payloads for G05/M1/M2 and the original `offline_replay.json` 11/14 summary) are **not** rewritten. Corrected-pipeline regression and dual-mode replay live under remediation docs/tests (`docs/m5_integrity_remediation_closure.md`, `qa/replay.py` modes `historical` vs `full_pipeline`). Fresh LLM generation is **not** claimed deterministic.

---

## K. Regression and integrity

| Suite | Result |
|---|---|
| Unit | **393** passed |
| Integration | **104** passed |
| **Total** | **497** passed (matches M5.4a baseline) |

- FREEZE aggregate `fbbdbf11…ecc5` unchanged.  
- M5.2 / M5.3 historical pilot artifacts untouched.  
- neo4j-test rematerialized to M5.0 after suite (40/62/200/39; facts 1620; assertions 139).  
- Default T2C live gate remains disabled.

---

## L. Closure criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Actual model structured op-select | **Met** (ST1–ST3) |
| 2 | All three strategies via common QA | **Met** |
| 3 | Generation-only independent of retrieval | **Met** (G01–G08) |
| 4 | Real answer generation on retrieved contexts | **Met** |
| 5 | Authoritative computed results independent of prose | **Met** |
| 6 | Essential qualifications in final rendering | **Met** |
| 7 | Reference validity / provenance limits explicit | **Met** |
| 8 | Non-accepted/alternative ≠ canonical support | **Met** (G02/G06/M3) |
| 9 | Retrieval vs generation errors independently observable | **Met** |
| 10 | Invalid gen / non-answerable bounded behavior | **Met** |
| 11 | Versioned offline replay | **Met** |
| 12 | Regression tests pass | **Met** (497) |
| 13 | Historical artifacts intact | **Met** |
| 14 | Costs within limits | **Met** |
| 15 | Remaining limitations documented | **Met** |

### Remaining limitations

- Exact cosine / selected seeds ≠ exhaustive semantic discovery.  
- `chars_div_4` ≠ provider tokenizer.  
- Validation does not prove NL entailment.  
- Development sample — not a strategy bake-off.  
- Document RAG / CanonicalFact text collections not implemented.  
- No automatic strategy routing (by design).

---

## M. Final M5 architecture status & M6 starting point

### Functional M5 (closed)

| Layer | Capability |
|---|---|
| M5.0 | Frozen unified GraphRAG world |
| M5.1 | Deterministic structured retrieval (Q1–Q7 + entity/evidence) |
| M5.2 | Controlled Text-to-Cypher + safety gates |
| M5.3 | Semantic GraphRAG (entity+assertion index, epistemic seeds, expansion) |
| M5.4 | Explicit-strategy QA: NL op-select, context assembly, grounded generation, validation |

Common interface: `supply_chain_kg.qa.answer_question` with strategies `structured` | `text_to_cypher` | `semantic_graphrag`.

### Recommended M6 starting point

1. Freeze M5.1–M5.4 as independently evaluable strategies.  
2. Design held-out questions with answer-type-specific metrics (do not pool incompatible types).  
3. Separate scoring of retrieval correctness, generation faithfulness, citation validity, and final correctness.  
4. Add baselines only as needed (e.g. lexical / document RAG) without rewriting M5.  
5. Do **not** begin with prompt optimization or embedding bake-offs.

**Stop:** No M6 implementation, M7, or formal benchmark design started in this workstream.
