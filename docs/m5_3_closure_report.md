# M5.3 Closure Report — Semantic GraphRAG (M5.3a + M5.3b)

**Date:** 2026-11-25  
**Status:** M5.3 **closed** for owner review (development pilot complete; not an M6 benchmark).  
**Graph:** Frozen non-oracle M5.0 on isolated neo4j-test (`:7688`) only.  
**Git:** No staging, commit, push, or branch operations performed.

---

## A. Pilot configuration and indexed inventory

| Field | Value |
|---|---|
| Embedding model | `text-embedding-3-small` (1536-d, float32) |
| Representation | `m5.3-embed-text-v1` (unchanged from M5.3a) |
| LLM | `gpt-5.4-mini-2026-03-17` (interpretation + relevance) |
| Index schema | `m5.3-index-1.0.0` |
| Freeze | `m5.0-world-1.0.0` / `aggregate_sha256=fbbdbf11…ecc5` |
| Entity units | **341** (Supplier 40 + Facility 62 + Item 200 + Incident 39) |
| Assertion units | **139** |
| **Total indexing units** | **480** |
| Corpus indexing | **1** paid batch (ceiling documented: ≤5 incl. retries; OpenAI ≤2048 inputs/request) |
| Corpus tokens / cost | 17 851 tokens / **USD 0.000357** |
| Pilot questions | **12** (`S01`–`S12`) |
| Total paid requests | **27** (1 corpus + 12 query embeds + 2 interpret + 12 relevance) |
| Total recorded spend | **USD 0.021454** (ceiling USD 2.00) |
| Versioned artifacts | `artifacts/m5_3_pilot/` |

Pricing verified before execution: embeddings USD 0.02 / 1M input tokens (`m5.3-pricing-text-embedding-3-small-v1`). No silent model substitution.

Operational paths: `retrieval_output/semantic/indexes/real_v1/`, `retrieval_output/semantic/pilot_m5_3/`, dedicated semantic ledger/cache (gitignored operational copies; sanitized snapshot in artifacts).

---

## B. Representative real retrieval results

| Case | Outcome |
|---|---|
| Paraphrased storm disruption (`S01`) | Recovered documentary storm/flood incidents; LLM selector narrowed vs similarity-only; multi-seed exposure → **46** distinct pending orders. |
| Labor walkout concept (`S02`) | Expected labor incidents recovered; **interpretation drifted** to `fact_evidence` (preserved error) → facility seeds from AFFECTS assertions. |
| Structured GINC labor (`S03`) | `GINC-013` / `GINC-019` recovered with documentary labor incidents. |
| Named multi-incident exposure (`S04`) | Exact expected pair `DOCINC-GDOC007-EV1` + `DOCINC-GDOC013-EV1`; union → **58** orders (known-seed diagnostic matched). |
| Catalog item alias (`S05`) | `GITM-0001` via semantic catalog text; lexical baseline missed the target in top-k. |
| Named facility (`S06`) | `GFAC-000201` + facility production → 3 items (lexical-friendly case also vector-recoverable). |
| Negative PRODUCES (`S07`) | `GDOC016:A1` retrieved and epistemically excluded from positive production expansion. |
| Rejected flood claim (`S08`) | `GDOC071:A1` retrieved then excluded; **no** positive expansion seeds. |
| Unresolved facility (`S09`) | Assertion excluded; item `entity_hit` under `claim_retrieval` retained by design. |
| Deep dependencies (`S10`) | Correct `GITM-0001` seed; **empty** dependents — graph has **no** `USED_IN` edges for that item (construction state, not retrieval miss). |
| Alternative sourcing (`S11`) | Expected Ember Malmo incident + extra Malmo-related incident; **9** distinct items. |
| Attribute conflict (`S12`) | `GDOC011:A1` retained as non-canonical claim evidence; no positive seed. |

---

## C. Question-level outcomes

| Question | Interpretation | Candidate retrieval | Selected seeds | Structural result | Assessment | Main limitation |
|---|---|---|---|---|---|---|
| S01 | Explicit → exposure / Incident | top-k 8+8; storm paraphrase hits | 3 incidents | 46 pending orders | seeds_fully_recovered | Selector necessary vs similarity over-select |
| S02 | **LLM** → `fact_evidence` / any | labor concept hits | 5 incidents + 4 facilities | fact_evidence payload | seeds_fully_recovered | Interpretation drift (preserved) |
| S03 | Explicit → entity discovery / Incident | GINC + DOCINC labor | 7 incidents | entity discovery | seeds_fully_recovered | Broad concept also pulls documentary incidents |
| S04 | Explicit → exposure / Incident | named facilities | 2 incidents | 58 pending orders | seeds_fully_recovered | Multi-seed union OK |
| S05 | Explicit → entity discovery / Item | catalog vectors | GITM-0001 | discovery | seeds_fully_recovered | Lexical baseline insufficient |
| S06 | Explicit → facility_production | named facility | GFAC-000201 | 3 items | seeds_fully_recovered | Lexical would also suffice |
| S07 | Explicit → claim_retrieval | negative PRODUCES | entity_hits only | claim + exclusion | correct_claim_or_exclusion | claim_retrieval surfaces entity mentions |
| S08 | Explicit → exposure | rejected AFFECTS | **none** | empty_seeds | correct_exclusion_no_positive_seed | — |
| S09 | Explicit → claim_retrieval | unresolved facility | Item entity_hit | claim + exclusion | not_fully_assessable | entity_hit under claim_retrieval |
| S10 | Explicit → transitive_dependencies | item | GITM-0001 | 0 dependents | seeds_fully_recovered | Empty BOM for seed item |
| S11 | Explicit → alternative_sources / Incident | storm + Malmo | 2 incidents | 9 items | seeds_fully_recovered | Extra FP seed amplifies answer set |
| S12 | Explicit → claim_retrieval | lead-time conflict | none | excluded claim | correct_conflict_claim_retained | — |

Where independently assessable expected units/seeds were established, recovery was recorded per question in `pilot_results.json` assessments (explicit denominators; no cross-type aggregate accuracy claimed).

---

## D. Lexical, vector, entity, assertion, and relevance-selection observations

**Lexical vs vector (same indexed text; S01/S03/S05/S06):** Overlap is partial. Example: `S05` lexical top-k missed `entity:Item:GITM-0001` while vector retrieved it. Storm paraphrase (`S01`) shares only ~half of entity top-k with lexical token overlap. Exact-name facility (`S06`) is recoverable either way; vector still adds related assertion hits.

**Entity vs assertion collections:** Accepted AFFECTS often appear in **both** collections and map to the same incident seed (e.g. `S01`, `S04`). Assertions uniquely surface polarity/disposition-bearing claims (`S07` negative PRODUCES, `S08` rejected, `S12` conflict). Entity-only hits under `claim_retrieval` do not create expansion eligibility from non-accepted claims.

**Similarity-only vs LLM relevance (same subquery/query vector/candidates):** On `S01`/`S04`/`S08`, similarity-only retained many more incident seeds; LLM selection removed irrelevant or weakly related candidates. On `S08`, similarity-only would have seeded positive exposure from unrelated flood incidents; LLM + epistemic path correctly yielded empty seeds after rejecting `GDOC071`. Selector errors remain possible (`S11` over-inclusion of related Malmo disruption).

**Known-seed diagnostic:** `S04` known seeds reproduce the same 58-order union; `S10` known seed also yields empty dependents — confirms structural emptiness independent of retrieval.

---

## E. Multi-seed graph expansion and downstream error propagation

Demonstrated on `S01` (3 seeds → 46 orders), `S04` (2 seeds → 58), `S11` (2 incident seeds → 9 items).

- Per-seed results computed independently; global answer is set-union of canonical identities (not summed counts).  
- `S04`: DOCINC-GDOC007 alone ≈49 orders; DOCINC-GDOC013 alone ≈26; union 58 with shared orders deduplicated.  
- False-positive extra seed (`S11` DOCINC-GDOC058) **amplifies** the alternative-source item set relative to the single expected incident.  
- False-negative seeds would **reduce** exposure coverage (not observed on `S04` expected pair).  
- Seed precision/recall do **not** equal expanded-answer precision/recall.  
- Coverage continues to mark `global_semantic_completeness=not_established` and `semantic_seed_recall=unknown`.  
- Changing explanatory-context limits does not change computed answers (inherited M5.1 contract; covered by integration regression).

---

## F. Epistemic filtering and scope preservation

| Scenario | Observed |
|---|---|
| Accepted AFFECTS | Positive incident seeds with matched fact IDs (`S01`/`S04`) |
| Negative PRODUCES (`GDOC016`) | Discoverable; excluded from positive production expansion (`S07`) |
| Denied/rejected incident (`GDOC071`) | Discoverable; no positive exposure seeds (`S08`) |
| Unresolved entity assertion (`GDOC003`) | Excluded claim retained (`S09`) |
| Conflicting attribute (`GDOC011`) | Claim-only; no canonical attribute seed (`S12`) |
| Facility-specific AFFECTS scope | Matched fact endpoints retained; no silent sibling broadening in mapping |

Relevance selection did not override construction dispositions. Non-accepted claims remain retrievable without becoming positive expansion seeds.

---

## G. Failure analysis (component classification)

| Failure / limitation | Category | Evidence |
|---|---|---|
| `S02` chose `fact_evidence` instead of exposure-oriented op | Incorrect semantic query interpretation | Paid interpret trace preserved |
| `S11` extra Malmo incident/facilities | Irrelevant semantic candidate + permissive relevance selection | Same candidate set; selector included related disruption |
| `S01` similarity-only over-select | Irrelevant semantic candidate (without LLM filter) | Comparison trace |
| `S07`/`S09` entity_hit seeds under claim_retrieval | Not epistemic failure — strategy design | Mapping notes `entity_hit_under_claim_retrieval` |
| `S10` empty dependents | Knowledge-construction / graph topology (no USED_IN) | Known-seed diagnostic identical |
| Documents without assertions / omitted extraction | Relevant unit absent from indexed collections | Index build limitations (unchanged) |

No prompt, threshold, representation, or top-k tuning was performed after observing these outcomes. Genuine model errors are preserved in artifacts.

---

## H. Cost and computational diagnostics

| Metric | Value |
|---|---:|
| Corpus-indexing requests | 1 |
| Corpus tokens | 17 851 |
| Corpus cost USD | 0.000357 |
| Corpus embed latency (batch) | ~1924 ms |
| Query-embedding requests | 12 |
| Interpretation requests | 2 (`S02` + one other LLM-mode question as configured) |
| Relevance-selection requests | 12 |
| Cache hits (relevance after first miss) | observed on replayed/cached paths in traces |
| Retries | 0 |
| Total paid requests | 27 |
| Total recorded cost USD | **0.021454** |
| Local vector-search latency | ~1–5 ms / question |
| Provider selection latency | ~1.2–2.2 s when paid miss |
| Structural expansion | included in total wall times (~0.4–4.5 s) |
| Serialized result sizes | ~51–175 KB / question (~1.0 MB sum) |
| Corpus index artifact size | **~6.1 MB** (`real_v1`) |
| Pilot run artifact size | **~4.2 MB** |

These are development diagnostics, not a formal performance benchmark. Provider latency is distinct from local cosine search.

---

## I. Artifact locations and offline replay verification

| Path | Contents |
|---|---|
| `artifacts/m5_3_pilot/real_v1_index/` | Frozen real embeddings + units + manifest |
| `artifacts/m5_3_pilot/pilot_run/` | Per-question traces, query vectors, LLM outputs, assessments |
| `artifacts/m5_3_pilot/pilot_run/offline_replay.json` | Replay equality report |
| `artifacts/m5_3_pilot/analysis.json` | Question table + comparisons |
| `artifacts/m5_3_pilot/usage_ledger_sanitized.json` | Cost metadata without secrets |
| `artifacts/m5_3_pilot/regression_results.json` | Unit/integration counts |
| `artifacts/m5_3_pilot/MANIFEST.json` | Inventory |

**Offline replay:** `scripts/m5_3_replay_pilot.py` reloads saved corpus vectors + saved query embeddings + saved relevance selections against the rematerialized frozen graph with **no paid calls**. Result: **12/12** full matches on selected units, canonical seeds, and aggregate structural signatures. Query vector source on replay: `saved_query_vector`.

**Explicit distinction:** Fixed-input retrieval is reproducible offline. Unseen natural-language questions still require a fresh query embedding (or controlled vectors). Fresh LLM generation is not claimed to be deterministic across time.

Credentials/secrets excluded from versioned artifacts.

---

## J. Complete test results and integrity checks

| Suite | Result |
|---|---|
| `tests/unit` | **382 passed**, 0 failed, 0 skipped |
| `tests/integration` | **96 passed**, 0 failed, 0 skipped |
| **Total** | **478 passed** |

**M5.3a verification gap clarified:** M5.3a reported **382 unit** + **8** `test_semantic_m53a` integration tests only. Historical M5.1 / M5.2 / provenance / ingestion integration suites were **omitted** in that pass. M5.2 closure previously reported **450** combined unit+integration before M5.3 tests existed. This closure re-ran the **complete** unit and integration suites.

Integrity:

- `FREEZE.json` aggregate SHA matches index manifest (`fbbdbf11…ecc5`).  
- Post-integration M1 fixture load was followed by **offline rematerialize** of M5.0; verified Supplier 40 / Facility 62 / Item 200 / Incident 39 / CanonicalFact 1620 / ProvAssertion 139.  
- Development DB (`:7687`) not used for destructive pilot work.  
- Answer/context independence covered by existing M5.1 integration tests (passed).

---

## K. Closure criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Real embeddings for intended corpus | **Met** (480 units) |
| 2 | Real-model pilot within authorized limits | **Met** (USD 0.021 ≪ 2.00; request ceilings held) |
| 3 | Representative real semantic retrieval cases | **Met** |
| 4 | Semantic retrieval + typed graph expansion | **Met** |
| 5 | Multi-seed results and deduplication | **Met** (`S01`/`S04`/`S11`) |
| 6 | Relevance selection ≠ epistemic acceptance | **Met** |
| 7 | Non-accepted claims cannot create invalid positive seeds | **Met** (`S07`/`S08`/`S12`) |
| 8 | Semantic/structural completeness limitations explicit | **Met** (coverage flags) |
| 9 | Representative failures preserved and analyzed | **Met** (`S02`/`S10`/`S11`, …) |
| 10 | Versioned artifacts support offline replay | **Met** (12/12) |
| 11 | Relevant regression tests pass | **Met** (478) |
| 12 | Frozen historical artifacts intact | **Met** |

Imperfect interpretation and relevance-selection performance is acceptable and documented. No criterion marked met without evidence.

### Remaining limitations

- Exact cosine ≠ exhaustive semantic discovery.  
- No document or CanonicalFact text collections.  
- 10 corpus documents without persisted assertions remain unindexed as assertions.  
- LLM interpretation/relevance are non-deterministic across fresh calls; offline replay uses saved outputs.  
- Development sample of 12 questions — **not** statistically generalizable.  
- M5.4 / M6 not started.

---

## L. Recommended M5.4 starting point

After owner review of this closure:

1. Treat M5.1 / M5.2 / M5.3 as **separate, frozen strategies** for comparative evaluation.  
2. Do **not** begin with prompt or embedding-model bake-offs; start from measured failure modes (`S02` interpretation drift; selector over-inclusion; lexical gaps on catalog paraphrases).  
3. Prefer evaluation design (held-out questions, explicit gold seeds where fair, answer-type-specific metrics) over retrieval tuning.  
4. Consider whether claim-retrieval entity_hit surfacing should remain discoverability-only in user-facing contracts.  
5. Defer document-collection indexing and grounded NL answer generation until M6 comparison needs them.

**Stop:** No M5.4 or M6 implementation initiated in this workstream.
