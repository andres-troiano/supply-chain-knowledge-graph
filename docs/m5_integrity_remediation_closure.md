# Pre-M6 Integrity Remediation — Closure Report

**Date:** 2026-11-25  
**Scope:** Integrity, correctness, and reproducibility only.  
**Not in scope:** Performance tuning, prompt/model/threshold changes, traversal-depth changes, new strategies, new evaluation worlds, paid API calls, M6 implementation.

---

## Root causes addressed

1. **Context assembly mutation** — `_computed_projection` shallow-copied `answer.payload` and mutated nested `aggregated_answer` ID lists, poisoning saved `RetrievalResult`s after assembly.
2. **Offline replay mismatch (G05/M1/M2)** — packaging-time reassembly from already-truncated semantic payloads produced `computed_field_mismatch` and flipped deterministic fallback; previously misattributed to mandatory-qualification soft diffs.
3. **Fact-evidence projection asymmetry** — `retrieve_fact_evidence(fact_id=...)` skipped edge lookup, leaving `relationship_attributes={}` and `edge.exists=null` even when the positive edge existed.
4. **Provenance consistency** — successful offline audits were not yet encoded as a reusable check.

---

## Files changed

| Area | Paths |
|---|---|
| Assembly immutability | `src/supply_chain_kg/qa/assemble.py` |
| Fact evidence parity | `src/supply_chain_kg/retrieval/evidence.py` |
| Replay modes | `src/supply_chain_kg/qa/replay.py` (new), `src/supply_chain_kg/qa/deserialize.py`, `scripts/m5_4_package_and_replay.py` |
| Provenance checks | `src/supply_chain_kg/evaluation/provenance_consistency.py` (new) |
| Tests | `tests/unit/qa/test_assemble_immutability.py`, `tests/unit/m5/test_provenance_consistency.py`, `tests/integration/test_fact_evidence_projection.py` |
| Docs | `docs/m5_4_closure_report.md` §J, `docs/m5_4_question_answering.md`, `docs/m5_1_graph_retrieval.md`, `docs/m5_0_dataset.md`, this file |

Frozen historical pilot JSON under `artifacts/m5_4_pilot/` was **not** rewritten.

---

## Implementation decisions

- **Deep copy** of the answer payload before bounding (smallest fix; no assembly redesign).
- **Historical vs full-pipeline replay** as explicit modes; do not invent omitted IDs from truncated historical captures.
- Fact-id path resolves endpoints from `CanonicalFact` then uses `ensure_fact_ref` / `lookup_canonical_edge`; CanonicalFact alone does not imply `relationship_exists`.
- `enrich_facts` stub creation also uses edge lookup so other callers do not recreate empty attribute maps.
- Provenance consistency operates on graph CSV directories + provenance bundle (no Neo4j required; no hardcoded M5.0 counts).

---

## Regression tests added

- Assembly deep equality / semantic budget counts / repeated assembly / serialize round-trip / structured unchanged.
- Historical replay fidelity for G05/M1/M2; full-pipeline limitation flags for truncated payloads.
- Corrected-pipeline fixture: complete semantic result → assemble → save → reload → same validation/render.
- Fact-evidence PRODUCES/USED_IN parity, unknown lead time, provenance-only anchor, missing fact id.
- Offline M5.0 provenance consistency (bindings, attributes, novel edges, non-accepted-only edges).

---

## Test results

| Suite | Result |
|---|---|
| Unit | **410** passed |
| Integration (neo4j-test `:7688`) | **109** passed |
| **Total** | **519** passed |

Targeted additions: assembly immutability, historical/full-pipeline replay, fact-evidence projection, provenance consistency — all green.

### Dual-mode offline replay (frozen pilot inputs; no paid calls)

Written to `artifacts/m5_4_integrity_remediation/` (frozen `artifacts/m5_4_pilot/` untouched):

| Mode | Generation cases | Validation-issue matches | Fallback matches | Truncated inputs |
|---|---:|---:|---:|---:|
| `historical` | 14 | **14** | **14** | 3 (G05/M1/M2 flagged) |
| `full_pipeline` | 14 | 11 | 11 | 3 (G05/M1/M2 limited) |

### Provenance consistency (frozen M5.0)

- Expected edges / bindings: **1598 / 1598**; facts **1620**; attribute facts **1243**
- Violations: **0** (missing bindings, endpoint/ID disagreements, attribute mismatches, unsupported novel edges, non-accepted-only positive edges)
- Provenance-only anchors (informational): **22**

---

## Corrected replay behavior

| Mode | Inputs | Claim |
|---|---|---|
| `historical` | Frozen `assembled_context` + `reference_registry` + generation raw | Faithful validation/render replay of the original pilot decisions |
| `full_pipeline` | `retrieval_result` reassembly | Complete only when the retrieval payload is **not** already truncated |

Default remediation script output (does **not** overwrite frozen pilot tree): `artifacts/m5_4_integrity_remediation/`.

---

## Historical artifact limitations

- G05, M1, M2 stored `retrieval_result` payloads contain truncated `aggregated_answer.distinct_order_ids` with `*_total` markers.
- Original packaging-time `offline_replay.json` remains the historical 11/14 record.
- Full retrieval reproducibility cannot be claimed from those truncated captures; frozen assembled contexts remain the authority for historical QA decisions.

---

## Provenance consistency (frozen M5.0)

Run via `check_graph_provenance_consistency` on `data/m5_world/development/combined_graph` + `provenance/combined_provenance_bundle.json` (+ `base_graph` for novel-edge checks).

Expected: all edge↔binding↔fact endpoint/ID checks clean; attribute values agree; novel PRODUCES/AFFECTS have accepted promotion support; non-accepted-only positive edges = 0; provenance-only anchors listed informationally.

---

## Traversal depth (documented; **not** changed)

- Constructed development BOM is acyclic.
- Longest BOM chain: **17** hops.
- Maximum shortest BOM distance for pending-order exposure: **11** hops.
- **DOCINC-GDOC060-EV1**: 73 orders at depth 10; 86 at depth 11 or 17.
- Structured/semantic default depth **10**; Text-to-Cypher permitted variable-length depth **17**.
- M6 depth policy remains an owner experimental-design decision.

---

## Remaining issues / limitations

- Historical semantic retrieval captures for G05/M1/M2 remain truncated (by design of artifact preservation).
- `reachability_beyond_bound_assessed` remains false (depth disclosure is qualitative/qualification-based).
- No citation-contract redesign; G02 N1 behavior unchanged.
- No performance or strategy optimization.

---

## Confirmation

No model/prompt/threshold/embedding changes; no retrieval-strategy optimization; no traversal-depth default changes; no new evaluation world; no paid API calls; no frozen-artifact rewrites; no Git staging/commits/pushes; M6 not started.
