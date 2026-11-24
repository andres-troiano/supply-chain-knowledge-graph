# M3.5a — Independent Technical and Experimental Audit Report

**Verdict: PASS WITH DOCUMENTED LIMITATIONS**

**Audited commit:** `4d7d5a3054c534fbab687ff2b6c10883547d1441` (`main`, feat: held-out evaluation under frozen protocol)  
**Working tree at audit start:** clean (no staged/unstaged tracked changes). Audit outputs written only under `m3_5a_audit/`.  
**Auditor role:** independent KE / ML evaluation / software audit. No production code, annotations, frozen configs, or historical artifacts were modified. No paid API calls. No Neo4j mutations.

---

## 1. Executive summary

Independently recomputed headline M3.4 held-out metrics from archived extractions and reconstructed graphs match the published claims for novel facts, extraction F1 tables, Q4–Q7, ablations V0–V5, domain counterfactuals D0–D3, X4’s three recovered facts, error-propagation grouped interventions, API ledger totals, corpus integrity, and frozen protocol/config hashes.

No confirmed evaluation leakage into ordinary extraction/construction paths was found in inspected code. Historical absence of leakage cannot be proven from artifacts alone.

Remaining issues include annotation/policy dual-reference debts, the `product_code`/`item_code` linker gap (correctly measured by X2), protocol freeze completeness gaps (construction sha / X4 alignment / CLI auth), B0/X1 F1 reporting asymmetry, incomplete human semantic review, and no live Neo4j re-run in this environment (parity artifacts inspected).

---

## 2. Integrity and reproducibility

| Check | Expected | Observed | Result |
|---|---|---|---|
| Corpus version | `m3.1-corpus-1.1.0` | FREEZE + recomputed | Pass |
| Integrity aggregate | `889e6832eca01516058bc3c916f757e7516f211f7068c9de361cd5e4bff407e0` | Recomputed via `build_integrity_manifest`; `verify_integrity_manifest` → `[]` | Pass |
| Protocol SHA-256 | `a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d` | File hash + artifact copy + auth pointer | Pass |
| Extraction config SHA | `83f7a6a9e7b806f273cb26b9bdd82810011771602e787bb9b221f1b886887314` | Matches protocol | Pass |
| Construction 1.1.0 | alias ≡ `m3.3_frozen_construction_config_1.1.0.json` | Identical SHA | Pass |
| Phase B authorization | Separate file; protocol flags remain false | `heldout_execution_authorized=true` only in auth file; protocol still `frozen_phase_a` / flags false | Pass |
| Artifact inventory | Graphs B0/X0–X4/Ref A, metrics, ablations, domain, downstream, parity, L2 held-out run | All required paths present | Pass |

**Chronology (artifact timestamps):** development offline summary `2026-11-24T20:05:21Z`; held-out run metadata / Phase B `2026-11-24T20:21:18Z`; Phase B auth `2026-11-24T20:12:00Z`. Consistent with freeze-then-authorize-then-held-out.

**Frozen settings actually used (held-out L2):** model `gpt-5.4-mini-2026-03-17`, prompt `L2-few-shot-v1`, construction E3 `min_score=0.7` / `min_margin=0.08`, endorsed-only, mandatory incident status + PRODUCES lead time.

**Protocol coverage gaps (freeze completeness):**
- `budget.retry_allowance=2`, but held-out extraction used `--max-retries 1` (documented in prose only).
- Extraction config is sha256-pinned in the protocol; **construction config path is existence-checked only** (no construction sha256 pin in protocol JSON).
- X4 protocol rationale cites “frozen mention alignment” but does **not** name the code’s relaxed-first then strict-overlay policy (`x4_linking.py`).

Evidence: `m3_5a_audit/evidence/00_integrity_inventory.json`, `10_leakage_integrity.json`.

---

## 3. Corpus and annotation audit

### 3.1 Counts

| Partition | Documents | Gold assertions (protocol) | Novel AFFECTS / PRODUCES (protocol) | Recomputed Ref A novel |
|---|---:|---:|---:|---:|
| fixture | 18 | 28 | 4 / 1 | 5 total |
| development | 36 | 44 | 10 / 8 | 18 (10+8) |
| heldout_test | 72 | 90 | 21 / 16 | 37 (21+16) |

Document/annotation ID sets match; no cross-partition document or incident ID overlap.

### 3.2 Known discrepancies

| ID | Classification | Evidence | Impact |
|---|---|---|---|
| **M3DDOC019** | Annotation ↔ policy dual-reference | A2 PRODUCES: `source_stance=reported` + `eligible_novel_fact`; expected-final keeps novel edge; endorsed-only X0 withholds → Ref A\B. A1 LT gold=10 vs base/final=12 labeled `eligible_attribute_corroboration` | Development A/B divergence; LT mis-taxonomy |
| **M3TDOC022 / M3TDOC048** | Same pattern (held-out) | Reported + `eligible_novel_fact` → only-in-A PRODUCES `(M3TFAC-0031,M3TITM-001)` and `(M3TFAC-0011,M3TITM-021)`; also scenario-tagged `S14_corroborated_production` despite novel-only disposition | Exactly V2’s +2; X0 FN=2 |
| **FXDOC03 A1** | Annotation defect (false corroboration) | `eligible_corroboration` / planned `DOCINC-FXDOC03-EV1` for FAC-003; base `INC-002` affects FAC-005, not FAC-003; DOCINC absent from expected_final | Fixture X0 FP risk vs Ref A |
| **FXDOC03 A2 / FXDOC14** | Eval-only scope exclusion (policy) | Runtime signals look promotable; `outside_materialization_scope` keeps them out of final | Diagnostic; not a runtime bug |
| **LT “corroboration” conflicts** | Annotation taxonomy defect | `attribute_conflict` unused (0); yet M3DDOC019 A1, M3DDOC023 A2, M3TDOC038 A2 label LT mismatches as `eligible_attribute_corroboration` while expected-final keeps base LT | Mislabelled authority conflicts |
| **Cross-partition lexical leakage** | Residual synthetic risk | No ID/hash/verbatim skeleton overlap; thematic near-dupes remain (paraphrase ≤~0.70) | Informational–Medium overfitting risk |

### 3.3 Runtime vs evaluation-only fields

Annotation bundles expose `extraction` (mentions/events/assertions) separately from `identities`, `event_identities`, `eligibility`, `canonical_facts`. Ordinary extractors consume `Document` text only. L2 demos load gold **fixture** annotations only (`FXDOC01/04/09/11/12/18`) — not held-out.

Evidence: `m3_5a_audit/evidence/05_corpus_discrepancies.json`, `11_corpus_annotation_deep_dive.json`.

---

## 4. Extraction metrics (independent recompute)

Recomputed from `extraction_output/runs/l2_*` grounded JSONL + frozen annotations via `evaluate_document_extraction` / `aggregate_metrics`.

### 4.1 Grounded aggregates (exact match to archived CSV)

| Metric | Development | Held-out | Denominator notes |
|---|---:|---:|---|
| Relaxed mention F1 | **0.926** (TP63 FP9 FN1) | **0.942** (TP129 FP16 FN0) | Pred/gold mention counts |
| Event F1 | **0.780** (16/7/2) | **0.868** (33/10/0) | |
| Relation F1 | **0.844** (38/8/6) | **0.892** (83/13/7) | |
| Qualified assertion F1 | **0.733** (33/13/11) | **0.527** (49/47/41) | Same relation alignment; stricter qualifier equality |
| Normalized event-type acc | **0.750** (aligned 16) | **0.333** (aligned 33) | On event-aligned pairs |
| Quote validity | 1.0 | 1.0 | Exact occurrence only; not entailment |
| Doc availability / failures | 36/36; 0 | 72/72; 0 | |

All grounded count/F1 fields matched archived `extraction_metrics.csv` exactly (`all_grounded_match: true`).

### 4.2 Qualified F1 reduction drivers

On held-out, relation-aligned but not qualified pairs are dominated by:

- `temporal_scope` mismatches: **17**
- `source_stance` mismatches: **14**
- `modality` mismatches: **3**

Many documents show relation F1 ≫ qualified F1 (e.g. M3TDOC002/005/007/009/… with relation≈1.0 and qualified=0), confirming qualifier/attribute disagreement—not mention miss—as the primary held-out qualified drop.

**Raw layer caveat:** archived `grounded_extractions.jsonl` omits `rejected` lists; raw FP inflation was approximated. Archived raw CSV remains the authoritative raw record; grounded recomputation is fully independent.

Evidence: `m3_5a_audit/evidence/02_extraction_metrics.json`.

---

## 5. Entity linking and X4

### 5.1 X4 design (code inspection)

`src/supply_chain_kg/evaluation/e2e/x4_linking.py`: assigns oracle identities only for predicted mentions aligned to gold under frozen mention alignment; unmatched predictions keep E3; does not restore missing mentions/relations, rewrite incident IDs, or read eligibility labels.

### 5.2 Three additional held-out facts (X4 − X2) ∩ Ref A

| Fact | Supporting doc/assertion | X2 blocker | X4 effect |
|---|---|---|---|
| PRODUCES (M3TFAC-0011, M3TITM-003) | M3TDOC010 / A1 | `unresolved_object` | Item identity resolved → promoted |
| PRODUCES (M3TFAC-0011, M3TITM-005) | M3TDOC036 / A1 | `unresolved_object` | same |
| PRODUCES (M3TFAC-0011, M3TITM-006) | M3TDOC062 / A1 | `unresolved_object` | same |

Extraction content fields (predicate, qualifiers, attributes, evidence) unchanged on these candidates (`content_changes_on_targets=0`). Lineage still cites L2 configuration. Intended identity intervention confirmed.

**Linker root cause (system defect, correctly measured by X2):** L2 emits `extracted_attributes.product_code=M3TITM-00x`, while `item_linking.resolve_item` only reads `item_code`/`code`. Parenthetical surfaces then fail unique name match → `unknown_item`. X4 oracle identity masks this gap; it does not repair extraction.

Evidence: `m3_5a_audit/evidence/09_x4_recovery.json`, `06_x4_domain_semantic.json`, `01_construction_facts.json`.

---

## 6. Construction / novel-fact metrics

Independent set comparison of accepted edges vs Ref A (`expected_final − base`) and Ref B (X0 accepted). Accepted edges ≡ reconstructed novel edges for all methods.

### 6.1 Held-out Reference A (matches published TP/FP/FN)

| Method | TP | FP | FN | F1 (audit) | Notes |
|---|---:|---:|---:|---:|---|
| B0 | 0 | 0 | 37 | **null** (precision undefined) | Published reports F1 **0.000** via special-case `b0_novel_metrics` |
| X0 | 35 | 0 | 2 | 0.972 | |
| X1 | 0 | 0 | 37 | **null** | Published correctly marks undefined; zero promotions |
| X2 | 16 | 0 | 21 | 0.604 | AFFECTS 6/0/15; PRODUCES 10/0/6 |
| X3 | 32 | 0 | 5 | 0.928 | |
| X4 | 19 | 0 | 18 | 0.679 | |

False promotion fraction = 0 for all methods with predictions.

### 6.2 Reference B / AΔB

- Ref A: 37; Ref B: 35; intersection 35.
- Only-in-A: the two reported-stance PRODUCES listed above.
- Ref B is policy-conditioned (X0), not independent GT — confirmed by code + dual-reference notes.
- X2 vs Ref B: TP16 FP0 FN19 F1 0.627 — matches published.

### 6.3 Base preservation

No unexpected base deletions / ownership / lead-time overwrites detected in audited held-out reconstructed datasets (`base_preservation` checks).

Evidence: `m3_5a_audit/evidence/01_construction_facts.json`.

---

## 7. Downstream Q4–Q7

Independent micro-aggregation over the fixed Ref A incident universe (n=24) using `pending_order_exposure` / `customer_exposure` / `alternative_sources` / `single_source_items`.

### 7.1 Held-out Reference A (matches published)

| Method | Q4 F1 | Q5 cust F1 | Q6 F1 | Q7 F1 | Availability |
|---|---:|---:|---:|---:|---:|
| B0 | 0.245 | 0.250 | 0.113 | 0.545 | 0.125 (3/24) |
| X0 | 0.974 | 1.000 | 0.902 | 1.000 | 1.000 |
| X1 | 0.245 | 0.250 | 0.113 | 0.545 | 0.125 |
| X2 | **0.523** (104/0/190) | **0.500** (28/0/56) | **0.433** (37/0/97) | **0.750** (3/2/0) | **0.375** (9/24; empty 2; nonempty 7) |
| X3 | 0.974 | 1.000 | 0.798 | 0.857 | 1.000 |
| X4 | 0.523 | 0.500 | 0.519 | 1.000 | 0.375 |

### 7.2 B0→X2 answer-set differences (actual sets, not merely net TP)

| Query | Gained correct | Lost correct | New incorrect |
|---|---:|---:|---:|
| Q4 | 63 (=104−41) | 0 | **0** |
| Q5 customers | 16 (=28−12) | 0 | **0** |
| Q5 evidence | 91 (=132−41) | 0 | **0** |
| Q6 | 29 (=37−8) | 0 | **0** |
| Q7 FP | — | — | FP 5→2 (improved) |

Claim that X2 introduces no new incorrect Q4/Q5/Q6 answers: **confirmed**.

Evidence: `m3_5a_audit/evidence/03_downstream.json`.

---

## 8. Error attribution

| Claim | Verified |
|---|---|
| 21 missing facts; 0 false promotions | Yes; 21 unique edges |
| Grouped missed AFFECTS: Q4 0.523→0.952, +163 TP | Yes (0.5226→0.9519, ΔTP 163) |
| Grouped missed PRODUCES: Q4 ΔF1 +0.057 | Yes (+0.0571, ΔTP 16) |
| M3TDOC021 (EV2) +23 Q4 TP | Yes |
| No double-counting of duplicate supporting assertions at fact-edge level | Unique missing edges = 21 |
| Non-additivity warning | Present in artifact; F1 deltas must not be summed. (TP deltas of individual AFFECTS happened to sum to grouped TP here.) |
| Oracle attributes supplied on interventions | Yes — structural sensitivity ≠ recoverability from document evidence alone |

Evidence: `m3_5a_audit/evidence/07_error_attribution.json`.

---

## 9. Validation ablations V0–V5

Each variant flips **only** its intended control flag vs V0.

| Variant | Δ facts vs V0 | Added edges | vs Ref A | Notes |
|---|---:|---|---|---|
| V1 modality | 0 | — | — | Concurrent blockers remain |
| **V2 stance** | **+2** | exactly the two only-in-A PRODUCES | both TP vs A; not in B | Confirmed correspondence |
| V3 temporal | 0 | — | — | |
| V4 identity abstention | 0 | — | — | |
| **V5 polarity** | **+2** | AFFECTS on M3TFAC-0091 / M3TFAC-0071 | **both FP vs A** | Intentionally invalid positive projection of negatives; `analytical_mode` / `materialization_blocked` markers present |

Ordinary DB materialization of analytical ablations is blocked by validation markers in artifacts; no evidence they were ingested into development Neo4j (dev fingerprint unchanged).

Evidence: `m3_5a_audit/evidence/04_ablations_domain_x4_ledger.json`.

---

## 10. Domain counterfactuals D0–D3

| Variant | Additional AFFECTS | Additional PRODUCES | F1 vs A (audit) | Matches published |
|---|---:|---:|---:|---|
| D0 | 0 | 0 | 0.604 | Yes (= frozen policy / X2) |
| D1 | 4 | 0 | 0.702 | Yes — all 4 ∈ Ref A; X2 blocked by `missing_incident_status` |
| D2 | 0 | 2 | 0.582 | Yes — both **FP vs A**; source-supported sourcing alerts without lead time (M3TDOC014→M3TFAC-0091, M3TDOC040→M3TFAC-0071) |
| D3 | 4 | 2 | 0.678 | Yes — union of D1+D2 |

**Variant oracles:** B_D0=35, **B_D1=35** (recovered; absent from summary narrative but present in artifact), B_D2=38, B_D3=38.

D2/D3 PRODUCES illustrate: source-supported structural relation ≠ Ref A membership ≠ verified-complete attributes. M1 schema can represent PRODUCES without requiring lead time; frozen M3.3 policy chooses to require it.

Evidence: domain block in `04_ablations_domain_x4_ledger.json`.

---

## 11. Semantic review sample

- Seed **3401**; **14** claims; strata 6 / 4 / 4 as protocolled.
- `human_validation_completed: false`.
- Primary owner-reviewable export (full text, propositions, identities, attributes, spans; AI-assisted labels only):  
  - `m3_5a_audit/review/heldout_semantic_review.json`  
  - `m3_5a_audit/review/heldout_semantic_review.md`  
- Compact companion pack also present: `heldout_semantic_review_pack.{json,md}`.  
- AI-assisted labels are explicitly marked **not** human validation; no human-validated precision claimed.

### 11.1 Status null/null (related diagnostic)

Corrected incident-status metrics (`cfc8362`) treat gold=null with normalized=null as a correct absent match. Archived development diagnostics: **4/16 = 0.25** including absent. Unit expectation for the focused case (4/5) reproduces. **Low nuance:** `gold_distribution.None=4` can exceed aligned `null_gold_count=2`; corrected accuracy correctly uses aligned pairs only (F11).

---

## 12. API ledger and operational safety

| Claim | Audit |
|---|---|
| 72 held-out requests / 72 success | 72 L2 held-out ledger entries; status success; 72 unique docs |
| 0 operational failures / 0 retries | Run metadata + error_analysis operational_failures empty; retries_used 0 |
| Held-out spend USD 0.566619 | Sum of entry estimates **0.566619**; token recompute **0.566617**; before/after ledger delta **0.566615** (≤$0.000004 rounding) |
| Cumulative 147 / USD 1.046222 | Ledger totals match |
| Estimated ≠ provider billing | Pricing module documents local assumptions |
| Neo4j parity B0, X0–X4, Ref A, X2 idempotent | Artifact reports all `ok=true` on `bolt://127.0.0.1:7688` |
| Dev fingerprint preserved | `f78bd402eacc84c966bfcde0283c28eabf58bb6bab03dc619b1bf02d8a48386b` before=after |

**Live Neo4j re-check in this audit:** not re-executed (integration tests errored without test DB). Historical parity JSON inspected; development graph was not mutated by this audit.

One early uncertain ledger event exists (FXDOC09 schema error during M3.2 smoke) and is counted in `uncertain_spend_events`; not part of held-out L2.

---

## 13. Regression testing

| Command | Result |
|---|---|
| `uv run --locked pytest tests/unit -q` | **248 passed** in 0.81s; exit 0 |
| `uv run --locked pytest tests/unit tests/integration -q` | **249 passed, 47 errors** (Neo4j unavailable / safety refusal in this environment) |
| Collect-only at HEAD | 296 tests |

### 13.1 Phase A 249 vs Phase B 248

**Root cause:** between `6584bf7` (Phase A harness) and `4d7d5a3` (Phase B), `tests/unit/m3/e2e/test_experimental_integrity_m34.py` merged:

- removed: `test_heldout_refused_before_authorization`, `test_paid_refused_by_default`
- added: `test_heldout_and_paid_gates_use_separate_authorization`

Net **−1** unit test → 249→248. Not a silent deletion of coverage; gates still tested under separate authorization.

Evidence: `m3_5a_audit/evidence/08_test_count_discrepancy.json`, `pytest_unit_all.txt`.

---

## 14. Evaluation leakage assessment

**Inspected ordinary paths:** LLM/rules extractors operate on `Document`; construction runtime linking uses E3 catalogs; gold/eligibility enter only oracle / X4 eval / demo (fixture) / metric code.

**Confirmed absence in inspected paths:** held-out identities/eligibility/expected edges do not feed ordinary X2 extraction or E3 linking. Cache keys omit partition but corpus IDs/texts/hashes are disjoint → no supported cross-partition cache collision. Artifact chronology supports development selection and protocol freeze before held-out cache/runs.

**Process gaps (not content leakage):** extraction/construction CLIs gate held-out on `--allow-heldout-eval` only (not the Phase B authorization file); e2e runner double-gates correctly. Construction sha256 not pinned in protocol (F8).

**Cannot establish historically:** that no engineer inspected held-out documents during M3.2/M3.3 development (FREEZE notes this is procedural isolation).

X0/X3/X4 are explicitly evaluation-only identity interventions and are labeled as such in the protocol.

Parallel deep-dives: [Audit corpus annotations](213232c3-d375-4870-94ed-18fbf7388683), [Audit eval leakage paths](58200a92-a14d-4f9f-9d82-5e13d575acba), [Trace X4 and D-facts](22e75c04-44ff-4b70-9f9f-0eede02a8352).

---

## 15. Findings register

### F1 — B0 vs X1 empty-prediction F1 asymmetry
1. **Severity:** Medium  
2. **Component:** `fact_metrics.b0_novel_metrics` vs `novel_fact_metrics`  
3. **Source:** `src/supply_chain_kg/evaluation/e2e/fact_metrics.py`  
4. **Evidence:** identical TP=0,FP=0,FN=37 → B0 F1 forced to 0.0; X1 F1 null  
5. **Expected:** consistent empty-denominator policy  
6. **Observed:** special-case B0  
7. **Impact:** reporting only; counts correct  
8. **Historical results affected?** Headline tables remain interpretable if read with notes  
9. **Correction:** unify empty-prediction F1 policy in code + docs  
10. **Owner policy decision?** Yes (choose 0 vs undefined)

### F2 — Protocol retry_allowance vs held-out max-retries=1
1. **Severity:** Medium  
2. **Component:** frozen protocol vs runtime held-out extraction  
3. **Source:** `configs/m3.4_evaluation_protocol.json`; `docs/m3_end_to_end_evaluation.md`  
4. **Evidence:** protocol says 2; run used 1; 0 retries consumed anyway  
5. **Expected:** frozen protocol captures material settings  
6. **Observed:** operational override documented in prose only  
7. **Impact:** none on obtained metrics (no retries needed)  
8. **Historical?** No metric change  
9. **Correction:** record effective retry limit in authorization or protocol appendix  
10. **Owner decision?** Yes

### F3 — Dual-reference / annotation diagnostic debts (M3DDOC019, FXDOC03/14, held-out A\B)
1. **Severity:** Medium (known; not new experimental invalidity)  
2. **Component:** corpus expected-final vs promotion eligibility  
3. **Source:** annotations + `construction_output/annotation_issues.json`  
4. **Evidence:** §3.2  
5. **Expected:** eligibility and expected-final consistent, or discrepancies explicitly dual-referenced  
6. **Observed:** documented A/B and fixture diagnostics  
7. **Impact:** X0 FN=2 on held-out; fixture X0 FPs possible  
8. **Historical?** Already reflected in published A/B  
9. **Correction:** optional annotation cleanup in a future corpus version — not required to validate M3.4 measurement  
10. **Owner decision?** Yes

### F4 — Ledger sub-cent rounding
1. **Severity:** Low  
2. **Component:** usage ledger aggregation  
3. **Evidence:** 0.566619 vs 0.566617 vs delta 0.566615  
4–7. Cosmetic estimated-cost drift  
8. Negligible  
9. Use quantized sum consistently  
10. No

### F5 — Human semantic validation incomplete
1. **Severity:** Medium (limitation, expected)  
2. **Component:** semantic review  
3. **Evidence:** sample flags `human_validation_completed=false`  
4–7. No human-validated precision may be claimed  
8. Does not invalidate automatic metrics  
9. Owner completes review using `m3_5a_audit/review/`  
10. Yes (process)

### F6 — Live Neo4j integration not re-run in this audit
1. **Severity:** Informational / Low  
2. **Component:** verification  
3. **Evidence:** 47 integration errors without test DB; parity JSON present and consistent  
4–7. Historical parity accepted as artifact evidence; not freshly reproduced here  
8. N/A  
9. Optional owner re-run against isolated 7688  
10. No

### F7 — Item linker ignores `product_code` attribute key
1. **Severity:** High (system correctness / recoverability; does **not** invalidate measured X2 metrics)  
2. **Component:** `knowledge_construction/item_linking.py` vs L2 attribute emission  
3. **Source:** item linker reads `item_code`/`code` only; held-out grounded mentions use `product_code`  
4. **Evidence:** M3TDOC010/036/062 mentions carry `product_code=M3TITM-003/005/006` yet X2 objects unresolved; X4 recovers via oracle identity  
5. **Expected:** extracted product identifiers usable by item resolution, or extraction normalized to linker keys  
6. **Observed:** systematic key mismatch → abstention  
7. **Impact:** at least the three X4-recovered PRODUCES; possibly additional unresolved items  
8. **Historical results affected?** X2/X4 measurements remain valid descriptions of the frozen system; absolute deployable recall is limited by this defect  
9. **Correction:** accept `product_code` as alias of `item_code` (and/or normalize in grounding) under a new construction config version — **not** by silently mutating frozen 1.1.0 mid-audit  
10. **Owner policy decision?** Yes (config versioning / alias policy)

### F8 — Protocol does not pin construction config sha256; X4 alignment tier underspecified
1. **Severity:** Medium  
2. **Component:** `configs/m3.4_evaluation_protocol.json` / `evaluation/e2e/protocol.py`  
3. **Source:** extraction sha verified; construction path existence-only; X4 uses relaxed-then-strict  
4. **Evidence:** [Audit eval leakage paths](58200a92-a14d-4f9f-9d82-5e13d575acba); alias equality verified independently in this audit  
5. **Expected:** all material frozen inputs hash-pinned; X4 alignment policy explicit  
6. **Observed:** construction hash absent from protocol; relaxed-first not named  
7. **Impact:** reproducibility reliance on path + file immutability; no detected config drift in this tree  
8. **Historical?** No metric change if files unchanged (they match)  
9. **Correction:** add construction sha256 + X4 alignment note in a protocol erratum / next protocol version  
10. **Owner decision?** Yes

### F9 — CLI held-out gates omit Phase B authorization file
1. **Severity:** Medium (process)  
2. **Component:** extraction/construction benchmark CLIs  
3. **Source:** `--allow-heldout-eval` only; e2e runner requires Phase B file  
4. **Evidence:** leakage audit §7  
5. **Expected:** consistent authorization for any held-out paid/eval entrypoint  
6. **Observed:** CLI can bypass Phase B file if flag passed  
7. **Impact:** none on recorded Phase B run (e2e path used); residual misuse risk  
8. **Historical?** N/A for published metrics  
9. **Correction:** require Phase B auth file in extract/construct held-out gates  
10. **Owner decision?** Yes

### F10 — Lead-time mismatches labeled attribute corroboration; `attribute_conflict` unused
1. **Severity:** Medium (annotation)  
2. **Component:** gold eligibility taxonomy  
3. **Source:** M3DDOC019 A1, M3DDOC023 A2, M3TDOC038 A2  
4. **Evidence:** [Audit corpus annotations](213232c3-d375-4870-94ed-18fbf7388683); expected-final keeps base LT  
5. **Expected:** conflicting LT → `attribute_conflict` (or equivalent)  
6. **Observed:** labeled corroboration; conflict enum count = 0 corpus-wide  
7. **Impact:** taxonomy noise; final-graph authority policy still applied  
8. **Historical?** Does not change published Ref A edge sets  
9. **Correction:** future annotation version retag  
10. **Owner decision?** Yes (corpus version)

### F11 — Status `gold_distribution.None` vs aligned null-gold count
1. **Severity:** Low  
2. **Component:** status diagnostics reporting  
3. **Source:** construction/status metrics aggregates  
4. **Evidence:** [Trace X4 and D-facts](22e75c04-44ff-4b70-9f9f-0eede02a8352) — `gold_distribution.None=4` vs aligned `null_gold_count=2`; corrected accuracy uses aligned pairs (archive 4/16)  
5. **Expected:** distribution counts either restricted to aligned events or clearly labeled as all-gold  
6. **Observed:** headline null count can exceed aligned null-gold denominator  
7. **Impact:** cosmetic/diagnostic only; corrected accuracy path is correct  
8. **Historical?** No change to published novel-fact or Q4–Q7 headlines  
9. **Correction:** label distribution scope in diagnostics output  
10. **Owner decision?** No

### Informational — verified successes
- Corpus/protocol/config hashes; extraction/construction/downstream recomputes; V2↔A\B correspondence; V5 negative projections; D0–D3 fact traces (D1 ∈ Ref A; D2 source-supported ∉ Ref A); X4 identity-only recovery; Q4–Q7 no new incorrect answers; API 72/72; unit tests 248; status null/null treated as correct in `status_metrics.py` (post-cfc8362).

---

## 16. Independently recalculated tables vs published

**Differences from published headlines:** none material for TP/FP/FN or primary F1 values.  
**Only reporting nuance:** B0 F1 shown as 0.000 in docs vs null under generic `_prf` (F1).

Missing experimental outputs: none of the required M3.4 artifact classes. Ablation/domain lack per-variant `accepted_facts.jsonl` files but embed `predicted_edges` in summaries (sufficient for audit).

---

## 17. Recommended minimal correction scope

1. Document or unify B0/X1 empty-prediction F1 semantics.  
2. Record effective held-out `max_retries=1`; pin construction config sha256; name X4 relaxed-first alignment (F2/F8).  
3. Align extract/construct CLI held-out gates with Phase B auth file (F9).  
4. Complete owner semantic review (no system change).  
5. Plan a **new** construction-config version accepting `product_code`↔`item_code` (F7) — do not mutate frozen 1.1.0 in place.  
6. Optionally defer annotation dual-reference / LT taxonomy cleanup to a new corpus version (F3/F10).  

**Do not** retune thresholds/prompts, regenerate held-out extractions, or alter frozen configs for these items.

---

## 18. Evidence inventory for M3.5b

| Theme | Pointer |
|---|---|
| Mandatory incident status cost | D1 +4 AFFECTS; first-blocker counts |
| Mandatory PRODUCES lead time | D2 +2 incomplete PRODUCES (FP vs A) |
| Endorsed-only stance | V2 +2 = A\B; X0 FN |
| Flat taxonomy / type abstention | event-type normalized acc 0.333 held-out |
| Dual-reference A/B | 37 vs 35; diagnostic B |
| Linking bottleneck | X4 recovers 3 PRODUCES via identity only; `product_code`≠`item_code` (F7) |
| Qualifier extraction gap | temporal_scope + source_stance dominate qualified drop |
| Analytical ablation safety | V5 markers; materialization blocked |
| Synthetic corpus limits | FXDOC diagnostics; stretched type labels ANN-M33-003 |

---

## 19. Verdict

### PASS WITH DOCUMENTED LIMITATIONS

Reported M3 experimental results are **correctly measured, reproducible from archived artifacts, experimentally coherent under the frozen protocol, free of confirmed evaluation leakage in inspected ordinary paths, consistent with implemented semantic policies, and supported by source/evaluation artifacts**, with safety controls and isolated Neo4j parity artifacts intact.

Limitations above do **not** compromise experimental validity of the negative and mixed performance results.
