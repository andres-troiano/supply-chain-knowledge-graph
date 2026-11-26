# M6 — Comparative Evaluation: Experimental Design

**Status:** Owner-approved scope; proposed execution protocol, subject to a narrow implementation feasibility check.  
**Predecessor:** M5 functional architecture and integrity remediation complete.  
**Successor:** M7 — Semantic Ontologies.

## 1. Objective and scope

Evaluate when knowledge construction, graph-based retrieval, and explicit structural computation improve question answering over heterogeneous supply-chain information, and when their additional complexity is not justified.

M6 is a small, diagnostic comparative study, not a production benchmark, a database performance study, or an effort to optimize all systems. Negative results are valid outcomes. No minimum accuracy is required for milestone completion.

### Research questions

| ID | Research question | Main comparison |
|---|---|---|
| RQ1 | What benefits and information losses result from knowledge construction? | A vs. B |
| RQ2 | When does graph-based retrieval and structural computation improve QA over text retrieval of integrated knowledge? | B vs. C1, C2, C3; controlled expansion experiment |
| RQ3 | Which retrieval strategy is suitable for which information needs, and what are its principal failure modes and costs? | C1 vs. C2 vs. C3; family-level analysis across all systems |

Qualitative hypotheses: integrated knowledge should help with identity resolution and direct factual lookup but may lose narrative detail; structural computation should help with multi-hop and aggregation tasks; dynamic queries may help with composition; semantic retrieval may help with indirect entity identification. These hypotheses may be refuted. The evaluation does not establish superiority of graph databases over relational databases, nor universal superiority of GraphRAG over RAG.

## 2. Systems under evaluation

| ID | System | Knowledge representation | Retrieval and computation |
|---|---|---|---|
| A | Raw-source RAG | Original heterogeneous records, narrative documents, shared product catalog | Single-stage text retrieval; LLM derives answer |
| B | Canonical-knowledge RAG | Actual constructed entities, facts, attributes, assertions, and provenance | Same text retrieval policy as A; LLM derives answer |
| C1 | Structured GraphRAG | Constructed knowledge graph | Existing typed, allowlisted retrieval operations |
| C2 | Text-to-Cypher | Constructed knowledge graph | Existing validated dynamic read-only queries |
| C3 | Semantic GraphRAG | Constructed knowledge graph and semantic index | Existing semantic retrieval, seed selection, epistemic filtering, and typed expansion |

The three graph strategies reuse the remediated M5 implementation. Strategy selection is explicit; no automatic routing or cross-strategy fallback is introduced. Existing semantic index coverage and query-language restrictions remain part of the evaluated architecture and must be disclosed.

### 2.1 Conventional RAG baselines

Implement one shared, competent, single-stage retrieval pipeline with two corpus builders. Reuse the existing embedding model and exact cosine similarity where feasible. Select a small, fixed retrieval policy on M5 development data. A simple shared lexical mechanism for exact identifiers is permitted if necessary and frozen before held-out execution; no reranker, iterative retrieval, agentic planning, or extensive parameter search.

**A — Raw-source corpus.** Textualize each original structured record with deterministic templates preserving its source fields, identifiers, units, and missing values. Include narrative documents (whole documents or simple bounded chunks) and the product catalog. Do not supply oracle mappings, reconstructed records, extracted assertions, promotion outputs, canonical joins, or precomputed graph results. Any entity integration necessary to answer a question must arise from the available retrieved information.

**B — Canonical corpus.** Deterministically verbalize actual construction outputs, not gold annotations. Use entity cards (identity, names, aliases, attributes), fact cards (canonical relationship, endpoints, attributes and available support), and assertion cards (claims, qualifiers, dispositions, evidence and conflicts). Include non-accepted assertions and alternate values with explicit epistemic status. Preserve references to underlying sources and available evidence spans; distinguish provenance-only anchors from positive canonical relationships. Do not add multi-hop summaries, precomputed query answers, hidden reference facts, or full raw narrative documents not represented in constructed knowledge. The shared catalog is available explicitly. Record any representation omissions; do not silently claim exact information equivalence where it does not hold.

### 2.2 Comparison controls

- **Source parity:** all systems start from the same frozen original sources, including the runtime-visible product catalog. A receives raw sources; B/C receive the actual knowledge constructed from those sources. This difference is intentional.
- **Knowledge parity:** B and C use the same actual constructed knowledge, including errors and incompleteness. Representation and retrieval coverage may differ; document these differences.
- **Context budget:** use comparable generator input budgets and consistent accounting. Do not equate top-k across differently sized retrieval units. Graph operations may compute over the full graph before context bounding; this is an intended architectural capability.
- **Generation:** use the same answer model and equivalent semantic requirements for grounding, uncertainty and requested answer scope. Adapt interfaces minimally if A/B cannot use the existing computed-answer contract. Preserve existing graph validation and deterministic rendering behavior; do not introduce artificial computed answers for A/B.
- **Traversal:** define a common explicit M6 BOM depth policy for C1–C3, sufficient for the generated domain and compatible with validated resource bounds. Derive it from generator guarantees or verified topology, not from held-out QA outcomes. If a common complete bound is infeasible, disclose the differences and measure against complete reference reachability. Do not change historical M5 defaults or artifacts.
- Freeze corpus templates, retrieval settings, model/prompt versions, budgets, and runtime configurations before held-out system execution. A vs. B and B vs. C are architecture-level contrasts, not perfectly isolated causal effects.

## 3. Evaluation dataset

Use **one new independent synthetic world**, generated with new seeds and a separate root. Reuse the existing generator and frozen construction configurations; do not reuse M5 extraction archives for different documents. M5 is the development world for limited baseline setup and smoke checks only.

Persist the exact coverage-filtered heterogeneous source records and original documents, product catalog, manifests, and generator configuration. Preserve independently generated identity mappings and document gold annotations in evaluation-only storage. Construct the graph using the actual frozen pipeline, then materialize in the authorized isolated test environment and run existing provenance consistency checks. Do not populate runtime with oracle facts.

### 3.1 Question inventory

Target and cap the primary benchmark at **40 questions**, evaluated by all five systems (200 question-system evaluations). The following allocation is the default; minor redistribution is allowed before freeze if reference feasibility requires it, without increasing the total or dropping an entire family.

| Family | Questions | Coverage |
|---|---:|---|
| Lookup | 8 | Entity identity, attributes, direct relationships |
| Structural | 12 | Multi-hop, aggregation, comparison, composition |
| Semantic | 8 | Indirect identification, paraphrases, mixed semantic–structural queries |
| Evidence and epistemic | 6 | Source support, alternative claims, unknown values, conflicts |
| Narrative and unanswerable | 6 | Original document details, ambiguity, insufficient knowledge |
| **Total** | **40** | |

Combine capability-driven questions with information-need-driven questions. Include tasks outside the structured operation catalog, tasks where raw text may be preferable, and tasks for which abstention is appropriate. Favor distinct information needs over many paraphrases. Record only useful metadata: family, answer type, identification difficulty, relevant structural characteristics, answerability, and related-question group where applicable. No factorial design or separate sub-benchmark per dimension.

Question text and reference specification must agree. Select and review questions before observing held-out system answers. Do not provide family labels, expected operation, oracle seeds, answer type metadata, or reference answers to runtime as privileged hints.

## 4. Reference knowledge and independent answers

Use three conceptual reference states, only where meaningful for a given question. Do not build a universal reference QA or knowledge construction framework.

| Reference | Meaning | Role |
|---|---|---|
| R-source | Information observable in the frozen original sources, with explicit admissibility semantics | Primary end-to-end reference |
| R-graph | Information actually present in the constructed graph and provenance bundle | Diagnose construction vs. retrieval errors |
| R-world | Complete latent synthetic world | Optional observability diagnostic |

### 4.1 Reference construction

For structural questions, prefer independent reconstruction of observable facts from original records using admissible generator identity mappings, plus independently annotated documentary facts under explicit reference semantics. Reuse coverage projections as cross-checks or where their equivalence to observable information is established. Do not copy withheld attributes from the reference world. Do not use actual extraction, entity resolution, promotion decisions, or constructed outputs as R-source gold.

For documentary and epistemic questions, use existing independent `DocumentEvaluationBundle` annotations, source IDs, and evidence spans. Verify the semantic correspondence of relevant templates and individual cases; literal span alignment alone does not establish entailment. Use small question-specific annotations for narrative details not represented in existing schemas. No full corpus reannotation or new general annotation framework.

For R-graph, compute from frozen constructed CSVs and the provenance bundle, independently of production retrieval. Reuse `evaluation/reference_graph.py` for Q4–Q7. Add thin reference operations for Q1–Q3 and selected compositions only as required by the 40 questions. Use complete reachability rather than silently inheriting depth 10. Cross-check representative cases manually or using the existing SQLite baseline where applicable. No general natural-language reference planner.

### 4.2 Epistemic and identity semantics

- Distinguish a claim expressed by a source from a fact admissible for structural computation. Conditional, negative, historical, rejected, and alternate claims are not automatically positive canonical edges.
- Define reference admissibility independently of the actual pipeline decisions. Preserve legitimate conflict and uncertainty; do not equate a procurement value with unknowable actual reality unless the question explicitly asks for the recorded or policy-defined value.
- Structural exposure does not establish actual disruption or delivery delay. Alternative producers do not establish available capacity. Single sourcing refers to known producers. Unknown is not zero, and absence of evidence is not evidence of absence.
- An underlying synthetic identity is not necessarily observable. Do not force resolution of genuinely ambiguous mentions or merge documentary events solely because of hidden cross-document group identifiers. Avoid questions whose reference cannot be established without privileged information, or explicitly expect ambiguity/partial knowledge.
- Product catalog information is a legitimate shared source. Semantic relevance judgments must be independent of the retrieval model; prefer bounded, verifiable relevance criteria and manual checks for paraphrases or discovery. Do not require exhaustive open-ended relevance annotation.

### 4.3 Reference artifacts

Each question has an ID, natural-language text, a private reference specification, applicable reference answer(s), required qualifications, relevant evidence where needed, and review status. Structured answers use IDs, sets, values, or explicit epistemic statuses; narrative answers use a small set of required propositions and evidence. References may specify acceptable variants.

Keep runtime data, question-only execution inputs, and evaluation-only references physically separate. References are reviewed and frozen before held-out execution. The owner reviews all question/reference pairs for clarity and performs deeper review of narrative, semantic, ambiguous and conflicting cases. Correct genuine reference defects transparently, consistently across all systems, with versioned changes; do not remove questions merely because systems fail.

## 5. Evaluation protocol and metrics

### 5.1 Common end-to-end evaluation

Evaluate the actual final answer delivered by each system against R-source. Use a minimal shared evaluation representation (entity IDs, sets, scalar values, status, and text as applicable). Reuse existing structured outputs or deterministic normalization when they faithfully represent the final answer; otherwise review manually. Do not give credit for internal computed results omitted from the final answer, nor fill in missing information from the reference.

| Metric | Rule |
|---|---|
| Strict task success (primary) | Binary per question: correct and sufficiently complete, with required epistemic qualifications and no material unsupported/incorrect claims. Appropriate abstention counts as success for genuinely unanswerable questions. |
| Entity-set quality | Exact match, precision, recall, F1 over normalized distinct IDs; report macro F1 for applicable questions. Micro F1 is optional if straightforward. |
| Numeric / attribute correctness | Compare values, units and applicable known/unknown status; absolute error where useful. |
| Abstention | Report appropriate abstentions and abstentions on answerable questions separately; distinguish unsupported answers and execution failures. |
| Cost and latency | Record paid calls, available token usage, cost, and live end-to-end latency; separate preparation, online execution and evaluation costs. |

An explicitly returned empty set is not an abstention. For an expected and predicted empty set, exact match and set F1 are 1; if only one set is empty, F1 is 0. Undefined precision/recall are reported as not applicable with counts. Do not drop failed executions or unsupported operations from the strict task success denominator. Partial responses may receive diagnostic credit but not strict success. A justified partial answer to a partially answerable question can count as strict success if it communicates all required known information and its limits.

### 5.2 Manual evaluation

No automated LLM-as-a-judge or judge calibration in M6. Use deterministic scoring where possible and a simple owner-reviewed rubric otherwise:

| Score | Meaning |
|---:|---|
| 1 | Correct and sufficiently complete |
| 0.5 | Partially correct, but incomplete or with a material error |
| 0 | Incorrect, unsupported, or fails to resolve the task |

Record material unsupported claims, appropriate abstention, and brief reasons separately. Apply the same rubric to all architectures. Use the 1/0.5/0 scores only as partial-quality diagnostics; strict task success remains binary (only fully successful answers score 1). Where feasible, present answers without system labels for review. A single reviewer is a limitation; do not claim inter-annotator reliability. Do not silently use LLM judgments as human labels.

### 5.3 Focused component diagnostics

Reuse existing runtime artifacts rather than introduce general evaluators. For applicable questions, compare graph computed results against R-graph and R-source; inspect operation/seed selection and expansion errors. Distinguish knowledge construction errors, interpretation/retrieval errors, context limitations, generation errors and validator/fallback effects where the evidence supports attribution. A correct answer with unsupported grounding is not automatically a successful grounded answer.

Reuse existing citation validity checks. Inspect citation entailment, epistemic role, original source support, and faithfulness manually for selected cases, especially evidence/epistemic questions and representative failures. Distinguish computational traceability from source provenance. Do not claim exhaustive claim-level or citation-recall evaluation. Preserve raw generation and final rendering separately.

## 6. Reporting and uncertainty

Report strict task success for each architecture overall and by the five families, including numerators and denominators. Use the same questions for all systems. Report paired differences in success rates and counts of questions won, lost, and tied for the three research questions; summarize type-specific metrics on their applicable subsets and identify those denominators. Provide a focused qualitative analysis of representative successes and failures, including cases unfavorable to GraphRAG.

Statistical analysis is primarily descriptive. Paired bootstrap intervals are optional only if straightforward; preserve related-question groups and explain that intervals are conditional on the single world and deliberately designed question set. No formal power target, mandatory hypothesis testing, multiple-testing machinery, repeated runs, or claims of statistical equivalence. Forty questions are a scope choice, not a powered sample size. Family results are small-sample diagnostics. One synthetic world and one run per question/system limit generalization and assessment of stochastic variability.

For efficiency, record live latency separately from replay/cache timings; do not compare cached and live executions as equivalent. Report preparation cost for the respective pipelines, shared costs without double-counting, and online cost per attempted question. Evaluation overhead is separate. Record provider/model identifiers and usage where available.

## 7. One mandatory controlled experiment — Graph expansion

Select **8–12 questions from the primary benchmark**, before observing held-out outcomes, for which semantic identification and structural retrieval are relevant. Use C3's captured interpretation, candidates and selected admissible seeds as the common starting point.

| Condition | Input to answer generation |
|---|---|
| Local / no extended expansion | Same selected seeds, corresponding assertions and a bounded deterministic representation of their direct local facts; no additional multi-hop expansion or global computed answer |
| Full expansion | Existing typed graph expansion and structural computation over the same seeds and constructed graph |

Use the same answer model, equivalent grounding requirements and comparable context budgets. Define local scope and ordering before execution; do not consult gold answers to choose local facts. Preserve epistemic filtering in both conditions. Reuse the primary C3 captures and answer when the conditions match exactly; record any necessary differences. Do not redesign the semantic index or general QA pipeline to perform the experiment.

Compare strict task success and applicable answer-set quality; inspect whether extra reachability helps or amplifies erroneous seeds. Report the intervention as the contribution of **extended graph retrieval plus structural computation beyond a seed-local context**, not as a pure traversal-only effect. The local condition is intentionally not identical to the separate B baseline. No third treatment separating retrieval from computation is required.

If the existing interface makes the proposed comparison infeasible without significant refactoring, stop and request an explicit owner scope decision rather than expanding the architecture. Oracle seeds may be used as a small offline diagnostic only when the existing code supports it directly, with correct operation and independently established admissible seed identities; no new paid generation or dedicated framework is required. This diagnostic is not a completion criterion.

## 8. Execution plan and gates

| Phase | Deliverable and gate |
|---|---|
| M6.0 — Protocol | Confirm narrow feasibility, freeze scope and decision rules. Resolve concrete seeds, output paths, runtime depth, baseline settings, answer adaptation, and explicit API spend caps before relevant execution. No new architecture. |
| M6.1 — Dataset and references | Generate one separate world; persist original sources, reference artifacts and actual construction outputs; validate isolation and provenance; prepare and owner-review 40 questions and independent references. Freeze benchmark before held-out QA runs. |
| M6.2 — Baselines and comparative execution | Implement shared A/B retrieval and corpus builders; perform limited development checks on M5; freeze configurations; execute all five systems on the same 40 held-out questions. Preserve failures and full captures. |
| M6.3 — Analysis and closure | Score final answers, compute descriptive paired results, perform the single expansion experiment, analyze main error mechanisms, write reproducible closure report. Then proceed to M7. |

Development tuning and configuration freeze must precede held-out QA execution. The held-out question/reference files are not used for prompt examples or tuning; question construction and review may use source and reference data, not system answer quality. Actual construction outputs may be inspected for diagnostic reference creation, but must not determine which questions are selected to favor a system.

### Reproducibility and operational constraints

Preserve world/config hashes, runtime inputs, reference versions, retrieved candidates/seeds where applicable, complete retrieval results, bounded contexts, raw generation, validation, final answers, metrics, and manual judgments. Reuse M5 integrity fixes: assembly must not mutate retrieval inputs; distinguish historical replay from complete-input pipeline replay. Use explicit run IDs and separate outputs; avoid overwriting frozen artifacts. No destructive operations on the development database. Use authorized test environments and read-only dynamic queries. No paid calls without separately approved budgets. Cursor must not stage, commit, push, pull, or perform branch operations.

Execution errors and invalid outputs remain part of the recorded results. Infrastructure defects that invalidate the experiment require an owner decision, documented minimal correction, and separately versioned affected reruns; no silent replacement of historical results. Performance limitations are measured, not repaired using held-out results.

## 9. Scope guardrails and definition of done

**Explicitly out of scope:** a second evaluation world; increasing the 40-question cap; repeated runs; automated LLM judge; general-purpose reference or evaluation frameworks; iterative/agentic RAG; Text-to-SQL; comparative database scalability; new graph retrieval strategies; expanded ontology or event resolution; extensive baseline tuning; provenance, epistemic filtering, lexical/semantic, or deterministic-rendering ablation suites. These are future-work ideas, not deferred M6 deliverables.

M6 is complete when all of the following hold:

- One independent world, original sources, applicable independent references and the 40-question benchmark are reviewed and frozen.
- Two conventional RAG baselines are operational with shared retrieval policy; all five systems have one recorded primary outcome per question (200 outcomes, including failures or abstentions).
- Comparable final-answer correctness, applicable partial-quality metrics, cost and latency results are available, with focused construction/retrieval/generation error analysis.
- The controlled graph-expansion experiment is completed on the preselected subset, with its limitations documented (or an explicit owner-approved scope exception if infeasible).
- A reproducible technical report records configuration, artifacts, results, assumptions, limitations and conclusions, including negative findings.

Do not add work merely because a result is disappointing, a new research question appears, or a more sophisticated evaluator is possible. Any expansion requires an explicit owner decision and a concrete reason why the existing scope cannot answer a central research question. M7 does not depend on any optional extension of M6.
