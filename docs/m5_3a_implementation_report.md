# M5.3a Implementation Report — Offline Semantic GraphRAG

**Date:** 2026-11-25  
**Status:** Offline implementation **complete**; superseded for milestone closure by [`m5_3_closure_report.md`](m5_3_closure_report.md) after M5.3b.

## Inventory (verified)

| Collection | Count |
|---|---:|
| Supplier | 40 |
| Facility | 62 |
| Item | 200 |
| Incident | 39 |
| Entity units | **341** |
| Assertions | **139** |
| **Total** | **480** |

Evidence-span offset checks recorded in index build report under `retrieval_output/semantic/indexes/controlled_v1/`.

## Tests

- Unit: `tests/unit/semantic/` (11) — included in **382** total unit tests passed  
- Integration: `tests/integration/test_semantic_m53a.py` (**8** passed) against rematerialized M5.0  
- **Gap (clarified at M5.3 closure):** this pass did **not** re-run historical M5.1/M5.2/provenance integration suites; full regression deferred to M5.3b closure (**478** unit+integration). 

## Artifacts

- Controlled index: `retrieval_output/semantic/indexes/controlled_v1/`  
- Demos: `retrieval_output/semantic/demos_m53a/`  
- Docs: `docs/m5_3_semantic_graphrag.md`, `docs/m5_3b_pilot_proposal.md`  

## Database

- Rematerialized frozen M5.0 onto neo4j-test (`CanonicalFact=1620`, `ProvAssertion=139`).  
- Development DB (`7687`) not modified.  
- `FREEZE.json` aggregate unchanged.

## Explicitly not done in M5.3a (later addressed or still deferred)

- Paid embeddings / LLM calls → **done in M5.3b**  
- Document indexing → still deferred  
- Prompt tuning → still deferred (by design)  
- M5.3b execution → **done**; see closure report  
- Git commits → not performed in M5.3a/b workstreams
