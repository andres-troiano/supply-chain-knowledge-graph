# M4.1 — Partial Knowledge Closure Report

**Status:** Implementation complete; pending owner review  
**Date:** 2026-11-24  
**Primary architecture reference:** [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md)

No Git staging, commits, or pushes were performed.

---

## 1. Objective

Support incomplete but semantically valid canonical knowledge by separating **descriptive completeness** from **semantic acceptance** for:

- `Incident.type`
- `Incident.start_date`
- `Incident.status`
- `PRODUCES.lead_time_days`

Preserve original extracted event descriptions when canonical classification is unknown. Do not fabricate defaults.

---

## 2. Implementation summary

| Area | Change |
|---|---|
| Domain models | Optional descriptive fields; optional `Incident.description` |
| Dataset validation | Allows unknown lead times; still rejects conflicting duplicates and invalid known values |
| Promotion | `M4_1_PROMOTION_CONTROLS` (live default); `FROZEN_PROMOTION_CONTROLS` retained for M3 evaluation |
| Materialization | Accepted facts / `apply_delta` tolerate unknown attrs; preserve description |
| Neo4j ingestion | `COALESCE`-style upserts so missing inputs do not erase known properties |
| Queries Q1–Q7 | Structural semantics unchanged; docs clarify null status/lead time handling |
| Tests | New unit + integration coverage; targeted D1/D2 archive replay |

---

## 3. Architectural decisions

### Previously approved (retrospective)

- Separate structural validity, epistemic acceptance, and task completeness.
- Unknown ≠ fabricated default / open / zero.
- Preserve source descriptions when classification fails.
- Keep endorsed-only and other semantic gates.
- No general assertion layer (M4.2), event resolution, or authority engine.

### Implementation choices introduced here

| Topic | Choice |
|---|---|
| Unknown representation | `None` in Python; absent Neo4j properties |
| Policy split | Live construction → `M4_1_PROMOTION_CONTROLS` (`m4.1-promotion-1.0.0`); M3 matrix/ablations still pass `FROZEN_PROMOTION_CONTROLS` (`m3.3-promotion-1.0.0`) |
| Incident identity | Unchanged `DOCINC-{document_id}-{local_event_id}` (independent of type/date/status) |
| Description storage | Minimal: candidate attrs → accepted fact → `Incident.description` |
| Persistence updates | Missing incoming values preserve existing graph values via `COALESCE` / conditional date set |
| Analytical D1/D2 path | Left in place for historical M3 counterfactuals; M4.1 materialization uses the canonical `Dataset` path |

---

## 4. Original event description preservation

| Stage | Location |
|---|---|
| Extraction | `ExtractedIncident.event_description` |
| Candidate | `incident_attributes.description` (+ raw type/status/date text) |
| Accepted fact | `AcceptedCanonicalFact.incident_attributes` |
| Dataset / Neo4j | `IncidentRecord.description` / `Incident.description` |

**Limitations:** not a persistent assertion store; structured sources without descriptions do not invent them; raw normalization metadata remains on candidates/facts, not as separate Neo4j properties beyond description and normalized fields when known.

---

## 5. Query semantics (Q1–Q7)

No Cypher predicate changes were required. Documented clarifications:

- Unknown incident status is not confirmed open or resolved; Q4–Q5 remain structural exposure queries.
- Unknown lead time is not zero; Q1/Q6/Q7 still return the relationship and may project `null` lead times.
- PRODUCES edges without lead time remain in structural traversal.

---

## 6. Targeted retrospective replay (post-hoc under M4)

Source: archived `m3_benchmark_output/graphs/x2/heldout_test/canonical_candidates.jsonl`.  
**Label:** targeted post-hoc verification under M4.1 — **not** a replacement of frozen M3 metrics.

| Case | Previous (M3 frozen X2) | Rejection | M4.1 outcome | New canonical fact? |
|---|---|---|---|---|
| `M3TDOC009:A1` AFFECTS | withheld | `missing_incident_status` | accepted | Yes (status unknown; description preserved) |
| `M3TDOC021:A1` AFFECTS | withheld | `missing_incident_status` | accepted | Yes |
| `M3TDOC047:A1` AFFECTS | withheld | `missing_incident_status` | accepted | Yes |
| `M3TDOC061:A1` AFFECTS | withheld | `missing_incident_status` | accepted | Yes |
| `M3TDOC014:A1` PRODUCES | withheld | `missing_required_lead_time` | accepted | Yes (lead time unknown; ∉ Ref A) |
| `M3TDOC040:A1` PRODUCES | withheld | `missing_required_lead_time` | accepted | Yes (lead time unknown; ∉ Ref A) |

All six cases remain rejected under `FROZEN_PROMOTION_CONTROLS`. No policy tuning was applied to maximize recovery.

---

## 7. Verification

```bash
uv run pytest tests/unit -q
# 298 passed

uv run pytest tests/integration -q
# 52 passed
```

No skipped tests in these runs. Frozen M3 configs, corpus annotations, and benchmark result artifacts were not modified.

---

## 8. Scope and limitations

Intentionally out of scope / deferred:

- Persistent assertions & provenance (M4.2)
- Authorized attribute-update demo (M4.3)
- Cross-document event resolution
- Endorsed-only policy changes
- Taxonomy expansion / LLM prompt changes / paid API calls
- Re-running or revising the frozen M3.4 benchmark

---

## 9. Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Four descriptive attributes optional in canonical pipeline | **Satisfied** |
| 2 | Otherwise valid facts accepted despite missing descriptive info | **Satisfied** |
| 3 | Structural/semantic acceptance guarantees preserved | **Satisfied** |
| 4 | Invalid known attributes still validated | **Satisfied** |
| 5 | Original event descriptions recoverable | **Satisfied** |
| 6 | Incomplete knowledge persisted/queried without fabrication | **Satisfied** |
| 7 | No identity/persistence regressions from missing values | **Satisfied** |
| 8 | Q1–Q7 semantics preserved; adaptations documented | **Satisfied** |
| 9 | Relevant tests pass | **Satisfied** (298 unit + 52 integration) |
| 10 | Targeted retrospective cases investigated | **Satisfied** |
| 11 | Historical M3 artifacts unchanged | **Satisfied** |
| 12 | No unnecessary out-of-scope functionality | **Satisfied** |

---

## 10. Completion status

**M4.1 is ready for owner review and closure.** Owner should commit changes personally after review.
