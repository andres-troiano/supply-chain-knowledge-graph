# M5.3 — Semantic Retrieval & Graph Expansion

**Status:** M5.3 **closed** for owner review (M5.3a offline + M5.3b real-embedding/LLM pilot).  
**Closure:** [`m5_3_closure_report.md`](m5_3_closure_report.md) · Artifacts: `artifacts/m5_3_pilot/`  
**Strategies remain separate:** structured M5.1 · Text-to-Cypher M5.2 · Semantic GraphRAG M5.3.

## Architecture

```text
Natural-language question
    → Semantic interpretation (explicit | simulated/LLM)
    → Exact cosine candidate retrieval (entities + assertions)
    → Relevance selection (similarity-only | simulated/LLM)
    → Operation-aware canonical seed mapping + epistemic filtering
    → Typed M5.1 graph expansion (optional)
    → Multi-seed aggregation + global context/evidence
    → RetrievalResult (strategy=semantic_graphrag)
```

Responsibilities stay separated:

1. **Semantic retrieval** identifies potentially relevant units.  
2. **Provenance / epistemic filtering** decides accepted vs non-accepted role.  
3. **Typed graph traversal** recovers structural consequences.

## Index collections (M5.3a)

| Collection | Units | Source |
|---|---:|---|
| Entities | **341** | Supplier 40 + Facility 62 + Item 200 + Incident 39 |
| Assertions | **139** | All persisted documentary assertions |
| **Total** | **480** | Verified from frozen artifacts |

**Excluded from embeddings:** Customer, Order, full documents, verbalized `CanonicalFact` rows.

**Item text** uses `data/m5_world/development/item_catalog.json` (not opaque `Item-000N-*` graph names).  
**Structured incidents** without descriptions use categorical attributes only (no fabricated narrative).  
**Assertion text** prioritizes grounded evidence quotes + polarity/modality/stance qualifiers. Disposition/support_role live in **metadata**, not as relevance-bearing embedded prose.

**Limitation:** Documents without persisted assertions (10 of 110 corpus files) and extraction omissions are not represented in the assertion collection.

## Vector infrastructure

- Exact cosine similarity via NumPy (no Neo4j vector index, no external ANN DB).  
- Separate entity/assertion collections; do **not** merge raw scores across collections as calibrated.  
- Real corpus index: `text-embedding-3-small` @ 1536-d (`retrieval_output/semantic/indexes/real_v1/` and versioned `artifacts/m5_3_pilot/real_v1_index/`).  
- M5.3a controlled/simulated vectors remain available (`controlled-m5.3a`, dims=64 under `controlled_v1/`).  
- Exact cosine only; scores are not calibrated probabilities.

Build:

```bash
uv run --locked python scripts/m5_3_build_controlled_index.py
```

## Query interpretation

`SemanticRetrievalRequest` + `SemanticInterpretation`:

- Explicit caller-provided interpretation (tests/demos).  
- Simulated structured LLM (`ProviderSemanticInterpretation`) in M5.3a.  
- Paid LLM interpretation exercised in M5.3b (saved outputs support offline replay).

Unsupported structural operations and constraints are **preserved**, not silently dropped.

## Relevance selection

- **Similarity-only:** top-k cosine hits marked similarity-selected (not verified relevant).  
- **LLM relevance:** selects from supplied candidate IDs only; invents rejected.  
- Optional lightweight lexical baseline over the same index texts.  
- Relevance ≠ epistemic acceptance.

## Epistemic seed mapping

Positive assertion-derived expansion requires:

- `support_role == supports`  
- `materialization_status ∈ {accepted, corroboration_only}`  
- resolvable `fact_id`

Negatives, planned/conditional, rejected, conflicts, unresolved → **excluded claims** (still returned) — never positive expansion seeds.

**Scope preservation:** matched PRODUCES/AFFECTS fact IDs and endpoints are retained; sibling facility products are not auto-relevant. `retrieve_alternative_sources` is seeded by **`incident_id`** (Q6).

## Multi-seed expansion

Thin orchestration over M5.1:

1. Answer-only pass for all seeds (`include_paths/provenance=False`).  
2. Aggregate by canonical identities (set-union, not summed counts).  
3. Bounded global context/evidence pass.

## Coverage semantics

Extended on `RetrievalCoverage` (backward-compatible defaults):

- `vector_search_mode=exact_cosine`  
- `semantic_relevance` ∈ {not_assessed, similarity_only, selector_selected, ambiguous, none}  
- `semantic_seed_recall=unknown`  
- `structural_complete_for_selected_seeds`  
- `global_semantic_completeness=not_established`

Successful structural traversal does **not** establish exhaustive semantic seed discovery.

## Offline demos

```bash
# Requires M5.0 on neo4j-test (CanonicalFact=1620)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize
uv run --locked python scripts/m5_3_offline_demo.py
```

Outputs: `retrieval_output/semantic/demos_m53a/`.

## Package layout

`src/supply_chain_kg/semantic/` — `index`, `text_builders`, `vectors`, `controlled`, `interpret`, `candidates`, `relevance`, `seed_mapping`, `expand`, `pipeline`, `config`.

## M5.3b

Pilot proposal: [`m5_3b_pilot_proposal.md`](m5_3b_pilot_proposal.md).  
**Executed** under owner authorization; closure in [`m5_3_closure_report.md`](m5_3_closure_report.md).

```bash
# Offline rematerialize M5.0 on neo4j-test, then replay without paid calls:
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize
uv run --locked python scripts/m5_3_replay_pilot.py
```
