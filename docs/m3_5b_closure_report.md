# M3.5b — Architecture Retrospective Closure Report

**Status:** Closed (documentation alignment only)  
**Authoritative design record:** [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md)  
**Date:** 2026-11-24  

No production code, infrastructure, paid API, M4.1 implementation, or Git operations were performed.

---

## 1. Factual verification of the retrospective

Checked experimental claims and path references against frozen / remediation artifacts.

| Claim | Verdict |
|---|---|
| X2 held-out 16/37 novel facts, 0 FP vs Ref A, F1 ≈ 0.604 | **Match** (`m3_benchmark_output/metrics/heldout_test/summary.json`) |
| Q4 F1 0.245 → 0.523; Q5 customers 0.250 → 0.500 (B0→X2) | **Match** (0.2448 rounds to 0.245; 0.5226 rounds to 0.523) |
| D1 +4 AFFECTS, all in Ref A | **Match** (`domain_counterfactuals/heldout_test/summary.json` `additional_vs_d0.D1`) |
| D2 +2 PRODUCES absent from Ref A; audit source-supported | **Match** (FP vs Ref A = 2; supplemental D2 cases) |
| V2 +2 only-in-Ref-A PRODUCES; V5 +2 incorrect AFFECTS | **Match** (`ablations/heldout_test/summary.json` deltas) |
| Held-out normalized event-type acc 0.333 on 33 aligned; qualified F1 0.733→0.527 | **Match** (audit evidence 02 / published claims) |
| F7 / construction 1.2.0 post-hoc recovered 3 X4-target facts; 19/37 F1 ≈ 0.679 | **Match** (`m3_5a_remediation/f7_replay_construction_1.2.0/`) |
| Completeness required at app/dataset Pydantic layer; Neo4j id uniqueness only | **Match** (`DOMAIN_CONSTRAINT_MATRIX.md`, `models.py`, `database.py`) |
| Referenced audit/remediation/protocol paths | **All present** |
| Original M3.4 primary; 1.2.0 post-hoc; D/V downstream unavailable; human review deferred | **Consistent** with M3.5a closure |

### Discrepancies

**None material** between the retrospective’s experimental figures / implementation descriptions and available artifacts.

**Documentation staleness corrected in this closure** (not errors in the retrospective itself):

- README / `m3_design.md` still listed M3.5 as planned and used the older broad M4 wording.
- `m3_design.md` still said M3.2 “live LLM pending” despite archived held-out L2.
- Supplemental review README still blocked “any M3.5b” pending human labels.

No architectural decisions were reinterpreted or expanded.

---

## 2. Documentation changes

| Path | Change |
|---|---|
| `README.md` | Marked M3.5a/M3.5b complete; reduced M4.1–M4.3 / M5–M7 roadmap; required vs deferred distinction |
| `docs/m3_design.md` | Status line + stage table; deferred list aligned to retrospective |
| `docs/m3_end_to_end_evaluation.md` | M3.5b complete; points to retrospective; M4 not started |
| `docs/data_integration.md` | Provenance pointer → M4.2 (reduced scope) |
| `docs/knowledge_construction.md` | Clarify 1.1.0 primary vs 1.2.0 post-hoc diagnostic |
| `m3_5a_remediation/semantic_review_supplemental/README.md` | Human review still deferred; M3.5b closed |
| `m3_5a_remediation/DOMAIN_CONSTRAINT_MATRIX.md` | Note consumed by M3.5b; M4.1 not started |
| `docs/m3_5b_closure_report.md` | This report |

**Unchanged (preserved):** frozen M3.4 results, corpus/annotations, configs, audit report, M3.5a remediation artifacts, and the owner retrospective text in `architecture_retrospective_m3.md`.

---

## 3. Required M4 vs deferred (documentation summary)

**Required (when M4 begins):**

- **M4.1** — Partial knowledge (optional type/start/status/lead time where appropriate; no fabricated defaults)
- **M4.2** — Persist assertions + lineage; small evidence/conflict retrieval
- **M4.3** — One narrow authorized attribute update demo (deferrable with owner approval if scope pressure)

**Deferred (not M4 completion criteria):** general event resolution; full reconstruction/event sourcing; temporal maintenance engine; advanced authority/truth discovery; broad longitudinal re-benchmark; ontology expansion (→ M7); owner human semantic review of frozen M3 packs.

---

## 4. Remaining limitations

- Human semantic review still deferred (F5).
- M3.5a documented limitations (F3/F4/F10, etc.) unchanged.
- M4 policies untested; no implementation yet.
- Exact M4 schemas/APIs/migrations intentionally unspecified.

---

## 5. Suggested commit message

```
Close M3.5b: align docs to architecture retrospective and reduced M4 roadmap

Record M3.5a/M3.5b completion, deferred human semantic review, and the
bounded M4.1–M4.3 / M5–M7 roadmap without starting M4 implementation.
```

---

## Stop

**M3.5b closed.** Do not begin M4.1 from this report.
