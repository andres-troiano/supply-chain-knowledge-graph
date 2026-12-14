# M5.0 Closure Report

**Milestone status:** **CLOSED**  
**Date:** 2026-11-25  
**Objective achieved:** Stable, reproducible, sufficiently rich development graph for GraphRAG — **not** GraphRAG itself.

Distinguish throughout: historical experimental results · intended reference knowledge · **actual non-oracle constructed knowledge** · functional verification · future M5 work.

---

## 1. Executive summary

M5.0 unified structured (M2) and documentary (M3-style) knowledge into one `G*` development world, extracted all 110 documents with the frozen L2 configuration, constructed a non-oracle combined Dataset under M4.1 controls, materialized it with combined provenance on isolated test Neo4j, and verified offline archive replay.

**Primary graph can be reconstructed from versioned artifacts without paid API calls.**

No blockers for GraphRAG *development* readiness. GraphRAG retrieval/generation remain deferred.

---

## 2. Full extraction execution

| Metric | Value |
|---|---|
| Configuration | `X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17` |
| Model availability | Confirmed; no substitution |
| Documents processed | **110 / 110** |
| Pilot cache hits | **14** (not re-paid) |
| New paid primary requests | **96** |
| Available | 92 |
| Partial | **18** (preserved) |
| Operational failures | 0 |
| Parse failures | 0 |
| Retries charged | 0 (all ledger statuses `success`) |
| Stop reason | none |

Partial document IDs: GDOC006, 010, 025, 026, 030, 034, 040, 043, 045, 048, 070, 073, 084, 088, 094, 101, 102, 106.

Artifacts: `extraction_output/m5_full/` (gitignored working copy) + versioned `data/m5_world/archives/l2_extraction/`.

---

## 3. Token usage and cost

| | Incremental (96) | Cumulative (110) |
|---|---|---|
| Paid requests | 96 | 110 |
| Estimated USD | 0.761 | **0.870** |
| Input tokens (all entries) | — | 735,018 |
| Output tokens | — | 70,803 |
| Cached input tokens (reported) | — | 530,176 |

Ceilings: USD 5 · 250 requests · 4096 output tokens. Well under budget.

---

## 4. Construction results

Non-oracle: M2 reconstructed base + runtime catalogs + `M33_E3_CONFIGURATION` + `M4_1_PROMOTION_CONTROLS`. No gold/oracle inputs.

| Metric | Count |
|---|---|
| Documents | 110 |
| Candidates | 139 |
| Accepted novel facts | **42** (AFFECTS 23, PRODUCES 19) |
| Relationship/attribute corroborations | 57 combined dispositions |
| Withheld / non-accepted decisions | 94 (Neo4j) |
| Validation errors | 0 |

Disposition mix includes novel facts, corroboration, negative, conditional, rejected stance, attribute conflict, ambiguous/unresolved — preserved, not tuned away.

---

## 5. Final graph inventory

| Component | Reference | Structured reconstructed | Final combined |
|---|---:|---:|---:|
| Suppliers | 40 | 40 | 40 |
| Facilities | 62 | 62 | 62 |
| Items | 200 | 200 | 200 |
| Orders | 350 | 350 | 350 |
| Customers | 40 | 40 | 40 |
| Incidents | 40 | 22 | **39** |
| OPERATES | 62 | 62 | 62 |
| PRODUCES | 235 | 215 | **234** |
| USED_IN | 207 | 207 | 207 |
| REQUIRED_BY | 696 | 696 | 696 |
| PLACES | 350 | 350 | 350 |
| AFFECTS | 50 | 26 | **49** |

`DOCINC-*` incidents are distinct from `GINC-*`. Aggregate count match ≠ semantic correctness.

---

## 6. Provenance inventory (test Neo4j)

| Node / rel | Count |
|---|---:|
| ProvDocument | 100 |
| ProvAssertion / ProvDecision | 139 / 139 |
| CanonicalFact | 1620 |
| AttributeFact | 1243 |
| ProvSourceRecord | 1578 |
| PROV_SUPPORTS_FACT | 1647 |
| Facts with **both** structured + documentary support | **46** |
| Structured-only facts | 1510 |
| Documentary-only facts | 42 |
| Facts without support links | 22 |
| Non-accepted decisions persisted | 94 |

Overlapping categories: “both” ⊆ facts that also have structured and documentary supports counted separately above.

---

## 7. Cross-source dependency paths (actual)

≥8 documentary incident→order exposure paths found. Examples:

- Shallow: `DOCINC-GDOC037-EV1 → GFAC-003201 → GITM-0108 → GORD-0056` (0 BOM hops; Q4 depth 11 → 90 orders)
- Mid: `DOCINC-GDOC050-EV1 → … → 3 BOM hops → GORD-0018`
- Deep: `DOCINC-GDOC037-EV2 → … → 8 BOM hops` (Q4 → 137 orders)

Converging: same produced item exposes **11 distinct** pending orders (no double-count of order IDs).

Structural exposure ≠ proven operational disruption.

---

## 8. Documentary contribution vs structured-only

| | Structured | Combined | Delta |
|---|---:|---:|---:|
| PRODUCES | 215 | 234 | +19 novel |
| Incidents | 22 | 39 | +17 DOCINC |
| AFFECTS | 26 | 49 | +23 |

Examples: documentary-only AFFECTS `FACT-DOCINC-GDOC007-EV1-GFAC-003701`; documentary-only PRODUCES `GFAC-001202→GITM-0099`; corroborated PRODUCES e.g. `GFAC-003901→GITM-0068`.

---

## 9. Partial knowledge / epistemic behavior

Verified: accepted unknown lead times (9), partial incident attrs (19), negatives/conditionals/rejected stance/conflicts withheld, ambiguous/unresolved not forced. Missing values not defaulted to false certainty; conflicts not used as support for a different canonical attribute value.

---

## 10. Q1–Q7 smoke

Representative Q1 facility production, Q3 transitive deps (depth 10/11), Q4 order exposure for `DOCINC-*` and `GINC-*` succeeded on the combined graph. Historical defaults preserved; callers may pass `max_depth=11` for complete shortest exposure in this world.

BOM **12 vs 17**: pre- vs post-topology-extension max USED_IN chain length.

---

## 11. Suitability assessment

**Suitable for M5 GraphRAG development.** Compatibility, scale, depth, branching/convergence, exposure diversity, provenance, and partial-knowledge scenarios are present in the *actual* non-oracle graph. Not all Stage A intended scenarios survived; failures remain visible. No material blocker; no remediation/tuning cycle initiated.

---

## 12. Frozen archive and offline replay

`data/m5_world/archives/l2_extraction/`: 110 document outcomes + 110 cache entries.  
**Isolated temp-cache replay:** 110/110 OK, **0** paid requests, no live ledger/cache dependency.

---

## 13. Reproducible materialization

Documented in [`docs/m5_0_offline_materialization.md`](m5_0_offline_materialization.md).  
Commands: archive replay → construct → provenance → materialize on `7688` only. Idempotent re-ingest verified.

**Confirmed:** primary graph reconstructible from versioned artifacts without OpenAI API key / paid calls.

---

## 14. Tests

| Suite | Result |
|---|---|
| Unit (`tests/unit`) | **321 passed** |
| Integration (`tests/integration`, Neo4j test `:7688`) | **64 passed** |
| Failures | 0 (with default env: dev `.env` on 7687, fixtures on 7688) |
| Skipped | 0 in these runs |

---

## 15. Integrity

| Check | Result |
|---|---|
| Historical M3 corpus file-hash verification | OK |
| Historical paths git status (`data/documents`, configs, benchmarks) | Clean |
| M5 world integrity / FREEZE | Finalized at closure (`M5.0_closed`) |

Ledgers/live caches remain outside versioned artifacts (`extraction_output/` gitignored).

---

## 16. Files created / modified (high level)

- `src/supply_chain_kg/evaluation/m5_world/{closure,verify_closure,preflight,stage_b}.py` (+ planner/docs fixes)
- `data/m5_world/**` (corrected docs, archive, combined graph, provenance, reports, FREEZE)
- `docs/m5_0_{dataset,closure_report,offline_materialization}.md`
- `README.md` roadmap status
- Working (gitignored): `extraction_output/m5_full/`, ledger, live cache

No Git commit by agent.

---

## 17. Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Full corpus via selected L2 | **Met** |
| 2 | Partial outcomes preserved | **Met** |
| 3 | Archive offline replay independent of live API/cache | **Met** |
| 4 | Non-oracle construction on M2 base | **Met** |
| 5 | Combined graph + provenance materialized | **Met** |
| 6 | Actual cross-source paths demonstrated | **Met** |
| 7 | ≥1 relationship with both supports | **Met** (46 facts) |
| 8 | Partial / non-accepted preserved | **Met** |
| 9 | Q1–Q7 smoke on combined graph | **Met** |
| 10 | Sufficiently rich for M5 | **Met** |
| 11 | Offline materialization documented + verified | **Met** |
| 12 | Relevant tests pass | **Met** |
| 13 | Historical artifacts intact | **Met** |
| 14 | Limitations documented | **Met** |

**Incomplete / blockers:** none for M5.0 closure.

---

## 18. Limitations and M5.1 start

- No event resolution; extraction imperfections remain
- Default traversal depth vs 11-hop exposure coverage
- GraphRAG not implemented

**Current-status note.** GraphRAG was implemented in later retrieval work. This closure report remains the record of the development-dataset milestone.

**M5.1:** Design retrieval/context packing over this frozen combined graph + provenance; do not expand the dataset or reopen M1–M4.
