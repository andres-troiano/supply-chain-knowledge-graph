# Supplemental semantic review (M3.5a remediation §10)

This directory holds **targeted supplemental** owner-review packs for four held-out diagnostics:

| Theme | Documents | Counterfactual |
| --- | --- | --- |
| Optional lead time | `M3TDOC014`, `M3TDOC040` | **D2** (`require_produces_lead_time=False`) |
| Source stance | `M3TDOC022`, `M3TDOC048` | **V2** (`enforce_stance=False`) |

These cases are **not** part of the random **14-claim** semantic review sample (seed **3401** unchanged) in:

- `m3_benchmark_output/semantic_review/heldout_test/sample.json`
- `m3_5a_audit/review/heldout_semantic_review.{json,md}`

Exports:

- `supplemental_semantic_review.json` — structured review pack
- `supplemental_semantic_review.md` — human-readable companion

`human_label` is **null** on every case. **Human semantic validation has not been performed** and is not claimed by these artifacts.

Owner semantic validation remains **deferred**. M3.5b is complete; **M4.1** implements partial knowledge for the live canonical model (see `docs/m4_1_closure_report.md`) without revising these frozen review packs. These packs stay available for separate human review.
