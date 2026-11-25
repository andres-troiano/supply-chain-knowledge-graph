# M5.2 Closure Report — Controlled Text-to-Cypher

**Milestone status:** **CLOSED** (pending owner review)  
**Date:** 2026-11-25  
**Scope:** Offline foundation + authorized real-model development pilot.  
**Not:** Formal M6 evaluation, prompt tuning, or answer generation.

---

## 1. Security preflight (verified)

| Layer | Result |
|---|---|
| Neo4j version | Community **5.26.4** (`sckg-neo4j-test`) |
| Server setting | `server.databases.default_to_read_only=true` via temporary compose overlay `docker-compose.t2c-readonly.override.yml` |
| Materialization | Offline M5.0 materialize **before** enabling read-only (`CanonicalFact` = **1620**) |
| Read check | Facility/Item/CanonicalFact reads succeeded |
| Write check | `CREATE` rejected with `Neo.ClientError.General.WriteOnReadOnlyAccessDatabase` even under driver `WRITE_ACCESS` |
| Application layers | Restricted validator + EXPLAIN `query_type=='r'` + `execute_read` / `READ_ACCESS` remained active |
| Live gate | `allow_live_generated_execution` enabled **only** for the authorized pilot process; default remains `False` |
| Dev DB | Untouched (`7687`) |

After the pilot, neo4j-test was restored to writable (overlay removed) and rematerialized for regression tests.

Artifact: `retrieval_output/text_to_cypher/pilot_m5_2/security_preflight.json`

---

## 2. Pilot configuration (actual)

| Field | Value |
|---|---|
| Model | `gpt-5.4-mini-2026-03-17` (no substitution) |
| Prompt / schema | `t2c-schema-v1` / `m5.2-canonical-schema-1.0.0` |
| Configuration id | `T2C1:t2c-schema-v1:gpt-5.4-mini-2026-03-17` |
| Questions | 14 / 14 processed |
| Primary paid requests | **14** (P01–P14; P01 cache hit on the recorded run after its warm primary) |
| Repair paid requests | **4** (P02, P06, P08, P10) |
| Total ledger paid requests | **18** = 14 primary + 4 repair (≤ 16+8 ceiling) |
| Estimated spend | **USD 0.045319** (≤ USD 2.00) |
| Tokens | 39,391 input + 3,506 output |
| Cache / ledger | `retrieval_output/text_to_cypher/` |
| Runner | `scripts/m5_2_run_pilot.py --authorize-paid-pilot` |

---

## 3. Question-level outcomes

| Question ID | Mode | Expected behavior | Actual outcome | Semantic assessment | Evidence coverage | Main limitation |
|---|---|---|---|---|---|---|
| P01 | known | Q1 item set for GFAC-000101 | Executed | correct_result | not_established (no fact_ids in rows) | none |
| P02 | known | Distinct exposed counts depth 10 & 17 (=168) | Validation reject (UNION after repair) | incorrect_result | n/a | subset forbids UNION; param depth illegal in `*0..$n` |
| P03 | NL | 59 single-sourced items | Executed | correct_result | not_established | none |
| P04 | known | Direct USED_IN parents of GITM-0043 | Executed | correct_result | not_established | none |
| P05 | NL | Items at Umbra Hamilton Foundry | Executed | correct_result | not_established | none |
| P06 | NL | Facilities for Ember Malmo storm incident | Schema reject (EXISTS / unlabeled patterns) | incorrect_result | n/a | valid Cypher outside conservative subset |
| P07 | NL | Suppliers with known lead_time &lt; 15 | Executed (33) | correct_result | not_established | none |
| P08 | NL | Customers via Sweden facilities | Schema reject (bound var without re-label) | incorrect_result | n/a | validator false-reject of labeled-then-reused vars |
| P09 | NL | Facilities with components used by ≥2 parents | Executed 14 rows (expected 50) | partially_correct_result | not_established | extra `category='component'` filter |
| P10 | NL | Incidents with known alt producers | Schema reject (EXISTS subquery) | incorrect_result | n/a | EXISTS / unlabeled-pattern rejection |
| P11 | NL | Distinct produced item count = 130 | Executed | correct_result | not_established | aggregation without fact provenance |
| P12 | known | PRODUCES + fact_id for GFAC-000101 | Executed | correct_result | partial (prov full on facts) | none |
| P13 | NL | Ambiguous Manchester plant | unresolved_entity | correct_abstention | n/a | ambiguity preserved |
| P14 | NL | Capacity / delay prediction | unsupported | correct_abstention | n/a | correctly refused |

**Descriptive counts (n=14):**

| Outcome | Count | Denominator |
|---|---|---|
| Generation `query_generated` | 12 | 14 |
| Abstention unresolved_entity | 1 | 14 |
| Abstention unsupported | 1 | 14 |
| Validated accepted | 8 | 12 generated |
| Validation rejections | 4 | 12 generated |
| Successful executions | 8 | 14 |
| Not executed | 6 | 14 |
| Correct results | 7 | 14 |
| Partially correct | 1 | 14 |
| Incorrect results (incl. rejected) | 4 | 14 |
| Correct abstentions | 2 | 14 |
| Repair attempts (paid) | 4 | ≤8 |
| Evidence-enrichable with fact_ids | 1 (P12) | 14 |

This is a development sample, not a statistical accuracy benchmark.

---

## 4. Representative generated Cypher

**Success (P07, compositional):**
```cypher
MATCH (s:Supplier)-[:OPERATES]->(f:Facility)-[p:PRODUCES]->(i:Item)
WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < $max_lead_time_days
RETURN DISTINCT s.id AS supplier_id, s.name AS supplier_name
ORDER BY supplier_id
```
Result: 33 suppliers (matches independent expectation).

**Success with evidence (P12):**
```cypher
MATCH (f:Facility {id: $facility_id})-[p:PRODUCES]->(i:Item)
RETURN i.id AS item_id, i.name AS item_name, p.fact_id AS fact_id
ORDER BY item_id
```
Evidence enrichment recovered structured + documentary support (`supporting_fact_coverage=partial`).

**Semantic partial (P09):** model added `i:Item {category: 'component'}`, returning 14 rows vs 50 expected without that filter.

**Validation failure (P02):** first attempt used illegal `*0..$max_hops`; repair used `UNION ALL` (forbidden in subset).

**False-reject class (P08):** reused bound variable `(ordered)` without repeating `:Item` — valid Cypher, rejected by conservative unlabeled-node rule.

---

## 5. Failure taxonomy (pilot)

| Category | Examples |
|---|---|
| A. Entity identification | P13 correctly unresolved; P05 name→id succeeded |
| B. Query generation | P02 parameterized var-length; P09 over-constrained category; P02 UNION |
| C. Validation/execution | Correct rejects (UNION); over-strict rejects (bound vars, EXISTS) |
| D. Semantic | P09 partial; P02/P06/P08/P10 incorrect due to non-execution |
| E. Evidence | P11/P07 aggregations/lists without fact IDs → `not_established`; P12 partial |

---

## 6. Repair analysis

- **4** questions used one repair attempt (P02, P06, P08, P10).
- Repairs revalidated; none of these four became semantically correct after repair.
- P02: syntax/param issue → policy (UNION) — illustrates repair ≠ semantic fix.
- No repair of empty results or security violations.

---

## 7. Cost and latency diagnostics

| Metric | Value |
|---|---|
| Paid requests | 18 (14 primary + 4 repair) |
| Estimated USD | 0.045319 |
| Input / output tokens | 39,391 / 3,506 |
| Wall time (14 questions) | ~40.1 s total (~2.9 s mean) |
| Cache hits | 1 (P01 on full run after smoke) |

Local validation/EXPLAIN/execution were small relative to model latency on paid calls.

---

## 8. Offline replay

- Versioned snapshot (no cache/ledger secrets): [`artifacts/m5_2_pilot/`](../artifacts/m5_2_pilot/)
- Operational working copy: `retrieval_output/text_to_cypher/pilot_m5_2/`
- Replay script: `scripts/m5_2_replay_pilot.py` (no paid calls)
- Replay of 8 successfully executed queries: **rows_match_original = true** for all
- Rejected/abstained questions skipped or re-rejected identically
- Credentials not stored in artifacts; operational cache/ledger gitignored

---

## 9. Regression and integrity

- **450** unit+integration tests passed after restoring writable test DB + rematerialize
- M5.1 structured retrieval unchanged
- `allow_live_generated_execution` default remains `False`
- Frozen M5.0 archives / FREEZE untouched
- Development database not modified
- No Git commits by the agent

---

## 10. Closure criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Server-side read-only verified | **Met** |
| 2 | LLM pilot within limits | **Met** |
| 3 | Representative model queries execute | **Met** (8/14) |
| 4 | Compositional beyond Q1–Q7 demonstrated | **Met** (P07; P09 partial) |
| 5 | Generation/validation/execution/semantics distinguishable | **Met** |
| 6 | Abstention and repair exercised | **Met** |
| 7 | Provenance honesty | **Met** |
| 8 | Offline replay | **Met** |
| 9 | Regression tests pass | **Met** (450) |
| 10 | Frozen artifacts intact | **Met** |
| 11 | Limitations documented | **Met** |

Imperfect semantic performance accepted by design.

---

## 11. Remaining limitations

1. Conservative Cypher subset still rejects some valid patterns (`EXISTS` subqueries; `UNION`). Bound-variable reuse without re-label is fixed in subset **1.0.1** (see addendum).
2. Variable-length bounds cannot be parameters in Neo4j — model may still attempt `$depth`.
3. Lexical entity ID is not semantic (descriptive references deferred to M5.3).
4. Executable ≠ correct; no automatic semantic verifier.
5. Community Edition read-only is instance-wide (temporary overlay required).
6. Development pilot ≠ M6 benchmark.

---

## 12. Recommended M5.3 starting point

**Semantic retrieval + typed graph expansion** over the same M5.1 `RetrievalResult` contract:

- Embedding-based or hybrid entity/context retrieval for descriptive mentions
- Expand via typed relationships with M5.1 path/evidence helpers
- Keep Text-to-Cypher as a separate strategy (do not merge into tool-selection)
- Do not start with answer generation or automatic strategy routing

---

## 13. Guiding principle (pilot)

Genuine model and subset limitations were preserved. Success rate on 14 questions was **not** optimized. Text-to-Cypher is independently evaluable, controlled, and ready to sit beside structured retrieval and future semantic GraphRAG.

---

## 14. Closure housekeeping addendum (2026-11-25)

### P08 bound-variable false reject

**Defect:** Within the intended subset, rejecting `(ordered)` after
`(ordered:Item)` was a validator bug, not a deliberate security restriction.

**Fix:** `validate.py` subset **1.0.1** allows unlabeled node patterns only when
the variable was previously introduced with a label. First introductions without
labels, anonymous `()`, unknown labels, and `WITH` aliases remain rejected.
Focused unit + adversarial tests added; integration suite passed (15).

**Original pilot:** unchanged — P08 remains `rejected_schema` /
`incorrect_result` in `P08.json` / `pilot_results.json`.

**Post-correction replay (separate):** `artifacts/m5_2_pilot/p08_post_correction_replay.json`
— both saved attempts now validate (`query_type=r`), execute successfully
(**3** customers), and **do not** match the independent expected set (**39**).
Semantic incorrectness is now visible; original pilot counts were not recalculated.

### Paid-request reconciliation

| Bucket | Count |
|---|---|
| Primary generations in ledger | 14 |
| Repair generations in ledger | 4 |
| **Total paid** | **18** |

Earlier wording “13 primary” counted only new primaries in the resumed process
(excluding P01’s warm primary that produced the cache hit). Sanitized breakdown:
`artifacts/m5_2_pilot/usage_ledger_summary.json`.

### Versioned artifacts

Snapshot under [`artifacts/m5_2_pilot/`](../artifacts/m5_2_pilot/) (no credentials;
operational cache/ledger excluded via `.gitignore`).

### Live execution gate

- `ExecutionLimits.allow_live_generated_execution` default: **`False`** (verified).
- Authorized paths (`scripts/m5_2_run_pilot.py --authorize-paid-pilot`) still require
  server-side write rejection via `probe_server_readonly` before paid calls /
  live generated execution.
- Future live runs must re-establish disposable test DBMS read-only after
  materialization; do not weaken this requirement.
