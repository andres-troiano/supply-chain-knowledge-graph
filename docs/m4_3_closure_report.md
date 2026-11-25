# M4.3 — Basic Knowledge Update & Verification Closure Report

**Status:** Implementation complete; pending owner review  
**Date:** 2026-11-25  
**References:** [`provenance.md`](provenance.md) §11, [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md)

No Git staging, commits, or pushes were performed.

---

## 1. Objective

Demonstrate elementary authorized knowledge enrichment and revision for `Incident.status`, distinguishing semantic updates from ordinary technical overwrites, without a general maintenance framework.

---

## 2. Implementation summary

| Area | Change |
|---|---|
| Update API | `provenance.update.update_incident_status` (+ authorization / evidence types) |
| Decision metadata | Optional `ProvDecision` fields: `update_attribute`, `previous_value`, `new_value`, `authorization_json` |
| Ingestion safeguard | `IncidentStatusMutationError` on known→known status via ordinary Dataset ingest |
| Tests | Unit validation helpers; integration T1–T3, idempotence, validation atomicity, ingest gate, construction non-mutation |
| Docs | `provenance.md` §11; this closure report; README / design status |

---

## 3. Interface and assumptions

```text
update_incident_status(session, incident_id, expected_status, new_status, evidence, authorization)
```

- **Identity:** explicit canonical incident id (no cross-document event resolution).
- **Authorization:** trusted-caller `UpdateAuthorization` (id, by, reason) — not automatic authority ranking.
- **Evidence:** positive, endorsed, asserted documentary package whose status and incident id match the target.
- **Processing:** single-writer / sequential; no out-of-order reconciliation.

---

## 4. Ordinary ingestion

| Case | Behavior |
|---|---|
| Create / unknown→known | Allowed |
| Identical re-ingest | Allowed |
| Missing incoming | Preserves known (COALESCE) |
| Known→different known | **Rejected** (`IncidentStatusMutationError`) |

Unknown→known enrichment remains technically possible outside the update API; authorized revision (and documented enrichment demos) use `update_incident_status`.

---

## 5. T1–T2–T3 results (controlled demo)

Origin: integration test `test_t1_t2_t3_authorized_status_lifecycle` (explicit identity + authorization).

| Step | Status | Evidence |
|---|---|---|
| T1 | unknown | DOC-M43-T1 supports AFFECTS; status unknown |
| T2 | `open` | DOC-M43-T2 → canonical_support for `open`; T1 relation evidence preserved |
| T3 | `resolved` | DOC-M43-T3 → canonical_support for `resolved`; `open` in alternate_claims; decision records previous=`open`, new=`resolved`; AFFECTS retained |

---

## 6. Verification

```text
uv run pytest -q
# 376 passed
```

Focused: `tests/unit/m4/test_incident_status_update.py`, `tests/integration/test_m4_3_update.py`.

---

## 7. Limitations

- No general attribute update framework, acceptance timeline, or event coreference.
- Retained AttributeFacts ≠ complete historical acceptance model.
- Other domain attributes are not gated like incident status.
- Construction still does not apply status updates (by design).

---

## 8. Acceptance criteria

All 14 criteria satisfied (T1–T3 E2E, identity stable, authorization required, evidence checked, atomic writes, prior evidence recoverable, value-specific support, decision previous/new, idempotence / no silent revert, invalid ops atomic, AFFECTS/Q semantics preserved, ingest safeguard documented, tests green, scope bounded).

---

## 9. Completion status

**M4.3 is ready for owner review and closure.** Owner should commit changes personally after review. M4 is complete at the reduced scope; next substantial milestone is M5 — GraphRAG.
