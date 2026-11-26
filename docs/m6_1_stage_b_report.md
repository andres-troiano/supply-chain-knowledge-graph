# M6.1 Stage B Report — Evaluation World Construction

**Status:** Stage B complete (constructed evaluation world). **M6.1 remains open** — draft questions are preselected only; question references are not finalized or frozen.  
**World:** `data/m6_world/` · version `m6.0-world-1.0.0`  
**Stage A freeze (preserved):** aggregate `82fa89f93bb2d5fffcf8c6b738e117be4078cf4b8d66a3d106e55966644d9d65` · `reports/stage_a_FREEZE.json`  
**Stage B freeze (authoritative):** aggregate `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2` · `FREEZE.json` (`stage=B_full`)  
**Authority:** [`docs/m6_experimental_design.md`](m6_experimental_design.md), [`docs/m6_0_execution_plan.md`](m6_0_execution_plan.md), [`docs/m6_1_stage_a_report.md`](m6_1_stage_a_report.md)

## Verdict

Stage B constructed the M6 evaluation world under the frozen extractor and construction stack without retuning. Paid spend was **USD 0.846762** (110/110 documents; authorized cap USD 5.00). Combined graph materialization targeted **test Neo4j only** (`bolt://127.0.0.1:7688`). Runtime/reference isolation holds. **`M6_BOM_DEPTH = 10` remains sufficient** on the constructed graph. Construction gaps vs intended documentary coverage are evaluation findings, not remediation triggers.

---

## 1. World preservation

| Constraint | Result |
|---|---|
| No world regeneration / seed change | Observed (`data/m6_world/` Stage A content retained) |
| Stage A freeze snapshot | Preserved at `reports/stage_a_FREEZE.json` + `reports/stage_a_integrity_manifest.json` |
| Runtime documents / observable sources / reference annotations | Unchanged as Stage A inputs |
| Frozen M5 artifacts | File-hash recompute vs `data/m5_world/integrity_manifest.json`: **0 mismatches / 777 files** |

During archive finalization, an early `ensure_archive_layout()` default briefly overwrote `data/m5_world/archives/l2_extraction/ARCHIVE_MANIFEST.json`. That file was restored from git; M5 file hashes again match the integrity manifest. Parameterized closure now calls `ensure_archive_layout(world_root)`, refuses to clobber populated archive manifests, and writes world-version-aware archive metadata.

---

## 2. Draft benchmark preselection (pre-extraction)

Artifact: `data/m6_world/reference/benchmark/draft_question_preselection.json`  
Status: `draft_preselection_pre_stage_b` · selected **before** Stage B outcomes · evaluation-only specs.

| Family | Count |
|---|---:|
| Lookup | 8 |
| Structural | 12 |
| Semantic | 8 |
| Evidence / epistemic | 6 |
| Narrative / unanswerable | 6 |
| **Total** | **40** |

Controlled graph-expansion candidates (**10**):  
`M6Q-M01`, `M6Q-M02`, `M6Q-M03`, `M6Q-M07`, `M6Q-S01`, `M6Q-S10`, `M6Q-S12`, `M6Q-E05`, `M6Q-L06`, `M6Q-M08`.

Selection used observable sources, independent annotations, coverage, and the runtime item catalog. Stage A reconstruction errors and Stage B construction outcomes were excluded from selection. Full reference freeze and owner review remain open; do not replace questions solely because knowledge construction failed.

---

## 3. Paid extraction authorization and execution

### Preflight

Recorded in `reports/stage_b_extraction_preflight.json`:

| Check | Value |
|---|---|
| Configuration | `X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17` |
| Model / pricing | `gpt-5.4-mini-2026-03-17` / `m3.2-pricing-gpt-5.4-mini-2026-03-17-v1` |
| Ledger | `extraction_output/m6_usage_ledger.json` |
| Budget | `max_cumulative_usd=5.0` (enforced) |
| Paths | world `data/m6_world`; out `extraction_output/m6_full`; archive `data/m6_world/archives/l2_extraction` |
| Runtime isolation | No gold / annotations under runtime inputs |
| Prompt / model / threshold retune | None |

### Execution note (sandbox then authorized retry)

First extract attempt under sandbox networking produced 110 connection failures (uncertain ledger ~USD 2.49). Artifacts relocated to `extraction_output/m6_full_sandbox_connection_failure` (+ ledger backup); unknown cache entries relocated; M6 ledger reset. Audit: `reports/stage_b_sandbox_failure_audit.json`. **Authorized full-network extract then ran once** — no additional experimental calls.

### Actual spend

| Metric | Value |
|---|---:|
| Paid requests | 110 |
| Estimated spend | **USD 0.846762** |
| Uncertain spend events (final ledger) | 0 |
| Availability | available 87 · partial 23 · failure 0 |

Ledger: `extraction_output/m6_usage_ledger.json`.

---

## 4. Archive, construct, materialize

| Step | Result |
|---|---|
| Finalize L2 archive | 110 documents · 110 cache entries · `archives/l2_extraction/` · `world_version=m6.0-world-1.0.0` |
| Offline archive replay | **ok** · 110/110 · paid_requests 0 · isolated cache · no live ledger (`reports/offline_archive_replay_verification.json`) |
| Construct combined graph | Frozen M33_E3 + M4.1 + M2 E3 · `development/combined_graph/` |
| Provenance | Merged documentary provenance · `reports/combined_provenance_summary.json` |
| Materialize | **`bolt://127.0.0.1:7688`** (test) · ok · live counts: 5533 nodes · 5957 rels · PRODUCES 222 · AFFECTS 47 |
| Dev Neo4j `7687` | Not used for M6 materialization · no `EITM*` items present |

Construction configs: `reports/construction_config_defaults.json` / `reports/full_construction_report.json`.

---

## 5. Construction integrity

### Entity / relationship counts

| Graph | Suppliers | Facilities | Items | Incidents | PRODUCES | USED_IN | AFFECTS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Reference | 40 | 60 | 200 | 40 | 230 | 192 | 50 |
| Base (structured recon) | 40 | 60 | 200 | 22 | 208 | 192 | 29 |
| Combined | 40 | 60 | 200 | 37 | 222 | 192 | 47 |

### Extraction → construction disposition

| Metric | Count |
|---|---:|
| Candidates | 146 |
| Accepted novel facts (construction report) | 32 |
| Accepted by predicate | PRODUCES 14 · AFFECTS 18 |
| Corroborations | 66 |
| Withheld | 45 |
| Gold eligible novel assertions (generator) | 39 |

Disposition counts (actual): eligible_novel_fact 35 · attribute corroboration 35 · relationship corroboration 31 · planned/conditional 14 · ambiguous_entity 8 · negative 6 · unresolved_entity 5 · attribute_conflict 5 · rejected/unendorsed 4 · possible_only 2 · historical_not_current 1.

Materialized novel documentary facts: **+14 PRODUCES**, **+15 documentary incidents** (combined incidents 37 = 22 structured + 15 novel).

### Provenance / referential integrity

| Check | Result |
|---|---|
| Combined validation errors | 0 |
| Missing provenance bindings | 0 |
| Endpoint / fact-id disagreements | 0 |
| Provenance-only anchors | 25 |
| Expected relationship bindings | 1582 |
| Runtime has gold | false |

### PRODUCES reconciliation (Stage A counts)

| Quantity | Count | Notes |
|---|---:|---|
| Reference PRODUCES | **230** | Full R-world |
| Documentary-only PRODUCES | **20** | Withheld from structured sources by design |
| Observable procurement sourcing rows | **210** | = 230 − 20; Stage A report text that said “208 sourcing rows” conflated reconstruction output with source rows |
| Base reconstructed PRODUCES | **208** | 210 sourcing − **2 ER quarantine** records |
| Doc-only in combined | **14** | 6 of 20 documentary-only pairs not promoted (evaluation finding) |
| Combined PRODUCES | **222** | 208 base + 14 novel |

Gaps between intended documentary coverage and accepted/materialized facts (39 gold novel vs 32 accepted; 20 doc-only PRODUCES vs 14 in combined; partial extractions; withheld/conflict/ambiguous dispositions) are **preserved as-is** for benchmark use. No pipeline retuning.

Authoritative machine summary: `reports/stage_b_integrity_summary.json`.

---

## 6. Runtime traversal policy (post-construction)

Recomputed on the **combined** graph (`stage_b_integrity_summary.json` → `depth`):

| Metric | Value |
|---|---:|
| Max BOM depth | **10** |
| Max exposure depth needed | **7** (worst `EINC-017`, 121 orders) |
| Proposed `M6_BOM_DEPTH` | **10** |
| Sufficient for BOM / exposure | **yes / yes** |
| Text-to-Cypher ceiling | 17 |

No validator relaxation; historical M5 defaults unchanged. Independent oracle remains responsible for complete reachability (≥ 10).

---

## 7. Regression and isolation

| Suite | Result |
|---|---|
| `tests/unit/m6` + `tests/unit/m5` | **20 passed** (`reports/stage_b_unit_tests.log`) |
| M5 integrity file hashes vs manifest | **0 mismatches** |
| Parameterized path defaults | Historical M5 roots remain default when `--world-root` omitted |
| Integration tests (`tests/integration/*`) | **Not re-run against M5/dev Neo4j** — would risk or depend on non-M6 DB state; M6 materialization verified directly on 7688 |

---

## 8. Deliverables checklist

| Deliverable | Location |
|---|---|
| Draft question preselection | `data/m6_world/reference/benchmark/draft_question_preselection.json` |
| Frozen M6 L2 archive | `data/m6_world/archives/l2_extraction/` |
| Combined graph + provenance | `data/m6_world/development/combined_graph/` · provenance reports under `reports/` |
| Final freeze | `data/m6_world/FREEZE.json` · `integrity_manifest.json` |
| Integrity / replay | `reports/stage_b_integrity_summary.json` · `reports/offline_archive_replay_verification.json` |
| Regression log | `reports/stage_b_unit_tests.log` |
| Usage ledger | `extraction_output/m6_usage_ledger.json` |
| This report | `docs/m6_1_stage_b_report.md` |

---

## 9. Explicit non-claims / remaining M6.1 work

- Constructed evaluation world ≠ completed benchmark.
- Question **references not frozen**; draft preselection requires review/correction documentation for ambiguity or feasibility.
- No conventional RAG baseline, held-out QA execution, or automated LLM judge.
- No extraction/construction retuning; no new KR capabilities; no M5 development DB mutation; no frozen-M5 modification.

**Stop.** Stage B is ready for owner review. M6.1 stays open until benchmark question references are finalized and frozen.
