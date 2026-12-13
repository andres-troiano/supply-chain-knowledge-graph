# M6.2 Baseline Readiness Report

**Status:** M6.1 closed. A/B conventional RAG baselines implemented and smoke-checked on M5 only. **Primary M6 comparative execution has not started.**  
**World freeze (unchanged):** `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`  
**Benchmark freeze:** `data/m6_world/reference/benchmark/BENCHMARK_FREEZE.json` (`status=frozen`, 40 questions, `M6_BOM_DEPTH=10`)  
**Authority:** `docs/m6_experimental_design.md`, `docs/m6_0_execution_plan.md`, M6.1 review/delta/closure.

## Verdict

Approved benchmark is frozen separately from the constructed world. Shared A/B retrieval and generation work. M5 source regeneration matched frozen coverage counts and reconstructed graph parity. Development spend **USD 0.059665** of the authorized **USD 1.00**. No paid M6 embeddings and no held-out M6 questions were run.

---

## 1. M6.1 closure

| Item | Location |
|---|---|
| Closure note | `docs/m6_1_closure_report.md` |
| Benchmark freeze | `reference/benchmark/BENCHMARK_FREEZE.json` |
| Preserved draft + corrections | `draft_question_preselection.json`, `corrections_changelog.json` |
| Expansion subset | Approved 10 IDs unchanged |

Expansion experiment: keep the ten questions. If a later run cannot apply a supported Semantic GraphRAG operation, record **non-applicability**; do not add operations or oracle interpretations.

M5 and M6 world integrity file hashes vs manifests: **0 mismatches**. World FREEZE aggregates unchanged.

---

## 2. Baseline implementation

| Piece | Path |
|---|---|
| Shared config | `src/supply_chain_kg/baselines/config.py` |
| A corpus | `baselines/corpus_a.py` — one structured record / document / catalog entry |
| B corpus | `baselines/corpus_b.py` — entity, accepted fact, assertion cards + catalog |
| Shared retrieve / assemble / generate | `retrieve.py`, `assemble.py`, `generate.py`, `pipeline.py` |
| Common outcome | `outcome.py` (`m6.2-outcome-1.0.0`) |
| M5 development runner | `baselines/m5_dev.py` |

A does not join sources, apply ER, or include constructed facts. B uses actual combined graph + provenance, including non-accepted assertions with explicit disposition/epistemic status. B does not ingest independent references or whole original documents.

Smoke justified enabling **exact-ID lexical boost** for both systems: questions often name IDs, and cosine-only ranking is not guaranteed to surface the matching unit. The same policy is applied to A and B.

---

## 3. M5 source regeneration

Historical M5 build did not persist heterogeneous CSVs. Sources were regenerated with frozen M5 seeds into:

`artifacts/m6_2_m5_dev/observable_sources/`

| Check | Result |
|---|---|
| Coverage manifest parity | Pass |
| Observable count parity vs `structured/observable_source_counts.json` | Pass |
| Frozen E3 reconstruction vs `structured/reconstructed_dataset` | Pass |
| Frozen M5 tree mutation | None |

Correspondence report: `artifacts/m6_2_m5_dev/source_regeneration_report.json`.

---

## 4. Development corpora and smoke

| Corpus | Units | Types |
|---|---:|---|
| A | 2514 | structured 2204, documents 110, catalog 200 |
| B | 2690 | entities 731, facts 1620, assertions 139, catalog 200 |

Smoke: 6 development questions × A/B = 12 runs. Purpose was implementation verification, not accuracy.

Observed:

- Context budget 3500 tokens held on all 12 runs.
- `computed_results` empty on all 12 runs; no count injection.
- Raw generation stored separately from `final_answer_text`.
- A retrieved narrative GDOC001 for document questions; B, by design, has assertion cards rather than full documents, and some GDOC001 questions abstained or qualified when the document id was not in the retrieved cards.
- A SMOKE-01 returned supplier **id** rather than legal name — a generation/retrieval finding, not a smoke failure.
- SMOKE-06 asked about the first ERP facility while GDOC001 describes a different plant; both systems abstained. Smoke question binding is imperfect; generation compatibility still held.

Artifacts: `artifacts/m6_2_m5_dev/smoke/`.

---

## 5. Spend

Dedicated ledger: `extraction_output/m6_2_baseline_usage_ledger.json`

| Metric | Value |
|---|---:|
| Paid requests | 26 |
| Estimated spend | **USD 0.059665** |
| Uncertain events | 0 |
| Cap | USD 1.00 |

M6 extraction ledger unchanged (110 paid / USD 0.846762). Embeddings used `text-embedding-3-small` @ 1536. Generation used `gpt-5.4-mini-2026-03-17`. Systematic connection failures would have stopped the batch; none occurred.

---

## 6. Proposed frozen A/B configuration (pending owner approval)

| Knob | Proposed freeze |
|---|---|
| Embedding | `text-embedding-3-small`, 1536 |
| Similarity | Exact cosine |
| Top-k | 12 |
| Unit policy | One record/card/document/catalog entry |
| Documents | Whole document |
| Lexical boost | Exact-ID boost **on** for A and B |
| Context budget | 3500 estimated tokens (`chars_div_4`) |
| Generation model | `gpt-5.4-mini-2026-03-17` |
| Prompt | `m6.2-rag-answer-v1` (no computed-result echo) |
| Graph fallback | Forbidden |

No parameter sweep.

---

## 7. Comparative execution plan (not run)

Five systems for later held-out M6:

| System | Runtime inputs | Notes |
|---|---|---|
| A Raw-source RAG | Observable sources + documents + catalog | Same retriever/generator as B |
| B Canonical RAG | Combined graph + provenance cards + catalog | Same retriever/generator as A |
| C1 Structured GraphRAG | Frozen M5.1 operations | Explicit `max_bom_depth=M6_BOM_DEPTH=10` |
| C2 Text-to-Cypher | Read-only Neo4j; validator ceiling 17 | `require_explain_readonly`; no writes |
| C3 Semantic GraphRAG | Semantic seeds + expansion ops | Same M6 depth; no oracle seeds |

Comparable accounting: all systems record question id, system id, retrieved context size with `chars_div_4`, raw generation, final text/status, cost, latency. A/B must not receive benchmark references, oracle seeds, or answer types.

Primary A/B cost estimate for 40 M6 questions:

- Corpus embeddings (similar size to M5): **~$0.01**
- Query embeddings + 80 generations: **~$0.30–0.45**
- Recommended A/B primary cap after owner approval: keep a separate ledger; do not mix with M6.2 development ledger without recording both.

C1–C3 paid costs remain as previously estimated in the execution plan and require separate authorization.

M6 Neo4j target for later C systems: isolated test instance; no destructive ops in this step.

---

## 8. Tests

| Suite | Result |
|---|---|
| Full `tests/unit` | **429 passed** |
| Baseline + M6 unit subset during development | Passed |

---

## 9. Limitations

- Lexical ID regex is pattern-based; unusual source IDs may not boost.
- Token estimator is `chars_div_4`, not a provider tokenizer.
- B omits complete documents by design; document-id questions may need assertion cards that mention the same event.
- Smoke questions are M5 development probes, not the frozen M6 benchmark.
- A/B configuration is **proposed**, not owner-frozen, until this report is accepted.

## Stop

Awaiting owner review of baseline readiness. Do not embed M6 corpora or run held-out M6 questions until authorized.
