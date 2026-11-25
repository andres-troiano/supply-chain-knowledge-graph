# M5.0 Stage B — Pilot Report

**Verdict:** Pipeline is operational. Paid L2 pilot (14/14 processed), offline replay, and non-oracle construction succeeded. Semantic correctness is useful but imperfect; full-corpus extraction still requires owner approval.

Distinguish **successful execution** from **semantic correctness** throughout.

---

## 1. Preflight findings and corrections

### Cross-source incident identity
- **5 documents** (`GDOC004`, `GDOC028`, `GDOC044`, `GDOC059`, `GDOC069`) labeled `corroboration_affects` against **5 structured reference incidents**.
- Architecture mints `DOCINC-*` and does **not** resolve to `GINC-*` → these would create **duplicate representations** of the same reference event while gold dispositions incorrectly assumed successful incident corroboration.
- **Correction:** replaced with supported `corroboration_produces` (stated lead time → `eligible_attribute_corroboration`). Planner `_plan_filler` no longer emits AFFECTS corroboration. No event resolution implemented; structural world unchanged.

### Partial-knowledge / lead-time semantics
- **3 documents** (`GDOC017`, `GDOC046`, `GDOC051`) tagged `unknown_lead_time` but used **ambiguous** lead-time text (`"a few weeks"` / `"several weeks"`) with disposition `missing_required_attribute`.
- Under **M4.1**, ambiguous stated values correctly block; **missing** lead time alone must not. Dispositions reflected ambiguous-value rules, not “unknown = missing.”
- **Correction:** re-authored with truly missing lead time → `eligible_novel_fact`. Historical M3 completeness flag `REQUIRE_LEAD_TIME_FOR_NOVEL_PRODUCES` remains (default false). No promotion policy change.

### Documentary sample
Full rendered text + intended annotations for pilot/focus docs: `reports/pilot_document_review.json`, `reports/preflight_focus_documents.json`. **Not** independent human validation.

---

## 2. Final pilot selection (14)

`GDOC009`, `GDOC014`, `GDOC018`, `GDOC029`, `GDOC037`, `GDOC046`, `GDOC062`, `GDOC069`, `GDOC070`, `GDOC085`, `GDOC094`, `GDOC095`, `GDOC098`, `GDOC109`

Original selection preserved; only corrected docs among this set (`GDOC046`, `GDOC069`) changed content hashes.

---

## 3. Model availability and configuration

| Field | Value |
|---|---|
| Configuration | `X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17` |
| Model snapshot | `gpt-5.4-mini-2026-03-17` (**available**; no substitution) |
| Prompt | Frozen `L2-few-shot-v1` + fixture demos |
| Max output tokens | 4096 |
| Ledger | `extraction_output/m5_usage_ledger.json` |

---

## 4. Extraction counts

| Metric | Value |
|---|---|
| Successful (available) | 12 |
| Partial | 2 (`GDOC070`, `GDOC094`) |
| Operational failures | 0 |
| Stop reason | none |

---

## 5. Extracted assertion counts and grounded samples

- Mentions: 27 · Events: 6 · Grounded assertions: 17 (`PRODUCES` 10, `AFFECTS` 7)
- Per-doc assertion counts in `extraction_output/m5_pilot/pilot_run_summary.json`

Representative grounded outcomes:
- **GDOC014:** 2× AFFECTS, 1 event (multi-facility collapsed onto one local event)
- **GDOC037:** 2× AFFECTS, 2 events (multi-event preserved)
- **GDOC046:** PRODUCES with `lead_time_status=missing` (M4.1 path)
- **GDOC069:** PRODUCES corroboration, lead_time 20 days stated
- **GDOC094:** AFFECTS with `source_stance=rejected`, `modality=possible` (partial)
- **GDOC098:** PRODUCES lead_time_days=46 (conflicts with structured value → withheld at promotion)

---

## 6. Linking and promotion outcomes

Non-oracle construction: M2 reconstructed Dataset + `M33_E3_CONFIGURATION` + `M4_1_PROMOTION_CONTROLS`. No gold/oracle inputs.

| | |
|---|---|
| Candidates | 17 |
| Accepted novel facts | 7 |
| Materialization | accepted 8 · corroboration_only 4 · withheld 5 |
| Validation errors | 0 |
| Reconstructed after pilot delta | produces 217 · incidents 26 · incident_facilities 31 |

Disposition mix included novel AFFECTS/PRODUCES, relationship/attribute corroboration, negative, conditional, rejected stance, ambiguous entity, and attribute conflict — as expected for the stratified pilot.

---

## 7. Representative vs intended reference

| Doc | Intent | Extraction / promotion |
|---|---|---|
| GDOC014 | Multi-facility AFFECTS, partial attrs | Predicates match; events collapsed to one local id |
| GDOC037 | Multi-event AFFECTS | Predicates + 2 events match intent |
| GDOC046 | Novel PRODUCES, unknown LT | Missing LT extracted; promoted novel |
| GDOC069 | PRODUCES corroboration (replacement) | Extracted and corroboration_only |
| GDOC094 | Rejected stance | Stance captured; withheld |
| GDOC098 | Attribute conflict (46 days) | 46 days extracted; attribute_conflict withheld |

---

## 8. Known errors and limitations

- **GDOC070 (partial):** model labeled lead_time_status=`stated` without `lead_time_days` (misread “Starting this quarter”); grounding rejected attributes. Gold is `unresolved_mention` — extraction error, not promotion.
- **GDOC014:** multi-facility → single event id (extraction grouping), still two AFFECTS edges.
- **DOCINC ≠ GINC:** architectural limitation unchanged.
- No F1 benchmark computed; no component tuning performed.

---

## 9. Offline replay

All successful/partial pilot docs replay in `offline_replay` with **zero** additional paid requests or spend change (`$0.108985` before = after).

---

## 10. Cost and usage

| Metric | Value |
|---|---|
| Paid requests | 14 (no retries charged) |
| Input tokens | 93,654 (cached input reported 63,232) |
| Output tokens | 8,610 |
| Estimated cost | **USD 0.108985** (ceiling USD 1.00) |

---

## 11. Tests and files changed

- Tests: `tests/unit/m5/` — **9 passed**
- New: `preflight.py`, `stage_b.py`, archive layout, review/preflight/pilot reports
- Updated: planner (`scenarios.py`), docs, integrity/FREEZE, 8 corrected documents + annotations
- Pilot artifacts (gitignored): `extraction_output/m5_pilot/`, `extraction_output/m5_usage_ledger.json`, cache
- No Git commit/push by agent

---

## 12. Integrity status

| Check | Result |
|---|---|
| Historical `data/documents` FREEZE presence | OK |
| Historical **file-hash** verification | OK (0 errors) |
| M5 world integrity/FREEZE | Refreshed after preflight + pilot report (`stage: B_pilot`, `paid_scope: pilot_only`) |
| Future L2 archive location | `data/m5_world/archives/l2_extraction/` (documented; not fully populated) |

---

## 13. Readiness recommendation

**Ready for owner-approved full-corpus L2 extraction** from an *operational* standpoint: config frozen, model available, cache/replay works, construction/promotion path works end-to-end on stratified scenarios.

Do **not** treat pilot semantic quality as perfect. Full extraction + combined graph materialization still require explicit owner approval. Stop condition honored: remaining corpus not extracted.
