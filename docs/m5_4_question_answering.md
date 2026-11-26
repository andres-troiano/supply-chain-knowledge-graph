# M5.4 — Question Answering (Natural-Language Integration & Grounded Generation)

**Status:** M5.4 **closed** for owner review (M5.4a offline + M5.4b real-model pilot).  
**Closure:** [`m5_4_closure_report.md`](m5_4_closure_report.md) · Artifacts: `artifacts/m5_4_pilot/`  
**Strategies remain separate and explicit:** `structured` · `text_to_cypher` · `semantic_graphrag`.  
**No automatic strategy routing or cross-strategy fallback.**

## Architecture

```text
Natural-language question + explicit retrieval strategy
    → strategy-specific retrieval → RetrievalResult
    → deterministic context assembly + reference registry
    → shared grounded answer generation
    → deterministic validation + rendering
    → QuestionAnsweringResult
```

Independently executable stages:

| Stage | API |
|---|---|
| Retrieve | `retrieve_knowledge(...)` |
| Assemble | `assemble_from_retrieval(...)` / `assemble_context(...)` |
| Generate | `generate_from_context(...)` |
| Validate + render | `validate_and_render(...)` |
| End-to-end | `answer_question(...)` |

Generation-only mode: pass `retrieval_result=` (e.g. frozen pilot `RetrievalResult`) without re-running retrieval, embeddings, or paid calls.

## Structured natural-language retrieval

Package: `supply_chain_kg.qa.structured` + `qa.catalog`.

- Explicit **operation catalog** covering Q1–Q7, canonical entity retrieval, and fact-evidence (actual M5.1 names/semantics).
- Entity identification reuses M5.2 lexical candidates (`retrieve_entity_candidates`) + optional verified `KnownEntity` lists.
- Operation selection uses structured provider schema `ProviderOperationSelection` (simulated in M5.4a).
- Allowlisted dispatcher via `retrieve()` — no arbitrary Python callables from the model.
- Abstentions: ambiguous / unresolved / unsupported / unsupported_composition / unsupported_constraint; validation rejects invalid ops/params/types/missing entities.
- Assumptions are unverified metadata.

## Context assembly

- `AssembledContext`: computed results, facts/paths, source evidence, alternate + non-accepted claims, qualifications.
- Deterministic **budget** (`ContextConfig.max_context_tokens`) with estimator `chars_div_4` (approximate; excludes system prompt/schema overhead).
- Large result sets: full structured answer preserved; context may include a bounded ID subset with explicit truncation metadata.
- Mandatory qualifications are never dropped to satisfy the budget.
- **Immutability:** assembly deep-copies the answer payload before bounding nested ID lists. The input `RetrievalResult` (including `aggregated_answer`, seed associations, coverage, and evidence) must remain unchanged.
- Offline replay modes (`qa.replay`): `historical` uses frozen assembled context + registry; `full_pipeline` reassembles from a RetrievalResult and reports when historical payloads were already truncated.
- Does not require Neo4j-specific shapes for every future baseline (textual-only contexts remain possible).

## References

Compact context-local IDs (`R*`, `F*`, `P*`, `E*`, `A*`, `N*`, `Q*`) mapped to original identities.

- **R1** = computational trace of the authoritative computed answer (not documentary proof of aggregates).
- Alternate / non-accepted claims keep distinct roles and must not be presented as canonical support.
- Invented reference IDs fail validation.

## Grounded answer generation

- Shared generator for all strategies (`qa.generate`).
- Versioned prompt: `m5.4-answer-gen-v1`.
- Configurable model snapshot (default `gpt-5.4-mini-2026-03-17`); paid path exercised in M5.4b under authorization.
- Simulated / deterministic generators remain available for offline work.
- Renderer may inject authoritative computed values; invalid generation falls back to deterministic presentation of structured results (not another retrieval strategy).

## Validation guarantees and limits

Validated deterministically:

- Allowed statuses, reference existence, computed-field echoes, truncation disclosure hooks, retrieval-status consistency, mandatory qualification preservation in the **final** presentation.

**Not** claimed:

- General semantic entailment (`semantic_entailment=not_assessed`).
- That a valid reference proves the associated natural-language claim.

## Answerability

Distinct cases remain distinct: empty results, unknowns, ambiguity, unsupported ops, validation rejection, execution failure, truncated context, unknown semantic completeness, unavailable fact-level provenance.

Empty results ≠ real-world nonexistence. Execution failure ≠ empty answer. Semantic no-seeds ≠ no relevant incidents exist.

## Offline demos

```bash
# Requires M5.0 on neo4j-test
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize
uv run --locked python scripts/m5_4_offline_demo.py
```

Outputs: `retrieval_output/qa/demos_m54a/`.

## Real-model pilot

See [`m5_4b_pilot_proposal.md`](m5_4b_pilot_proposal.md). **Executed** under owner authorization; results in [`m5_4_closure_report.md`](m5_4_closure_report.md).
