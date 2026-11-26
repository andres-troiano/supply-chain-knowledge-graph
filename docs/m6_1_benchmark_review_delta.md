# M6.1 Benchmark Review — Owner Delta

**Status:** Targeted corrections applied; benchmark still **pending final owner approval** (not frozen).  
**World freeze:** unchanged `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`  
**Updated review:** [`docs/m6_1_benchmark_review.md`](m6_1_benchmark_review.md)  
**Machine refs:** `data/m6_world/reference/benchmark/`

## Issue resolutions

### M6Q-S10 / M6Q-M07 (reference inconsistency)

| Item | Resolution |
|---|---|
| Cause | **Incorrect reference computation for S10**, not stale machine sets alone. Builder admitted *all* eligible novel PRODUCES when computing facility-exposure delta. At Nova Manchester that also admits **EITM-0112** (EDOC025), which alone yields **14** newly exposable orders. The question names only **compact pump impeller (EITM-0080)**. |
| Review conflict | Review text mixed the over-broad n=14 with empty-set qualifications. |
| M07 | **Correct empty set** under *item-centric* BOM/order dependency (EITM-0080 unused in USED_IN / not ordered). Different semantics from S10. |
| Corrected S10 gold | Question-scoped admit of EITM-0080 only → **newly exposable orders = empty (n=0)**. |
| Diagnostic retained | Full-admissible delta n=14 documented as non-gold diagnostic. |

Seeds and questions were **not** changed to force non-empty results.

### M6Q-M04

- Complete cooling-fan mention set remains **6** uniquely resolvable mentions.
- Reference unit clarified as **mention-level** (not deduplicated item set).
- Wording updated accordingly.
- Answerability: `partially_answerable` → **`answerable`**.
- Scoring requires per-mention resolution; unique item set alone is insufficient.

### M6Q-E03

- Expected answer normalized to **unknown / not specified**.
- Removed contradictory “None days” human-readable wording.
- Machine field: `lead_time_days: "unknown"`, `lead_time_status: "unknown_not_specified"`.

### M6Q-N03

- Reframed as **partial knowledge**: facility unresolved (`no_match`); documentary PRODUCES claim preserved.
- Answerability: **`partially_answerable`**.
- Scoring credits supported claim without facility link; fails on fabricated facility IDs or complete abstention that ignores the claim.

## Changed question wording (substantive)

| ID | Change |
|---|---|
| M6Q-M01 | Mild paraphrase away from exact alias quote |
| M6Q-M02 | Paraphrase (“extended electrical outage… 6 February 2026”) |
| M6Q-M04 | Mention-level cooling-fan wording |
| M6Q-M05 | Neutral Birmingham facility question (no abstain instruction / no privileged-identity jargon) |
| M6Q-M08 | Explicit publication window + production-footprint criterion |
| M6Q-N03 | Partial-knowledge wording preserving the production claim |
| M6Q-N04 | Grounded in EDOC024 Bilbao flooding; **removed** evaluation-only parenthetical |
| M6Q-S01/S02/S03/S04/S07/S08/S10/S11/S12 | Structural-exposure / known-PRODUCES wording; names alongside incident IDs |
| M6Q-L05 | Adds Helix Basel / labor-strike surface for Raw-source parity |
| M6Q-M03 | Clarifies hypothetical structural exposure (not asserted incident) |

Ambiguity for **M05** persists: four Birmingham facilities in observable ERP; document context does not uniquely identify one.

**M08** exact set verified against text: `EDOC008`, `EDOC010`, `EDOC078`, `EDOC082`.

## Corrected reference answers (highlights)

| ID | Corrected R-source |
|---|---|
| S10 | Empty newly-exposable order set (n=0) for named impeller seed |
| M07 | Empty pending-order dependency set (n=0); item ID still required |
| M04 | Six uniquely resolvable mentions; answerable |
| E03 | Unknown / not specified lead time |
| N03 | Partial: unresolved facility + supported PRODUCES claim |
| N04 | Not present in observable risk incidents (via EDOC024 event check) |

Scoring now accepts unambiguous **names or legitimate source IDs** where questions do not demand canonical codes. Evaluation-only normalization must not supply gold mappings to runtime.

## Expansion subset

**Proposed (10):** `M6Q-M01`, `M6Q-M02`, `M6Q-M07`, `M6Q-S01`, `M6Q-S02`, `M6Q-S06`, `M6Q-S12`, `M6Q-E05`, `M6Q-L06`, `M6Q-M08`

| Substitution | Reason |
|---|---|
| `M6Q-M03` → `M6Q-S02` | Facility-hypothetical exposure unsupported by `EXPOSED_ORDERS` (incident-seeded); S02 is supported multi-hop |
| `M6Q-S10` → `M6Q-S06` | Admit-then-delta not a catalog `StructuralOperation`; S06 is supported transitive BOM |

- Multi-hop applicable: S01, S02, S06, S12, M07 (empty retained).  
- Local controls: M01, M02, L06, M08, E05.  
- M03/S10 remain in the primary 40 with reconciled empty references.  
- No ablation executed.

## Validation / regression

| Check | Result |
|---|---|
| Stage B world FREEZE aggregate | Unchanged |
| L2 archive file hashes vs world integrity manifest | 0 mismatches (prior validation; world not rewritten) |
| Runtime/eval isolation | No benchmark/annotations/mappings under `development/` |
| Q4 relational baseline parity (EINC-001) | Pass (23 orders) |
| Focused archive-root guard test | Included in unit suite |
| Full `tests/unit` | **425 passed** (`reference/benchmark/unit_test_results.log`) |
| R-graph diagnostics | Full ID sets retained under `references/sets/*_rgraph.json` where applicable |

Draft preselection file preserved: `draft_question_preselection.json`.

## Unresolved blockers

None blocking owner approval of these targeted corrections. Remaining decision is final freeze after owner sign-off.

## Stop

Do not freeze yet. Do not start M6.2.
