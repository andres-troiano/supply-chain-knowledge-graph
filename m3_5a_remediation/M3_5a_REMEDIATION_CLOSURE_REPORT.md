# M3.5a Remediation Closure Report

**Verdict context:** Owner accepted independent audit **PASS WITH DOCUMENTED LIMITATIONS**.  
**Primary evaluation unchanged:** original M3.4 held-out results under `m3_benchmark_output/`.  
**This round:** bounded defect remediation + documentation only. **Not** M3.5b / M4.  
**Audited commit (erratum):** `4d7d5a3054c534fbab687ff2b6c10883547d1441`  
**No git commit/push performed in this remediation.**

---

## 1. Finding-by-finding remediation status

| ID | Status | Notes |
|----|--------|-------|
| **F7** | **Remediated (post-hoc)** | Item alias `product_code` in linking `m3.3-item-link-1.1.0`; construction config **1.2.0**. Config **1.1.0** behavior preserved via versioned linker (default `1.0.0`). |
| **F1** | **Remediated (reporting)** | Count-based F1 unified; B0 and empty X1 both F1=0 when FN>0. Historical metric JSON **not** overwritten. |
| **F2 / F8** | **Documented (erratum)** | Frozen protocol hash unchanged. Retrospective settings in `configs/m3.4_protocol_erratum_1.0.0.json`. Future protocols enforce construction sha when present. |
| **F9** | **Remediated** | Central `assert_heldout_access` used by extract / construct / e2e offline entry points. |
| **F11** | **Documented** | Status metric `denominator_labels` clarify all-gold vs aligned vs aligned-null. Accuracy values unchanged. |
| **F3** | **Deferred** | Annotation/policy discrepancies — documented limitation. |
| **F4** | **Deferred** | Negligible ledger rounding. |
| **F5** | **Deferred** | Human validation — owner. |
| **F10** | **Deferred** | Lead-time conflict annotation taxonomy. |

---

## 2. F7 replay results (post-hoc diagnostics)

**Label:** `posthoc_defect_remediation_diagnostic` — **not** a new independent held-out evaluation.  
**Outputs:** `m3_5a_remediation/f7_replay_construction_1.2.0/`  
**Config:** `configs/m3.3_frozen_construction_config_1.2.0.json`  
**SHA-256:** `1f29434494701c8abb52d5a5bb08fc23efbbff2c0f61810d2acfda29ab3c9c04`

### Held-out Item linking

| | TP | FP | FN | P | R | F1 | Coverage |
|--|----|----|----|---|---|----|----------|
| Original (1.1.0 / link 1.0.0) | 22 | 5 | 9 | 0.815 | 0.710 | 0.759 | 0.730 |
| Corrected (1.2.0 / link 1.1.0) | 25 | 5 | 6 | 0.833 | 0.806 | 0.820 | 0.811 |

### Changed identities (held-out only; n=3 newly resolved)

| Document | Mention | Original | Corrected |
|----------|---------|----------|-----------|
| M3TDOC010 | M2 | unresolved / `unknown_item` | accepted `M3TITM-003` via `explicit_code` |
| M3TDOC036 | M2 | unresolved / `unknown_item` | accepted `M3TITM-005` via `explicit_code` |
| M3TDOC062 | M2 | unresolved / `unknown_item` | accepted `M3TITM-006` via `explicit_code` |

No newly unresolved mentions; no identity reassignments among previously accepted items. Fixture and development: **zero** identity deltas / fact deltas.

### Novel facts (held-out)

| Ref | Original TP/FP/FN/F1 | Corrected TP/FP/FN/F1 |
|-----|----------------------|------------------------|
| A | 16 / 0 / 21 / 0.604 | **19 / 0 / 18 / 0.679** |
| B | 16 / 0 / 19 / 0.627 | **19 / 0 / 16 / 0.704** |

**Added canonical facts (3):** the three X4-recovered PRODUCES edges  
`(M3TFAC-0011, M3TITM-003|005|006)` from M3TDOC010 / 036 / 062.  
**Removed:** none.

**X4-target recovery by corrected runtime:** **all three recovered** (`recovered_by_corrected_runtime: true`).

### Fully qualified facts (held-out promotion metric)

Original TP16 FP0 FN21 → Corrected **TP19 FP0 FN18**.

### Downstream Q4–Q7 (Reference A, held-out)

| | Original F1 | Corrected F1 |
|--|-------------|--------------|
| Q4 | 0.523 | 0.523 (unchanged) |
| Q5 customers | 0.500 | 0.500 (unchanged) |
| Q6 | 0.433 | **0.519** |
| Q7 | 0.750 | **1.000** |

Incident availability unchanged (9/24 available, rate 0.375). Base graph preservation: all checks true.

### Development / fixture

No fact or Item-linking change vs original X2 under 1.2.0 (development already linked those items by name or other paths).

---

## 3. Construction configuration versions

| Version | Path | Item linking | Role |
|---------|------|--------------|------|
| 1.1.0 | `configs/m3.3_frozen_construction_config_1.1.0.json` | `m3.3-item-link-1.0.0` | Frozen M3.4 construction; SHA `d7bf992b…` |
| 1.2.0 | `configs/m3.3_frozen_construction_config_1.2.0.json` | `m3.3-item-link-1.1.0` | Post-hoc F7 remediation |

**Historical replay verification:** held-out X2 with default/`1.0.0` linking reproduces original Ref A TP/FP/FN 16/0/21 (`m3_5a_remediation/verification/historical_1_1_0_x2_heldout_check.json`).

---

## 4. Corrected metric conventions (F1)

Documented in `m3_5a_remediation/METRIC_CONVENTION_F1.md`.  
F1 = `2TP/(2TP+FP+FN)`; undefined only when denom=0.  
B0 and X1 with TP=FP=0, FN=37 both report **F1=0**. Historical `summary.json` bytes preserved (still shows legacy X1 `null`).

---

## 5. Protocol erratum and authorization (F2/F8/F9)

- Frozen protocol SHA-256 **unchanged:**  
  `a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d`
- Erratum: `configs/m3.4_protocol_erratum_1.0.0.json`  
  - Contemporaneous vs retrospectively documented settings separated.  
  - Construction 1.1.0 SHA, retry limit=1 / consumed=0, X4 relaxed-first+strict-overlay, Phase B auth metadata.
- Authorization: `assert_heldout_access` requires CLI flag **and** Phase B file **and** protocol hash pin.  
  - **Confirmed historical path:** e2e `run-offline` double-gated; Phase B file pins protocol hash; `l2_heldout_m34` archive present.  
  - **Enforcement gap (remediated):** extract/construct CLIs previously flag-only.

---

## 6. Domain constraint matrix

See `m3_5a_remediation/DOMAIN_CONSTRAINT_MATRIX.md`.

Summary: canonical `ProducesRecord.lead_time_days` and incident type/start_date/status are required at the Pydantic/dataset layer; Neo4j constraints are id-uniqueness only; frozen promotion additionally requires lead time and incident status for accepted document-derived facts. Analytical D2 can admit PRODUCES without lead time but is non-materializable.

---

## 7. Recovered evaluation summaries

Directory: `m3_5a_remediation/recovered_summaries/` (see `INDEX.json`).

**Recovered:** Ref B matrix; B0–X4 downstream Ref A F1 headlines; D0–D3 fact metrics + added edges; V0–V5 fact metrics + exact added/removed edges; raw rejection counts by kind/reason (held-out: 26 rows / 72 docs; ambiguous_quote_location 18, predicate_endpoint_type_mismatch 8); qualifier field-mismatch tallies (held-out: temporal_scope 17, source_stance 14, modality 3); token/latency usage + audit ledger deltas.

**Limitations:** no full qualifier confusion matrix; D/V Q4–Q7 micro-metrics absent from archived ablation/domain summaries (audit null; not fabricated).

---

## 8. Supplemental semantic review

Paths (separate from seed **3401** / 14-claim sample):

- `m3_5a_remediation/semantic_review_supplemental/README.md`
- `m3_5a_remediation/semantic_review_supplemental/supplemental_semantic_review.json`
- `m3_5a_remediation/semantic_review_supplemental/supplemental_semantic_review.md`

Cases: M3TDOC014, M3TDOC040 (D2); M3TDOC022, M3TDOC048 (V2).  
`human_label` null — **no human validation claimed**.

---

## 9. Unit and integration test results

| Suite | Result |
|-------|--------|
| Unit (`tests/unit`) | **282 passed** |
| Integration (`tests/integration`, Neo4j test `:7688`) | **48 passed** |
| Dev fingerprint before/after | `f78bd402…` **unchanged** |
| Corrected X2 held-out materialization + Q4–Q7 parity on test DB | **ok** (`m3_5a_remediation/verification/corrected_x2_heldout_parity.json`) |

New/extended tests: item alias policy, count-based F1, held-out authorization, protocol erratum / construction hash.

---

## 10. Remaining limitations

- F3, F4, F5, F10 deferred as documented.
- Original M3.4 metric artifacts retain legacy B0/X1 F1 asymmetry in frozen JSON.
- Construction sha was not originally hash-pinned in the frozen protocol (erratum only).
- D/V downstream Q4–Q7 not in archived summaries.
- Qualifier confusion counts not available as a dedicated contingency artifact.
- Post-hoc F7 metrics must not replace the frozen held-out headline evaluation.

---

## 11. Suggested commit message

```
Remediate M3.5a audit findings F7/F1/F9 with construction 1.2.0 and protocol erratum

Add product_code item-link alias behind versioned construction config 1.2.0 while
preserving 1.1.0 behavior; unify empty-prediction F1; centralize held-out
authorization; document protocol integrity erratum and domain-constraint matrix;
archive post-hoc F7 replay diagnostics without altering frozen M3.4 results.
```

---

## Stop

M3.5a remediation tasks complete. **Do not begin M3.5b or M4** from this report.
