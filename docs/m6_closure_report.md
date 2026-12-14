# M6 Closure Report — Comparative Evaluation of Knowledge Construction and Graph Retrieval

**Status:** M6 scientific closure submitted for owner review. All required primary and expansion judgments are resolved.  
**Successor:** M7 — Semantic Ontologies. No M7 work is included here.  
**World freeze:** `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`  
**Benchmark freeze:** `ae895c445da1bcd5357b971057fd81a124ea5e6a14d31902fa7f681f6544b1fe`  
**Primary evaluation version:** `m6.3-evaluation-1.3.0`  
**Expansion evaluation version:** `m6.3-expansion-1.1.0`

This report is the public scientific record of M6. Intermediate design, construction, execution, and scoring records remain available as supplementary artifacts. Numerical results below are taken from the finalized evaluation artifacts listed in Section 10.

## 1. Research objectives and research questions

M6 asks when knowledge construction, graph retrieval, and explicit structural computation improve question answering over heterogeneous supply-chain information, and when the additional complexity is not justified. The study is diagnostic. It is not a production benchmark, a database-performance study, or an architecture-optimization exercise. Negative results are valid.

| ID | Research question | Main comparison |
|---|---|---|
| RQ1 | What benefits and information losses result from knowledge construction? | A vs. B |
| RQ2 | When does graph-based retrieval and structural computation improve QA over text retrieval of integrated knowledge? | B vs. C1, C2, C3, and the controlled expansion experiment |
| RQ3 | Which retrieval strategy is suitable for which information needs, and what are its principal failure modes and costs? | C1 vs. C2 vs. C3, with family-level analysis across all systems |

The design does not treat architectural complexity as inherently beneficial. Graph computation over constructed knowledge is also not evidence that a graph database engine is superior to other stores.

Experimental design: [`docs/m6_experimental_design.md`](m6_experimental_design.md).

## 2. Experimental world, observable sources, and reference semantics

M6 uses one independent synthetic world, generated with new seeds and stored under `data/m6_world/`. M5 remains the development world for limited baseline setup. The M6 world contains 40 suppliers, 60 facilities, 200 items, 40 customers, 350 orders, 40 incidents (22 structured risk incidents and 18 documentary-only incidents), and 110 documents. Observable structured inputs include 210 procurement sourcing rows in `data/m6_world/structured/observable_sources/procurement/sourcing.csv`. Those source rows are distinct from reconstructed relationships: structured reconstruction produced 208 base `PRODUCES` relationships after two entity-resolution quarantine records, and the combined graph contains 222 `PRODUCES` relationships after accepted documentary facts were added. The constructed graph materialized on the isolated test database contains 5533 nodes and 5957 relationships.

Runtime systems see only the frozen original sources, the product catalog, and the knowledge actually constructed from those sources. Evaluation-only references are stored separately under `data/m6_world/reference/benchmark/`.

Three reference states are used where meaningful:

| Reference | Meaning | Role |
|---|---|---|
| R-source | Information observable in the frozen original sources under explicit admissibility semantics | Primary end-to-end reference |
| R-graph | Information present in the constructed graph and provenance bundle | Construction versus retrieval diagnosis |
| R-world | Complete latent synthetic world | Optional observability diagnostic |

R-source is reconstructed independently of extraction, entity-resolution, and promotion outputs. Documentary and epistemic questions use independent document annotations and question-specific narrative requirements. Structural exposure is not treated as confirmed delay. Unknown attributes are not treated as zero. Absence of retrieved evidence is not treated as evidence of absence unless the question and reference support that conclusion.

The primary benchmark contains 40 questions: 8 lookup, 12 structural, 8 semantic, 6 evidence/epistemic, and 6 narrative/unanswerable. Questions were selected and reviewed before held-out answers were observed. Runtime inputs contain only question identifiers and question text.

## 3. Evaluated architectures

| ID | System | Knowledge | Retrieval and computation |
|---|---|---|---|
| A | Raw-source RAG | Original heterogeneous records, narrative documents, and catalog | Shared single-stage text retrieval and generation |
| B | Canonical-knowledge RAG | Constructed entities, facts, assertions, and provenance | Same retrieval policy as A |
| C1 | Structured GraphRAG | Constructed knowledge graph | Typed allowlisted retrieval operations |
| C2 | Text-to-Cypher | Constructed knowledge graph | Validated dynamic read-only queries |
| C3 | Semantic GraphRAG | Constructed graph and semantic index | Semantic retrieval, seed selection, epistemic filtering, and typed expansion |

A receives raw sources. B and C receive the actual constructed knowledge, including its errors and omissions. C1–C3 reuse the remediated M5 implementation. There is no automatic routing and no cross-strategy fallback. `M6_BOM_DEPTH = 10`. C2 communicates generator depth 10; the validator ceiling remains 17.

Frozen configurations:

- A/B: `artifacts/m6_2_run/config/ab_frozen_config.json`, SHA-256 `16d55516fca0d203b1fcd561f63ec089c54ee15285f11c930d485c0c3038884f`
- C systems: `artifacts/m6_2_run/config/c_systems_config.json`, SHA-256 `112614ddedc27c3680b8667f5d9d5bf151511f19450bd44d6f9e703a25c698a0`

A/B use `text-embedding-3-small`, exact cosine similarity, top-k 12, an exact-ID lexical boost, and a 3500-token context budget. All five systems use generation model `gpt-5.4-mini-2026-03-17` and `max_output_tokens = 2048`.

## 4. Experimental controls and known differences

All systems start from the same frozen original sources. The A versus B/C knowledge difference is intentional: A must integrate information from retrieved raw records, while B and C start from constructed knowledge.

B and C share constructed knowledge, but representation and retrieval coverage differ. Graph operations may compute over the full graph before context bounding. That is an intended architectural capability of the graph conditions, not a matched retrieval-unit comparison.

The controlled expansion experiment later compares full C3 against a seed-local condition. Seed-local assembly reuses the captured C3 interpretation, selection, seeds, and epistemic filtering, then supplies local entity cards, one-hop incident facts, evidence, and qualified non-accepted claims. It omits multi-hop expansion and global computed aggregates. Because seed-local assembly adds approved one-hop facts, it is not a strict subset of every full claim-retrieval context.

## 5. Final primary comparative results

Primary scoring uses only the delivered `final_answer_text`. Hidden computation that is omitted from the delivered answer is not credited. An explicit empty set is not an abstention. Appropriate abstention can be strict success for genuinely unanswerable questions. All 200 primary outcomes remain in the strict-success denominator.

Authoritative scores: `artifacts/m6_3_evaluation/final_1_3_0/deterministic_scores.json`  
Authoritative tables: `artifacts/m6_3_evaluation/final_1_3_0/comparative_tables.json`

| System | Strict success | Rate | Rubric mean | Unsupported | Generation failure | Incorrect abstention | Appropriate abstention |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 19/40 | 0.475 | 0.5125 | 0 | 0 | 9 | 2 |
| B | 17/40 | 0.425 | 0.4625 | 0 | 0 | 10 | 2 |
| C1 | 8/40 | 0.200 | 0.2125 | 28 | 0 | 1 | 0 |
| C2 | 17/40 | 0.425 | 0.4500 | 0 | 0 | 13 | 3 |
| C3 | 22/40 | 0.550 | 0.5875 | 0 | 1 | 8 | 2 |

These totals do not establish a universal architecture ranking. C3 has the highest strict-success total on this 40-question set. C1 has the lowest total, largely because 28 questions were outside the supported operation catalog. A and B remain competitive on lookup, evidence, and narrative questions. C2 matches B on overall strict success and is strongest on structural questions.

Delivered-status counts from primary execution are not correctness scores. C3 produced a non-abstaining status on 39 of 40 questions, yet only 22 of 40 answers were strict successes. High answer coverage in C3 is not evidence of supported correctness.

## 6. Per-family and paired comparisons

| Family | n | A | B | C1 | C2 | C3 |
|---|---:|---:|---:|---:|---:|---:|
| Lookup | 8 | 6 | 5 | 3 | 6 | 6 |
| Structural | 12 | 0 | 2 | 4 | 7 | 4 |
| Semantic | 8 | 4 | 3 | 0 | 2 | 5 |
| Evidence / epistemic | 6 | 4 | 4 | 0 | 0 | 4 |
| Narrative / unanswerable | 6 | 5 | 3 | 1 | 2 | 3 |

Paired strict-success counts, left wins / right wins / ties:

| Comparison | Result |
|---|---|
| A vs B | 4 / 2 / 34 |
| B vs C1 | 15 / 6 / 19 |
| B vs C2 | 10 / 10 / 20 |
| B vs C3 | 6 / 11 / 23 |
| C1 vs C2 | 2 / 11 / 27 |
| C1 vs C3 | 3 / 17 / 20 |
| C2 vs C3 | 8 / 13 / 19 |

Set-valued diagnostics are conditional on outcomes that produced a set metric. Unsupported operations remain in the strict-success denominator and are excluded from this diagnostic.

| System | Set-metric outcomes | Macro F1 | Exact matches |
|---|---:|---:|---:|
| A | 14 | 0.491 | 5 |
| B | 14 | 0.426 | 5 |
| C1 | 7 | 0.809 | 4 |
| C2 | 14 | 0.821 | 10 |
| C3 | 14 | 0.679 | 9 |

On structural questions, graph computation produced more complete sets than the RAG baselines, but delivered answers remained incomplete on several large sets. C2 is the strongest structural system on this benchmark. C3 leads the semantic family at 5/8. In the evidence/epistemic family, C3 ties A and B at 4/6. C3 also recovers several lookup cases that B failed.

## 7. Error attribution

Failures are attributed to the stage that most directly prevented a correct delivered answer. A single outcome can involve more than one contributing weakness; the cases below isolate the dominant one.

### Knowledge construction

**N03.** EDOC085 states an asserted, current-at-publication documentary production claim: “Starting this quarter, Marlowe Harrowgate Plant supplies gate valve, stainless type from its own production lines.” Extraction incorrectly classified that claim as planned/future. Construction then propagated the incorrect planned/conditional modality into the assertion representation. B and C3 faithfully repeated that constructed modality. The delivered answers were source-incorrect even where they remained faithful to the constructed context. Owner judgments record rubric 0.5 and strict success false for A, B, C2, and C3.

**N02.** A succeeded by quoting the original EDOC001 reassurance sentence. B abstained because the canonical assertion representation did not retain that narrative sentence. This is a construction-time information loss, not a retrieval miss of a unit that existed in the B corpus.

### Retrieval

**B/L08.** Helix Metals operating-facility facts exist in the frozen B corpus as `B:fact:FACT-ESUP-0011-EFAC-001101-OPERATES` and `B:fact:FACT-ESUP-0011-EFAC-001102-OPERATES`. B top-k retrieval returned other suppliers' `OPERATES` facts and no Helix operating-facility card. B abstained. A succeeded. The required knowledge was constructed and then not retrieved.

**E03.** A and B preserved the unknown documentary lead-time status. C2 failed to resolve EDOC025 and did not execute a successful query. C3 did not retrieve the relevant documentary production claim. The owner-approved reading is that missing retrieval of the claim is not a successful source-level finding that the attribute is unspecified.

### Computation

**S04.** R-source gold contains 65 items; R-graph contains 62. Every system failed strict success. A and B delivered small incomplete sets. C1 and C2 delivered 40 items each, with precision 0.975 and recall 0.600 against R-source. C3 delivered an incorrect empty-result abstention even though the question is answerable. Graph computation improved set quality relative to text retrieval and still did not deliver the complete required set.

**S09.** The frozen R-source produced set omitted two items that observable sources support. The independently justified overlay `artifacts/m6_3_evaluation/reference_overlays/M6Q-S09-R-source-erratum-v1.json` corrects the produced set to `{EITM-0036, EITM-0080, EITM-0092, EITM-0112}` and the pending intersection to `{EITM-0036}`. Scoring treats production and pending-intersection claims separately. After the overlay, C2 delivered both sets correctly and is a strict success. C3 delivered the corrected production set and did not claim the pending intersection, so it remains a strict failure with rubric 0.5. Original-reference sensitivity is preserved in the revised evaluation artifacts.

**S03.** Frozen primary scoring requires the per-item alternative-facility mapping. C1 and C2 delivered the correct union of alternative facilities and omitted the required mapping. Owner judgments assign rubric 0.5 and strict success false. The question wording can be read as requesting either the union or the mapping; the frozen primary rule uses the stricter mapping requirement.

### Generation

**L02.** The recorded Austin lead time is 29 days. A and B both answered 10. B retrieved the Austin fact with 29 and the Graz fact with 10. The generation step omitted or misused the retrieved Austin attribute. C2 and C3 succeeded.

### Validation and delivered-answer loss

**M08.** Full C3 raw generation identified the four gold documents. The preserved primary delivered answer also names EDOC078, EDOC010, EDOC082, and EDOC008 while distinguishing accepted support from related non-accepted claims, and the preserved primary score is a strict success. In the seed-local condition, raw generation again listed the four documents. Citation validation rejected that generation because it cited non-accepted claims as answer support, and the delivered fallback omitted the document identifiers. The task asks which documents discuss the claims, not which claims are accepted canonical facts. Treating references to non-accepted assertions as invalid can therefore discard a correct documentary answer. The validator was not changed.

## 8. Controlled graph expansion experiment

The expansion subset is the frozen ten-question set: M01, M02, M07, S01, S02, S06, S12, E05, L06, and M08. Full-condition answers are the reused primary C3 outcomes. Seed-local answers are separate single generations. No repeated runs were performed.

Final artifacts: `artifacts/m6_3_expansion/final/`  
Preserved preliminary review package: `artifacts/m6_3_expansion/pending_human_judgments.json`

### 8.1 Scoring and judgment corrections

**M07.** The frozen question asks which pending orders depend transitively on compact pump impeller `EITM-0080`. Gold is an empty order set. The full C3 delivered answer identifies EITM-0080 and states that the transitive dependency search found no pending orders. The preserved 1.2.0 scorer extracted the incidental item identifier and scored `incorrect_nonempty_set`. That score is not justified. The answer correctly states that the requested pending-order set is empty. Correction `m6.3-m07-order-set-v1` scores M07 as an order set. The original score is preserved in `artifacts/m6_3_evaluation/final/`. After the correction, full C3 is a strict success. A, B, C1, and C2 remain failures because they abstain or are unsupported. Seed-local M07 identifies the product and does not establish the empty pending-order result; owner judgment is rubric 0.5 and strict success false.

**S12 seed-local normalization.** The complete seed-local answer names EITM-0102 and explicitly excludes EITM-0062 from pending-order membership. Presence-based extraction had predicted `{EITM-0062, EITM-0102}`. The positive prediction is normalized to `{EITM-0102}`. Against gold `{EITM-0102, EITM-0108}`, precision is 1.0, recall is 0.5, F1 is 2/3, strict success is false, and rubric is 0.5. The captured answer is unchanged. No general exclusion parser was added.

Owner-approved expansion judgments:

| Review ID | Rubric | Strict success | Rationale |
|---|---:|---|---|
| HR-EXP-M07-01 | 0.5 | false | Identifies the product; does not establish the pending-order result |
| HR-EXP-E05-01 | 0.5 | false | Preserves the structured value and conflict recognition; omits the documentary value |
| HR-EXP-S06-01 | 0.5 | false | Correct but incomplete subset of transitive parents |
| HR-EXP-S12-01 | 0.5 | false | Recovers one of the two required products |
| HR-EXP-M08-01 | 0.0 | false | Delivered fallback does not identify the required documents |

### 8.2 Final paired outcomes

Accounting denominator: the original ten questions. All ten have captured matched answer outcomes.

| Pair class | Count |
|---|---:|
| Full succeeds, seed-local fails | 6 |
| Seed-local succeeds, full fails | 0 |
| Both succeed | 2 |
| Both fail | 2 |

Full-condition successes: M01, M07, S01, S02, S06, E05, L06, M08.  
Seed-local successes: M01, L06.

Preliminary paired counts were 5 / 0 / 2 / 3. The change to 6 / 0 / 2 / 2 is the M07 full-condition scoring correction.

### 8.3 Mechanism attribution

Observed end-to-end differences are not automatically evidence about an individual mechanism.

**S01, S02, and S06** are the clearest demonstrations of incremental structural computation.

- S01 seed-local context contained the incident-to-facility `AFFECTS` fact and no pending-order set. The full condition recovered the 23 exposed pending orders.
- S02 seed-local context contained the incident-to-facility fact and no customer set. The seed-local answer named the facility rather than customers. The full condition recovered the exposed customers and a supporting path.
- S06 seed-local context contained the direct `USED_IN` parents. The seed-local answer delivered EITM-0003, EITM-0007, and EITM-0132. The full condition recovered the complete 25-item transitive parent set.

**E05.** The documentary 16-day value was present in the seed-local context as the EDOC036 evidence quote `Lead time for this item: 16 days.` The seed-local answer preserved the structured 10-day value and recognized the conflict, then omitted 16. The full condition stated both values. Full C3 retrieval for this question was already local or one-hop. This is a generation omission of available documentary evidence, not a demonstrated multi-hop benefit.

**M08.** This is an end-to-end full-condition advantage caused by generation and validation differences. It is not direct evidence of multi-hop discovery. Seed-local raw generation listed the required documents; the delivered fallback did not. Full C3 delivered those identifiers.

**M02.** Both conditions selected Willow Basel Plant (`EFAC-001601`) instead of Helix Basel Campus (`EFAC-001101`). Full C3 used claim retrieval and did not execute typed expansion. The failure is a shared upstream identification error. Expansion did not amplify the error in this case.

**M01 and L06.** Local knowledge was sufficient. Both conditions succeeded.

**S12.** Full C3 delivered EITM-0106 and omitted the gold items EITM-0102 and EITM-0108. That is an incomplete or incorrect structural computation result. The seed-local diagnostic is separate: after exclusion normalization, seed-local recovered EITM-0102 and omitted EITM-0108.

**M07.** After the order-set correction, the full condition established the empty pending-order result. The seed-local condition identified the item and abstained on the order set.

### 8.4 What the experiment does and does not measure

All ten questions have matched captured answers. Extended structural computation actually differs on S01, S02, S06, S12, and M07. Full retrieval is already local for M01, E05, and L06. M02 executes no typed expansion. M08 has no positive canonical seed after epistemic filtering. E05 and M08 differences arise from generation and validation.

The experiment measures the incremental performance of the full retrieval and computation condition as implemented. It does not isolate a pure causal effect of graph traversal. The ten-question subset was deliberately selected and is not a sample from a general question population.

## 9. Cost and latency

Confirmed estimated spend, from local ledgers:

| Stage | Paid requests | Estimated USD | Uncertain events |
|---|---:|---:|---:|
| M6.2 corpus embeddings | 6 | 0.010271 | 0 |
| M6.2 primary execution | 413 | 0.954992 | 0 |
| M6.2 combined confirmed | 419 | 0.965263 | 0 |
| M6.3 expansion seed-local generation | 10 | 0.053146 | 0 |

M6.2 development-baseline spend of USD 0.059665 is separate. Historical uncertain extraction-spend exposure is also separate: the first sandboxed full-extract attempt recorded an uncertain ledger of about USD 2.49; the authorized extract spend is USD 0.846762. Closure evaluation made no paid calls.

Captured primary end-to-end latency means (ms): A 2499.9, B 1983.3, C1 1908.2, C2 3283.2, C3 4770.1. Latency is the captured primary-run value. Questions were not re-executed to normalize cache state. B query embeddings were cache hits of identical A question texts.

C1 is inexpensive when selection fails early. C3 is the most expensive and slowest online condition because it pays interpretation, relevance, query embeddings, expansion, and generation.

## 10. Evaluation methodology, corrections, and limitations

Primary scoring is deterministic where the delivered text supports a rule, and owner-reviewed otherwise. There is no LLM judge. Semantic judgments are single-reviewer and assistant-supported.

Scoring history:

| Version | Location | Role |
|---|---|---|
| Preliminary | `artifacts/m6_3_evaluation/` | Preserved first deterministic scores |
| Revised | `artifacts/m6_3_evaluation/revised/` | Preserved intermediate corrections |
| Final 1.2.0 | `artifacts/m6_3_evaluation/final/` | Preserved primary scores before the M07 correction |
| Final 1.3.0 | `artifacts/m6_3_evaluation/final_1_3_0/` | Current primary scores |

Documented corrections include the S09 reference overlay, E05 attribution, E02 schema-unavailability, E03 known-unknown grounding, and the M07 order-set correction. The broader primary scoring audit was not reopened.

After the M07 order-set correction, an abstaining response can receive empty-set F1 = 1.0 while still failing strict task success. A, B, and C2 abstained on M07 without establishing the empty pending-order result; their set diagnostic can match the empty gold set even though strict success remains false. Set F1 is therefore not a substitute for the strict-success criterion.

Limitations that remain:

- The evaluation world is synthetic, and the questions were deliberately selected.
- Each primary question-system pair has one captured run.
- Semantic judgments are single-reviewer and assistant-supported.
- Deterministic scoring is heuristic and includes the documented corrections.
- S09 uses a versioned evaluation overlay; original-reference sensitivity is preserved.
- S03 remains sensitive to whether the question is read as a union or a per-item mapping.
- Set-F1 denominators are conditional.
- C1 has incomplete operation coverage: 28 of 40 questions were unsupported.
- High C3 answer coverage does not imply supported correctness.
- Generation variability is not independently estimated.
- M6.2 used a writable Community database user. A write probe was allowed and rolled back; execution then used driver read access, Cypher validation, and EXPLAIN checks. This is a server-side read-only protocol deviation. Retrospective integrity found no leftover probe nodes and an unchanged 5533 / 5957 graph.
- Historical uncertain extraction-spend exposure is recorded separately from confirmed estimated spend.
- Frozen C configuration still contains historical absolute runtime paths because those paths participate in the configuration hash.
- The frozen archive README at `data/m6_world/archives/l2_extraction/README.md` describes the M5.0 archive. That protected file was not modified.
- Seed-local answers are single generations, and full answers are reused primary outcomes.
- The expansion subset is not extrapolated to a general question population.

No remediation of these limitations is part of M6 closure.

## 11. Scientific conclusions and future directions

On this diagnostic benchmark, knowledge construction helped some identity and lookup tasks and also lost narrative detail that raw documents retained. Text retrieval of constructed knowledge did not automatically outperform raw-source RAG. A scored 19/40 and B scored 17/40. The A-versus-B contrast includes both construction gains, construction losses, and retrieval failures after construction, as L08 and N02 show.

Graph computation helped when the information need required multi-hop structure that text retrieval did not deliver. C2 was the strongest structural system, at 7/12. C3 recovered several mixed semantic-structural cases and, after the M07 correction, reached 22/40 overall. Those gains are specific. C1's allowlisted catalog left most questions unsupported. C2 abstained often. C3 frequently answered without being correct. S04 shows that even when graph computation produces a high-precision partial set, the delivered answer can still fail the completeness requirement.

The expansion experiment supports a narrower claim than “graph traversal improves QA.” On the selected subset, full C3 succeeded on six questions that seed-local C3 failed. Three of those differences, S01, S02, and S06, are explained by structural results that were unavailable locally and recovered by the full condition. M07 is an additional benefit associated with structural computation: the full condition established the correct empty pending-order set, while the seed-local condition identified the product and abstained. E05 and M08 show that generation and validation can create end-to-end differences when local evidence is already present. M01 and L06 show that local knowledge can be sufficient. M02 shows that a shared identification error can dominate both conditions.

The appropriate reading is conditional: constructed graph knowledge and structural computation are useful for some information needs, costly for others, and insufficient by themselves when construction, retrieval, generation, or validation fails. The results do not rank architectures universally, and they do not establish graph-database-engine superiority.

Proposed future work, separate from these findings, includes bounded semantic-ontology exploration in M7. M6 does not implement that work.

**Current-status note.** A complementary offline semantic layer was implemented after this comparative evaluation. That later work does not change the M6 findings, scores, or experimental controls recorded here. Ontology-guided construction remains unimplemented.

## Artifact index

| Record | Path |
|---|---|
| Experimental design | `docs/m6_experimental_design.md` |
| Primary execution | `docs/m6_2_comparative_execution_report.md` |
| Final primary scores | `artifacts/m6_3_evaluation/final_1_3_0/` |
| Preserved 1.2.0 primary scores | `artifacts/m6_3_evaluation/final/` |
| M07 correction trace | `artifacts/m6_3_evaluation/final_1_3_0/m07_scoring_correction.json` |
| S09 overlay | `artifacts/m6_3_evaluation/reference_overlays/M6Q-S09-R-source-erratum-v1.json` |
| Expansion final evaluation | `artifacts/m6_3_expansion/final/` |
| Expansion approved judgments | `artifacts/m6_3_expansion/final/approved_rubric_judgments.json` |
| S12 normalization delta | `artifacts/m6_3_expansion/final/s12_normalization_delta.json` |
| Captured primary outcomes | `artifacts/m6_2_run/outcomes/` |
| Captured seed-local outcomes | `artifacts/m6_3_expansion/seed_local_outcomes/` |
