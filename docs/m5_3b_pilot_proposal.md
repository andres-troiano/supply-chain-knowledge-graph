# M5.3b Pilot Proposal — Real Embeddings & Bounded LLM

**Status:** Authorized and **executed**. Results: [`m5_3_closure_report.md`](m5_3_closure_report.md) · Artifacts: `artifacts/m5_3_pilot/`.  
Historical note: this document was the pre-authorization proposal; ceilings and configuration below were the binding plan.

## Goal

Assess real semantic retrieval quality on the frozen M5.0 corpus using the M5.3a pipeline, without turning the pilot into a formal M6 benchmark or prompt-tuning exercise.

## Recommended configuration

| Field | Proposal |
|---|---|
| Embedding model | `text-embedding-3-small` (confirm availability at authorize time) |
| Dimensions | 1536 (or provider-supported Matryoshka size if explicitly chosen) |
| Representation | `m5.3-embed-text-v1` (unchanged from M5.3a builders) |
| LLM (interpret + relevance) | `gpt-5.4-mini-2026-03-17` (existing repo snapshot) |
| Index collections | Entities 341 + Assertions 139 = **480** units |
| Graph | Frozen M5.0 on neo4j-test after offline rematerialize |

## Measured indexing volume (from M5.3a)

| Quantity | Value |
|---|---|
| Entity units | 341 |
| Assertion units | 139 |
| Combined | 480 |
| Approx. embedding text (entities+assertions) | ~35–40k characters (order-of-magnitude; rebuild report for exact) |
| Estimated embed tokens | ~10–15k (chars/4 heuristic; **estimate**) |
| Indexing requests | 1 batched job (or few batches); cache by source-text hash |
| Artifact size @ 1536-d float32 | ~480 × 1536 × 4 ≈ **3 MB** |

**Cost uncertainty:** Repository `pricing.py` currently covers **chat** rates only. Embedding USD/1M must be filled from current OpenAI pricing at authorization. Indicative public rates for `text-embedding-3-small` historically imply **≪ USD 0.01** for this corpus — **verify before spend**.

## Development questions (8–12)

Establish expected **runtime** seeds/results independently (not omniscient reference world). Mark uncertain relevance explicitly.

1. Paraphrased storm/flood disruption discovery (documentary incidents).  
2. Labor strike / walkout concept across multiple incidents.  
3. Structured `GINC-*` without description (type-only / categorical).  
4. Multi-incident → pending-order exposure union.  
5. Semantic item discovery via catalog aliases (e.g. aluminium billet).  
6. Named facility entity vs concept query (where lexical/M5.1 already suffices).  
7. Negative PRODUCES claim (GDOC016) — relevant but non-expanding.  
8. Rejected flood claim (GDOC071) — excluded from positive seeds.  
9. Unresolved facility (GDOC003) — claim-only.  
10. Deep dependency expansion after item seed.  
11. Alternative sourcing via **incident** seed (Q6).  
12. Optional: attribute-conflict lead-time claim (GDOC011) as non-canonical attribute evidence.

## Budget ceilings (proposal)

| Ceiling | Value |
|---|---|
| Corpus embedding requests | ≤ 5 paid batches (prefer 1) |
| Query embedding requests | ≤ 20 |
| Interpretation LLM requests | ≤ 16 |
| Relevance-selection LLM requests | ≤ 16 |
| Cumulative estimated spend | **USD 2.00** (chat + embed once pricing rows exist) |
| Repair / retries | none for embeddings; ≤1 LLM retry only if provider error |

Stop on budget exhaustion, systematic failures, or security/identity mismatches.

## Accounting & artifacts

- Dedicated ledger: `retrieval_output/semantic_usage_ledger.json`  
- Cache: `retrieval_output/semantic/cache/`  
- Versioned index: `retrieval_output/semantic/indexes/real_v1/` (+ optional `artifacts/m5_3_pilot/` snapshot)  
- Include: model id, dims, representation version, unit ids, source-text hashes, freeze `aggregate_sha256`, token/cost  

Prefer: **generate corpus embeddings once**; reuse query vectors across similarity-only vs relevance modes where the subquery is identical.

## Offline replay after pilot

- Reload saved corpus vectors + saved query vectors → exact cosine without paid calls.  
- Fresh NL questions still require a query embedding (or controlled vectors).  
- Do not claim provider embedding determinism across time.

## Explicitly out of scope for the pilot

- Prompt tuning / threshold optimization / embedding-model bake-offs  
- Document-collection indexing (defer to M6 comparison)  
- Answer generation / automatic strategy routing  
- Dataset expansion  

## Authorization gate

Owner authorized the bounded pilot described here. Paid execution completed within ceilings (see closure report).
