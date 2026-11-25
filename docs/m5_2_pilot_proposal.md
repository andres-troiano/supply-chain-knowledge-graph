# M5.2 Real-Model Pilot Proposal

**Status:** Executed 2026-11-25 under owner authorization.  
**Results:** [`m5_2_closure_report.md`](m5_2_closure_report.md) · artifacts `retrieval_output/text_to_cypher/pilot_m5_2/`

---

## Objective

Establish operational usefulness of Text-to-Cypher generation and inspect representative failures.  
**Not** a formal accuracy benchmark, prompt-tuning experiment, or M6 evaluation set.

---

## Proposed configuration

| Field | Value |
|---|---|
| Component | `T2C1` |
| Prompt | `t2c-schema-v1` |
| Model | `gpt-5.4-mini-2026-03-17` (existing repo snapshot; structured-output compatible) |
| API | OpenAI Responses `responses.parse` |
| Cache | `retrieval_output/text_to_cypher/cache/` |
| Ledger | `retrieval_output/text_to_cypher_usage_ledger.json` |
| Max primary generation requests | **16** |
| Max repair requests | **8** (≤1 per question) |
| Indicative spend ceiling | **USD 2.00** |
| Expected tokens (rough) | ~2–4k input + ≤2k output per call → ~50–100k total |
| Indicative cost | ~USD 0.30–0.80 (subject to live pricing) |

Pricing/availability may change; confirm before run.

---

## Safety preconditions

1. Materialize M5.0 on isolated `neo4j-test` (`7688`) via offline procedure.
2. Prefer restarting test DBMS with `server.databases.default_to_read_only=true` **after** materialization for DB-level write rejection.
3. Keep `ExecutionLimits.allow_live_generated_execution=False` until owner confirms layers 1–4.
4. When enabling live execution: set allow flag only for the pilot process; retain EXPLAIN `query_type=='r'` + `execute_read`.
5. Do not target the development database (`7687`).
6. `allow_paid_api=True` and mode `paid` only under explicit owner authorization.

---

## Proposed questions (14)

Independently establish expected answers/abstentions on the frozen graph before the run.

### Known-entity / Q-equivalent

1. Items produced by a specified facility (known ID).  
2. Distinct pending orders exposed to a specified incident (depth 10 and 17).  
3. Items with exactly one known producer.  
4. Direct USED_IN parents of a component.  

### Lexical candidate mode

5. Production at a facility referenced by name (unique).  
6. Incident referenced by partial description phrase.  

### Compositional

7. Suppliers operating facilities with known lead_time_days below a threshold.  
8. Customers with pending orders depending on items from facilities in a given country.  
9. Facilities producing components used by ≥2 downstream items.  
10. Incidents affecting facilities that have a known alternative producer for at least one directly produced item.  

### Aggregation / evidence

11. Count distinct produced items (no fact-ID recovery expected).  
12. Return PRODUCES rows with `fact_id` for enrichment.  

### Ambiguous / unsupported

13. “Manchester plant” (expect ambiguous abstention or candidate list).  
14. Tomorrow’s available capacity / will an exposed order be delayed? (unsupported).  

---

## Uncertainties

- Model snapshot availability and pricing drift.  
- Entity-candidate misses on descriptive mentions.  
- Semantic errors that still pass validation (path counts, missing pending filter).  
- Residual validator gaps vs full Cypher.  

---

## Stop condition

After the pilot: review ledger, cache hits, validation rejections, semantic failures, and whether DB read-only held. Then decide on M5.2 closure — **do not** treat pilot success as formal GraphRAG evaluation.
