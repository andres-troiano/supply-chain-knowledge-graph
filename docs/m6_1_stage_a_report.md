# M6.1 Stage A Report — Offline Evaluation World

**Status:** Stage A complete (offline). **M6.1 is not complete** — Stage B extraction, combined-graph construction, benchmark questions/references, and final world freeze remain.  
**World:** `data/m6_world/` · version `m6.0-world-1.0.0` · Stage A freeze aggregate `82fa89f93bb2d5fffcf8c6b738e117be4078cf4b8d66a3d106e55966644d9d65`  
**Authority:** [`docs/m6_experimental_design.md`](m6_experimental_design.md), [`docs/m6_0_execution_plan.md`](m6_0_execution_plan.md)

## Verdict

Stage A offline generation succeeded under approved seeds and scale. Runtime/reference isolation holds. Frozen M5 artifacts are unchanged. Proposed runtime traversal bound **`M6_BOM_DEPTH = 10`** (full BOM topology; within Text-to-Cypher ceiling 17). Zero paid API calls were made.

---

## 1. What was implemented

| Change | Location |
|---|---|
| Injectable `WorldBuildSpec` | `evaluation/m5_world/world_spec.py` |
| M6 config (seeds, prefix `E`, ledger, paths) | `evaluation/m6_world/config.py` |
| M6 Stage A entrypoint | `evaluation/m6_world/build.py` |
| Parameterized Stage A build + source/mapping dumps | `evaluation/m5_world/build.py` |
| Document ID prefix (`EDOC` / default `GDOC`) | `documents/scenarios.py`, `generate.py` |
| `write_heterogeneous_sources` | `evaluation/m1_fixture.py` |
| `--world-root` / ledger / archive resolution for Stage B paths | `stage_b.py`, `closure.py`, `verify_closure.resolve_closure_paths` |
| Path-isolation + artifact tests | `tests/unit/m6/` |

Historical M5 defaults remain the default when `spec` / root are omitted.

---

## 2. Stage A artifacts (completed)

```
data/m6_world/
  FREEZE.json                          # stage=A, paid_extraction_executed=false
  integrity_manifest.json
  development/                         # runtime only
    documents/EDOC*.json               # 110
    item_catalog.json
    base_graph/                        # frozen-E3 reconstruction (not gold)
    manifest.json
  reference/                           # evaluation-only
    reference_world/ + expected_reference_world/
    annotations/EDOC*.json
    ground_truth_mappings.json         # generator identity mappings
    relationship_facts.json
    source_coverage_manifest.json
    item_aliases.json, world_config.json, …
  structured/
    observable_sources/{erp,procurement,risk}/   # exact coverage-filtered records
    reconstructed_dataset/
    source_coverage_manifest.json
    reconstruction_report.json, lineage.json, …
  reports/
    suitability_report.json, stage_a_summary.json,
    extraction_runner_plan.json, traversal_depth_stage_a.json, …
```

Gold mappings and annotations are **not** under `development/`. Reconstruction used frozen E3 on observable sources only — **not** generator identity mappings.

---

## 3. Integrity summary

### Entity / relationship counts (reference world)

| Entity / edge | Count |
|---|---:|
| Suppliers / facilities / items | 40 / **60** / 200 |
| Customers / orders / incidents | 40 / 350 / 40 |
| PRODUCES / USED_IN / order_items / AFFECTS | 230 / 192 / 711 / 50 |

Facility count 60 (vs M5’s 62) is expected under the same 1–2 facilities/supplier distribution with a new seed.

### Documents and assertions

| Metric | Value |
|---|---:|
| Documents | 110 (`EDOC001`–`EDOC110`) |
| Gold assertions | 150 |
| Identity mappings | 215 (20 no-match) |

### Coverage / withholding

| Partition | Count |
|---|---:|
| Documentary-only PRODUCES | 20 |
| Documentary-only incidents | 18 |
| Corroboration PRODUCES | 20 |
| Structured-only PRODUCES | 190 |

Observable structured: 208 procurement sourcing rows; 22 risk incidents (40−18); reconstructed incidents 22 / PRODUCES 208 / AFFECTS 29. Quarantined ER records: **2**.

### Scenario / disposition distribution (gold)

**Scenarios (doc tags):** corroboration_produces 43, multi_assertion 38, documentary_only_affects 17, documentary_only_produces 16, ownership_context 12, partial_knowledge 10, negative 8, planned_or_conditional 8, distractor 8, unknown_lead_time 8, attribute_conflict 6, ambiguous_mention 4, unresolved_mention 2, …

**Dispositions:** eligible_novel_fact 39, eligible_relationship_corroboration 38, eligible_attribute_corroboration 37, negative_assertion 9, planned_or_conditional 8, attribute_conflict 6, ambiguous_entity 6, rejected_or_unendorsed 2, possible_only 2, unresolved_entity 2, historical_not_current 1.

### Checks performed

| Check | Result |
|---|---|
| `validate_dataset` on reference world | Pass |
| BOM acyclicity | Pass (DAG) |
| Max BOM depth | **10** |
| Source CSV round-trip (`load_heterogeneous_sources`) | Pass |
| Persisted sources ≡ coverage-filtered generator sources | Pass |
| Reconstruction from persisted sources ≡ Stage A `reconstructed_dataset` | Pass |
| Runtime/reference isolation | Pass |
| M5 `FREEZE.json` aggregate unchanged | Pass (`fbbdbf11…acecc5`) |
| Stage A reproducibility (docs, coverage, identity mappings) | Pass |
| Full integrity aggregate across regen | Differs (timestamped reports / absolute paths in runner plan) — expected; content checks above are authoritative |

Tests: `uv run --locked pytest tests/unit/m6/ -q` → **9 passed**.

---

## 4. Proposed M6 runtime traversal bound

Measured offline on Stage A reference world (`reports/traversal_depth_stage_a.json`):

| Metric | Value |
|---|---:|
| Max BOM dependency depth (`USED_IN` chain) | **10** |
| Max depth for complete shortest pending-order exposure (`reference_graph`) | **7** (worst: `EINC-013`) |
| Topology analytic: max incident→order composite path length | 11 (multi-edge metric; not pure BOM depth) |
| Text-to-Cypher `max_variable_length_depth` ceiling | 17 |

**Proposal:** freeze **`M6_BOM_DEPTH = 10`** for C1–C3 runtime operations (sufficient for the full BOM topology of this world). Independent reference computations should continue to use complete reachability (`max_depth` ≥ 10, or an explicit unlimited/high sentinel). Do **not** change historical `DEFAULT_BOM_DEPTH=10` semantics for M5 artifacts.

**TtC:** required bound 10 ≤ 17 → **no owner exception needed** for the validator ceiling. Re-verify against the constructed graph after Stage B.

---

## 5. Reference design reminder (later benchmark; not built here)

- R-source structural answers = observable structured facts **plus** admissible documentary facts from independent gold — never L2 / linking / promotion outputs.
- Do not force-resolve ambiguous mentions via privileged `underlying_identity`.
- Do not copy R-world attributes unless supported by observable sources.
- Prefer question-specific reference helpers over a general oracle framework.
- Select information needs independently of Stage B construction errors.

---

## 6. Stage B readiness

| Item | Status |
|---|---|
| Runtime documents + catalog + base_graph | Ready |
| Frozen construction configs recorded | `reports/construction_config_defaults.json` (X2 L2, M33_E3, M4.1, M2 E3) |
| Extraction plan | `reports/extraction_runner_plan.json` |
| Dedicated ledger path | `extraction_output/m6_usage_ledger.json` (empty until extract) |
| `--world-root data/m6_world` on closure/stage_b | Wired |
| Paid extraction | **Not started** |

**Expected workload:** 110 documents, configuration `X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17`.  
**Indicative full extraction cost (plan):** **~$0.90** (same estimator as M5).  
**Updated recommended cap (unchanged):** **USD 5.00** for Stage B extract; no spend without separate owner authorization.

### Exact commands for authorized extraction (do not run until approved)

```bash
# Full extract into M6 ledger / out dirs (paid)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world \
  --extract

# After extract succeeds:
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world \
  --finalize-archive

uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world \
  --verify-archive-replay

uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world \
  --construct --provenance --materialize
```

Offline rematerialize later (no paid calls), once the L2 archive exists:

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world \
  --all --skip-extract
```

Use authorized test Neo4j only; do not mutate the M5 development database.

---

## 7. Explicit non-claims

- M6.1 is **not** complete.
- Combined documentary graph, L2 archive, benchmark questions/references, A/B baselines, and held-out QA are **out of scope** for this step.
- Stage A freeze ≠ final M6 world freeze after Stage B.

---

## Stop

Awaiting owner review and separate authorization before any Stage B paid extraction.
