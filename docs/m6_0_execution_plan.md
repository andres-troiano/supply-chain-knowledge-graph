# M6.0 — Feasibility and Minimal Implementation Plan

**Status:** Inspection complete; awaiting owner approval before M6.1.  
**Authority:** [`docs/m6_experimental_design.md`](m6_experimental_design.md) (scope, DoD, guardrails).  
**This document:** operational decisions only — does not redesign the experiment.

## Verdict

**Feasible within approved scope**, with the following minor implementation adjustments (not scope expansions):

1. Stage A already accepts `--root`; Stage B / closure / verify still hardcode `data/m5_world` and must take `--world-root`.
2. Persist two missing Stage A dumps (coverage-filtered heterogeneous sources; generator identity mappings).
3. Thin A/B corpus builders + text-hit assembly; do not invent computed answers for A/B.
4. Thin seed-local assembly path for the expansion experiment (reuse captured C3 seeds; skip multi-hop expansion).
5. M6 runtime depth override for C1–C3; leave historical `DEFAULT_BOM_DEPTH=10` and M5 artifacts unchanged.

No blocker requiring an owner redesign of architectures or the 40-question protocol. Owner gates below are configuration/budget freezes, not feasibility blockers.

---

## 1. Evaluation world

### Proposed identity

| Field | Proposed value | Notes |
|---|---|---|
| Root | `data/m6_world/` | Separate from `data/m5_world/` |
| Dataset version | `m6.0-world-1.0.0` | |
| Partition | `development` (runtime tree name unchanged) | Eval-only gold under `reference/` |
| Identity prefix | `E` | Distinct from M5 `G` |
| World seed | `20261201` | New; not M5 `20261125` |
| Coverage seed | `20261201` | |
| Alias seed | `20261202` | |
| Topology seed | `20261203` | |
| Document seed | `20261204` | |
| Generator scale | Reuse `M5_DEV_CONFIG` sizes (40/62/200/40/350/40, 110 docs) | Same structural class; new seeds only |
| Construction | Frozen X2 L2 + M33_E3 + M4.1 + M2 E3 | Same as M5; no retuning |

### Artifact layout (mirror M5 + two required dumps)

```
data/m6_world/
  FREEZE.json
  development/          # runtime: documents, item_catalog, base_graph, combined_graph, provenance
  reference/            # eval-only: reference_world, annotations, coverage, ground_truth_mappings.json
  structured/
    observable_sources/ # NEW: erp|procurement|risk CSVs (coverage-filtered)
    reconstructed_dataset/
    source_coverage_manifest.json
  archives/l2_extraction/
  reports/
```

Do **not** place gold annotations, identity mappings, or reference_world under `development/`.

### Minimum code changes (M6.1)

| Change | Where | Why |
|---|---|---|
| Injectable seed/config bundle + root name | New thin `evaluation/m6_world/config.py` or parameterized `build_m5_world` | Seeds are module constants today (`m5_world/config.py`) |
| Dump observable sources after `apply_source_coverage` | `m5_world/build.py` (~after L256) | Design requires exact original sources; reuse `m1_fixture` / `write_m1_fixture` CSV patterns + `load_heterogeneous_sources` |
| Dump `identity_mappings` | Same; mirror `evaluation/benchmark.py` L679–682 | Admissible R-source structure without pipeline ER |
| `--world-root` on Stage B / closure / verify | `stage_b.py`, `closure.py`, `verify_closure.py`, `preflight.py` | Today `WORLD_ROOT` / `ARCHIVE_DIR` hardcoded to `data/m5_world` |
| Separate usage ledger | e.g. `extraction_output/m6_usage_ledger.json` | Avoid mixing M5 ledger (`extract_runner.py`) |

### Hardcoded paths to parameterize (generation path)

Priority: `m5_world/config.py` root name; `closure.py` `WORLD_ROOT` / `DEFAULT_FULL_OUT`; `stage_b.py` `ARCHIVE_DIR` / defaults; `verify_closure.py` `WORLD`; extract ledger path.

Downstream consumers (`semantic/config.py`, `retrieval/evidence.py`) stay M5-default for development smoke; held-out runs pass explicit M6 roots/indexes.

### Proposed generation commands (after M6.1 wiring)

```bash
# Stage A — no paid APIs
uv run --locked python -m supply_chain_kg.evaluation.m6_world.build --root data/m6_world

# Stage B — paid extraction (owner-approved cap)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure \
  --world-root data/m6_world --extract
# then finalize-archive / verify-archive-replay / construct --provenance --materialize
# Isolation: authorized test Neo4j only; do not touch M5 development DB
```

Reuse `evaluation/provenance_consistency.py` on `combined_graph` + provenance bundle (path-parameterized; already offline/CSV-based).

### Isolation

| Tree | Contents |
|---|---|
| Runtime | Original documents, catalog, constructed graphs/provenance |
| Evaluation-only | Annotations, identity mappings, reference world, question/reference specs |
| M5 | Untouched freeze; smoke-check substrate only |

---

## 2. Independent references (40 questions)

### R-source (primary)

| Kind | Construction | Reuse |
|---|---|---|
| Structural admissible facts | Observable records + **generator** identity mappings → Dataset (or coverage projection `_observable_dataset_view` as cross-check once equivalence is verified) | `coverage.py`, `build.py:_observable_dataset_view`, new thin projector |
| Documentary assertions | `DocumentEvaluationBundle` extraction + eligibility + evidence spans | `document_corpus/annotations.py` |
| Absent / withheld | Coverage partitions + reference − observable | `source_coverage_manifest.json` |

**Do not** use L2 extraction, E3 reconstruction, linking, or promotion outputs as R-source gold. Reconstructed/combined graphs are **R-graph** only.

### R-graph / R-world

- **R-graph:** frozen `combined_graph/` + provenance bundle; independent Python ops.
- **R-world:** `reference/reference_world/` (optional observability).

### Reference operations

| Need | Action |
|---|---|
| Q4–Q7 | Reuse `evaluation/reference_graph.py` |
| Q1–Q3 | Add thin Dataset helpers only if selected questions require them |
| Composition | Question-specific functions for the few compositional items — **no** NL reference planner |
| Complete reachability | Call refs with `max_depth` ≥ verified domain exposure diameter (see §5); do not inherit silent depth 10 |
| Documentary / epistemic | Gold dispositions + spans; small per-question narrative propositions where schema lacks fields |
| Cross-check | Manual spot checks; SQLite Q4 baseline (`relational_baseline.py`) where applicable |

### Question/reference package (minimal)

Per question (eval-only store, e.g. `data/m6_world/reference/benchmark/`):

- `question_id`, NL text, family, answer_type, answerability  
- Private reference spec + R-source answer (and R-graph when useful)  
- Evidence / qualifications / review_status  

Runtime execution inputs carry **only** question text (+ explicit strategy). No family labels, oracle seeds, or reference answers in runtime payloads.

---

## 3. Conventional RAG baselines (A / B)

### Shared stack to reuse

| Component | Module |
|---|---|
| Embedding model | `semantic/config.py`: `text-embedding-3-small` @ 1536 |
| Exact cosine | `semantic/vectors.py` (`VectorCollection.search`, `save_vector_artifacts`) |
| Paid embed client + cache/ledger | `semantic/embeddings.py` |
| Optional lexical ID boost | Pattern from `retrieve_lexical_baseline` (`semantic/candidates.py`) — freeze before held-out |
| Generation | `qa/generate.py`, `qa/llm_ops.py`, same model/prompt family as M5.4 |
| Context budget | `ContextConfig.max_context_tokens=3500` |

### New (minimal)

1. **A corpus builder:** deterministic templates for each coverage-filtered structured record; whole narrative documents (or one fixed char bound, disclosed); product catalog entries. No oracle joins.
2. **B corpus builder:** entity / fact / assertion cards from **actual** construction + provenance (including non-accepted with epistemic status). No gold annotations; no multi-hop summaries; no full raw docs beyond constructed representation. Shared catalog allowed explicitly.
3. **Single-collection retriever** (or flat multi-type store) reusing vector save/load; fixed top-k.
4. **`assemble_from_text_hits`:** populate evidence/fact registry entries; **empty** authoritative `computed_results`; no fake `distinct_*_count`; disable deterministic “Authoritative computed values” injection for A/B (`qa/render.py`).

### Fixed retrieval policy (freeze after M5 smoke)

| Knob | Proposed freeze |
|---|---|
| Model / dims | `text-embedding-3-small` / 1536 |
| Similarity | Exact cosine |
| Top-k | **12** single corpus (between dual-collection 8+8 and sparse 8) |
| Chunking | 1 record/card = 1 unit; documents = whole doc unless length forces one disclosed bound |
| Lexical boost | Optional exact-ID path; on/off frozen after smoke |
| Rerank / iterative / agentic | **Out of scope** |

### M5 development smoke (before freeze)

On M5 artifacts only: build A and B corpora from M5 sources/construction; embed once; run ≤5–8 hand questions spanning lookup / structural / epistemic; verify artifact shape, context budget accounting, and absence of computed-answer injection. No held-out M6 questions; no parameter sweep.

---

## 4. Common answer evaluation

### Preserve M5.4 layers

| Layer | Artifact | Scoring role |
|---|---|---|
| Computed retrieval | `RetrievalResult` / strategy payload | Diagnostic (C only); **not** primary success if omitted from final answer |
| Raw generation | `GeneratedAnswer` | Faithfulness / generation-error analysis |
| Validated + rendered final | `RenderedAnswer` / final text+status | **Primary** end-to-end score vs R-source |

### Minimal adaptation

- Shared final-answer record: normalized IDs/sets/scalars/status/text + system id + question id + cost/latency.
- Deterministic scorers for set/numeric/status questions (reuse normalization patterns from e2e metrics where faithful).
- A/B: score final rendered text/status only; never credit hidden retrieval hits.
- C1–C3: keep existing validate/render; still score **final** answer vs R-source for primary metric; compare computed vs R-graph as diagnostics.

### Manual review artifact (simple)

Eval-only JSONL/CSV, e.g. `artifacts/m6_review/answer_rubric.jsonl`:

```
question_id, system_id, blind_key, final_answer_text, status,
rubric_score ∈ {1, 0.5, 0}, strict_success ∈ {0,1},
unsupported_claim, appropriate_abstention, notes, reviewer
```

Present without system labels where feasible. No LLM judge. Owner applies §5.2 rubric from the design doc.

---

## 5. Traversal depth policy

| Layer | Policy |
|---|---|
| Historical M5 | Keep `DEFAULT_BOM_DEPTH = 10` (`retrieval/operations.py`); do not rewrite M5 artifacts |
| Independent reference | Complete reachability: set `max_depth` to verified domain need after Stage A topology (M5 needed **11** for shortest exposure; BOM depth **17**). Prefer `max(verified_shortest_exposure_hops, …)` with explicit recorded value |
| C1 / C3 runtime (M6 held-out) | Pass explicit `max_bom_depth` / interpretation depth = **same M6 bound** (not silent 10) |
| Text-to-Cypher | Validator already allows variable-length up to **17** (`ExecutionLimits.max_variable_length_depth`). Compatible with complete bound ≤17. Unbounded `[*]` remains rejected |

**Procedure:** After M6 Stage A, compute exposure diameter offline (CSV / `reference_graph`); freeze `M6_BOM_DEPTH` in world reports **before** question freeze. If topology unexpectedly exceeds 17, stop for owner decision (TtC validator ceiling) rather than silently diverge.

Distinguish: complete reference sets vs bounded runtime ops — measure runtime under the frozen M6 bound; report under-reach vs complete reference if any residual gap remains.

---

## 6. Graph expansion experiment

**Feasibility: feasible without significant refactor.**

Existing C3 path already captures interpretation, candidates, selected seeds, matched/excluded assertions (`semantic/pipeline.py` answer payload). `expand_seeds` is separable; `CLAIM_RETRIEVAL` already means no positive structural expansion.

### Smallest practical local condition

1. Run (or reuse) primary C3 capture for the preselected 8–12 questions.  
2. **Full:** reuse primary C3 final answer when seeds/expansion match exactly.  
3. **Local:** same seeds + matched assertions + deterministic **direct** local facts (entity cards / 1-hop typed lookups via existing retrieval ops); **do not** call multi-hop Q3–Q5 expansion or emit global computed aggregates; assemble → same generate/validate path with empty multi-hop `computed_results`.  
4. Preserve epistemic filtering in both conditions; freeze local-fact ordering before execution.

This is a thin assembly helper (~seed-local context), not a semantic-index or QA-pipeline redesign. If implementation reveals that local facts cannot be obtained without rewriting `expand_seeds`, **stop and request owner exception** per design §7 — do not broaden architecture.

Oracle-seed offline diagnostic: only if existing code supports it directly; not a completion criterion.

---

## 7. API usage and review workload

### Cost estimates (USD)

| Phase | Basis | Estimate | Proposed spend cap |
|---|---|---:|---:|
| M6 world construction (L2 extract ~110 docs) | M5.0 actual **~$0.87** (ceiling $5) | **~$1.0** (range 0.7–1.5) | **$5.00** |
| Corpus embeddings (A + B + C3 index) | M5.3 corpus **$0.000357** / 480 units; A may be ~2–4k units + docs | **≪ $0.05** | **$1.00** |
| M5 baseline smoke (A/B) | Few queries + embeds; M5.4 pilot whole was **$0.09** | **~$0.10–0.30** | **$1.00** |
| 200 primary Q×system outcomes | ~200 answer gens + query embeds for A/B/C3; contexts ≤3.5k tok | **~$1.5–4** | **$10.00** |
| Expansion experiment (8–12 local gens) | Reuse full C3; +8–12 generations | **~$0.10–0.40** | **$1.00** |
| **Total proposed ceiling** | | | **$18.00** |

**Known vs estimated:** M5.0/M5.3/M5.4 spends are recorded. M6 figures scale from those assumptions (same chat/embed models, similar doc count). Re-verify embedding and chat pricing rows before each paid gate. No paid calls without owner approval of the relevant cap.

### Manual review load

| Item | Count (approx.) |
|---|---:|
| All question/reference pairs (clarity) | **40** |
| Deeper review (semantic, narrative, conflict, ambiguity) | **~20** of 40 |
| Final answers needing rubric (non-deterministic families × systems) | **~60–100** of 200 |
| Expansion pair reviews | **8–12** question pairs |

Deterministic set/numeric/status items should not require rubric scoring beyond spot checks.

---

## 8. Phased implementation plan

### M6.1 — Dataset and independent references

**Reuse:** `generate_world`, coverage, documentary generate/annotate, reconstruct (frozen E3), Stage B extract/construct/provenance, `provenance_consistency.py`, annotation schemas, `reference_graph` Q4–Q7.

**Minimum new:** m6 config/seeds; source + mapping dumps; `--world-root` plumbing; R-source Dataset projector; thin Q1–Q3/composition helpers as needed by the 40 questions; benchmark question/reference store; offline depth measurement → freeze `M6_BOM_DEPTH`.

**Artifacts:** `data/m6_world/**` as above; `reports/` topology + provenance + isolation; draft then frozen `reference/benchmark/`.

**Acceptance:** World frozen; sources + mappings + gold present; runtime/eval isolation verified; provenance checks pass; 40 questions + references owner-reviewed and frozen; depth policy recorded.

**Gates:** Approve seeds/paths/caps → Stage A → approve extract cap → Stage B → approve question/reference freeze.

**Risks:** Stage B path bugs writing into M5 root (mitigate with explicit `--world-root` tests); intended vs materialized novel facts differ (expected; document for R-graph diagnostics).

---

### M6.2 — RAG baselines and comparative execution

**Reuse:** embedding/vector stack; M5.4 generate/validate/render; C1/C2/C3 pipelines; capture/replay patterns from M5.3/M5.4 pilots.

**Minimum new:** A/B corpus builders; shared retriever config; text-hit assembly; M5 smoke script; held-out runner writing 200 outcomes under `artifacts/m6_2_run/` (or similar) with run IDs; wire `M6_BOM_DEPTH` into C1–C3.

**Artifacts:** frozen A/B index manifests + retrieval config; 200 outcome JSON captures (retrieval, context, raw generation, validation, final answer, usage); failures preserved.

**Acceptance:** Shared policy frozen after M5 smoke; one recorded outcome per question×system; no M5 DB mutation; configs hashed.

**Gates:** Approve baseline freeze → approve primary execution cap → run held-out.

**Risks:** Context inequivalence across unit sizes (disclose accounting); A corpus large but still single-stage; TtC live execution gate (`allow_live_generated_execution`) must be owner-enabled in test env only.

---

### M6.3 — Analysis, expansion experiment, closure

**Reuse:** Primary C3 captures; existing metrics patterns; provenance/citation inspection practices from M5.4.

**Minimum new:** Deterministic scorers + rubric sheet; paired success tables by family/RQ; seed-local assembly for expansion; closure report.

**Artifacts:** scored results; expansion local vs full comparison; `docs/m6_closure_report.md` (configs, costs, limitations, negative findings).

**Acceptance:** Design DoD §9 satisfied; expansion done or owner-documented exception; M7 unblocked.

**Gates:** Approve expansion subset (before seeing held-out outcomes — select in M6.1/early M6.2); approve expansion spend; approve closure.

**Risks:** Local condition definition drift (freeze before run); over-interpretation of n=40 (report as designed diagnostic study).

---

## 9. Owner decisions required before M6.1

1. **Approve** proposed seeds, `E` prefix, `data/m6_world/` root, and spend caps in §7 (or revise numbers).  
2. **Confirm** A/B freeze knobs (top-k=12, whole-doc narratives) after M5 smoke, or adjust within “small fixed policy.”  
3. **Confirm** expansion local definition (seed-local facts, no multi-hop computed answers) as the operational reading of design §7.  
4. **Authorize** TtC live read-only execution in the isolated test DB for held-out C2 runs.  
5. **Depth:** accept procedure “measure after Stage A, freeze `M6_BOM_DEPTH` ≤17”; escalate only if domain needs >17.

No other scope decisions are required to start M6.1 after approval of this plan.

---

## 10. Explicit non-goals (do not implement)

Second world; >40 questions; repeated runs; LLM judge; general reference/QA framework; iterative/agentic RAG; baseline bake-offs; new retrieval strategies; event resolution / ontology work; ablation suites; M7 sneak-ins.

---

## Stop

M6.0 deliverable complete. Do not begin M6.1 until the owner approves this plan (and the relevant first spend/seed gate).
