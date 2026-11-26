# M5.4b Pilot Proposal — Real-Model QA

**Status:** Authorized and **executed**. Results: [`m5_4_closure_report.md`](m5_4_closure_report.md) · Artifacts: `artifacts/m5_4_pilot/`.  
Historical note: this document was the pre-authorization proposal; ceilings below were the binding plan.

## Goal

Assess shared grounded answer generation (and bounded end-to-end NL paths) over frozen M5.0 retrieval artifacts and the three explicit strategies — without turning the pilot into formal M6 comparative evaluation or prompt-tuning.

## Recommended configuration

| Field | Proposal |
|---|---|
| Answer-generation model | `gpt-5.4-mini-2026-03-17` |
| Operation-selection model | same snapshot |
| Prompt versions | `m5.4-op-select-v1`, `m5.4-answer-gen-v1` |
| Context policy | `m5.4-context-assemble-v1` |
| Embedding model (semantic E2E only) | reuse frozen `text-embedding-3-small` corpus index; **do not regenerate** |
| Query embeddings | reuse saved M5.3 pilot vectors where overlapping; else ≤ bounded new query embeds |

## Execution modes

### A. Generation-only (primary)

Use frozen `RetrievalResult` traces (M5.1 live captures, `artifacts/m5_2_pilot/`, `artifacts/m5_3_pilot/`) covering:

- Successful exposure with large order sets
- Attribute conflict / alternate claims
- Unknown attributes
- T2C aggregation with limited fact provenance
- Semantic multi-seed exposure
- Denied / negative claims
- Empty / no-alternative results
- Ambiguous / unsupported / failed retrieval

Assess preservation of computed answers, unknowns, evidence roles, references, mandatory qualifications, and answerability limits.

**Recommend 6–8 generation-only cases.** Prefer deterministic non-answers when retrieval already abstained (no generation call required).

### B. End-to-end (secondary)

2–3 NL questions per strategy (`structured`, `text_to_cypher`, `semantic_graphrag`) with overlapping items where useful. Explicit strategy selection only — no routing/fallback.

## Budget ceilings (proposal)

| Ceiling | Value |
|---|---|
| Structured operation-selection requests | ≤ 8 |
| Text-to-Cypher generation requests | ≤ 6 |
| Text-to-Cypher repair requests | ≤ 3 |
| Semantic interpretation requests | ≤ 4 |
| Semantic relevance-selection requests | ≤ 4 |
| Query-embedding requests | ≤ 6 (prefer reuse of saved vectors) |
| Answer-generation requests | ≤ 16 |
| Corpus embedding regeneration | **0** |
| Cumulative estimated spend | **USD 2.00** |
| Context token budget (assembled body) | 3500 (`chars_div_4` estimate) |
| Max answer output tokens | 1200 |

Stop on budget exhaustion, systematic failures, Text-to-Cypher security preflight failure, or data-integrity problems.

## Accounting & artifacts

- Dedicated ledger: `retrieval_output/qa_usage_ledger.json`
- Cache: `retrieval_output/qa/cache/`
- Versioned pilot snapshot: `artifacts/m5_4_pilot/` (proposed)
- Include: prompts, configs, assembled contexts, generations, validations, rendered answers, sanitized usage

## Offline replay

Saved retrieval results + saved generation outputs must support offline replay without paid calls. Distinguish fixed-input replay from fresh model generation.

## Security preflight (Text-to-Cypher)

Before any live T2C execution of model-generated Cypher:

- Default `allow_live_generated_execution=False` unless explicitly enabled for the authorized pilot window
- Server-side read-only verification on disposable neo4j-test
- No weakening of validation / EXPLAIN gates

## Explicitly out of scope

- Prompt optimization / model bake-offs
- Automatic strategy routing
- Answer-repair LLM loops / LLM judges
- Conventional RAG baselines
- M6 evaluation world
- Dataset or corpus-index regeneration

## Authorization gate

Owner authorized the bounded pilot described here. Paid execution completed within ceilings (see closure report).
