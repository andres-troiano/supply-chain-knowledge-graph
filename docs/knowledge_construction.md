# Knowledge Construction (M3.3 / M4.1)

Transform grounded document assertions into canonical knowledge while preserving incomplete and conflicting candidates for later reconciliation.

**Closure status:** frozen under `configs/m3.3_frozen_construction_config_1.1.0.json` (E3 selected; primary M3.4 evaluation). Prior E4 freeze retained at `configs/m3.3_frozen_construction_config_1.0.0.json`. Post-hoc F7 remediation config `configs/m3.3_frozen_construction_config_1.2.0.json` (`product_code` item-link alias) is diagnostic only — not a new held-out evaluation.

**M4.1:** Live construction defaults to `M4_1_PROMOTION_CONTROLS` (`m4.1-promotion-1.0.0`): missing incident type/start_date/status and PRODUCES lead time no longer block novel acceptance when other semantic gates pass. Historical M3 evaluation continues to pass `FROZEN_PROMOTION_CONTROLS` (`m3.3-promotion-1.0.0`) explicitly. See [`m4_1_closure_report.md`](m4_1_closure_report.md).

## Architecture

```text
Grounded extraction (M3.2)
  → document-local entity grouping
  → mention adaptation + Supplier/Facility/Item linking
  → canonical incident identity (DOCINC-…)
  → canonical candidate assertions
  → structural/semantic/temporal/authority validation
  → batch conflict detection
  → promotion decisions
  → accepted canonical dataset delta
  → M1 validate_dataset
  → optional isolated Neo4j ingest (test DB only)
```

Lifecycle stages remain distinct: extracted assertion → grounded assertion → document-local entity → linked entity → candidate → promotion decision → accepted fact → materialized relationship.

## Commands

```bash
# Corpus integrity
uv run --locked supply-chain-kg-construct verify-integrity

# Incident status diagnostic (cached L2 only; no paid API)
uv run --locked supply-chain-kg-construct status-diag --partition development

# In-memory construction (default linker=E3)
uv run --locked supply-chain-kg-construct run --method X0 --partition development --run-name x0_development
uv run --locked supply-chain-kg-construct run --method X2 --partition development --run-name x2_development --linker E3

# Freeze construction config (writes 1.1.0; does not delete 1.0.0 archive)
uv run --locked supply-chain-kg-construct freeze-config

# Optional test-DB materialization (requires NEO4J_URI=bolt://127.0.0.1:7688)
NEO4J_URI=bolt://127.0.0.1:7688 NEO4J_PASSWORD=changeme-test-password \
  uv run --locked supply-chain-kg-construct materialize \
    --dataset construction_output/runs/x0_development/reconstructed_dataset --reset
```

Ordinary commands refuse held-out partitions unless `--allow-heldout-eval` (reserved for M3.4).

## Incident status normalization

Version: `m3.3-incident-status-norm-1.0.0`.

M1 vocabulary remains mandatory: `open | resolved | mitigated`. Conservative abstention is preserved. L2-status-v1 was **not** implemented.

Development L2 diagnostic (16 aligned events; corrected metrics):

| Metric | Value |
|---|---|
| Raw accuracy | **2/16 = 0.125** |
| Normalized accuracy including absent | **4/16 = 0.250** |
| Normalized accuracy on non-null gold | **2/14 ≈ 0.143** |
| Evidence-supported gold statuses | **0/16** (no `attribute_evidence.reported_status` spans) |
| Normalization coverage (canonical) | **2/16** |
| Correct abstentions on null gold | **2/2** |
| Unsupported/incompatible raw values | **14/16** |

The earlier “normalized accuracy 2/16” figure under-counted null-gold / null-normalized matches. Equality including absent values correctly yields **4/16**. Non-null gold values are **not** assumed to be explicitly stated; on this partition none of the gold statuses carry status attribute evidence.

Preserves original value, normalized value, rule id, and abstention reason. Does not invent default statuses. Missing status blocks novel incident materialization and keeps the candidate.

**Current-status note.** The sentence above records the frozen construction behavior evaluated with this document. Live construction now uses `M4_1_PROMOTION_CONTROLS`: missing incident status is optional when the other semantic gates pass. Historical evaluation continues to pass `FROZEN_PROMOTION_CONTROLS` explicitly. See the promotion-policy table below and [`m4_1_closure_report.md`](m4_1_closure_report.md).

## Document-local grouping

Version: `m3.3-local-grouping-1.0.0` (retained).

Merges only same-type `contextual_references` with compatible attributes. Cross-type references are not identity. Identical surface forms alone do not merge. Shared supplier/city alone does not merge. Incompatible cities/countries/codes refuse merge and record conflicts.

Grouped linking outperformed independent mention linking on development X3 (eligible fact recall 0.83 vs 0.67).

## Entity linking

- **Supplier/Facility:** reuses M2 E3/E4 matchers via a document mention adapter. Synthetic local record ids do not contribute to scores.
- **Selected (1.1.0):** `M33_E3_multi_attr_doc_v1` with matched acceptance policy `min_score=0.70`, `min_margin=0.08`.
- **Retained ablation:** E4 soft supplier context (`M33_E4_rel_aware_doc_v1`) under the same thresholds; historical runs `*_development_e4`.
- **Item:** deterministic catalog lookup by explicit code, unique normalized name/alias; ambiguous aliases abstain; conflicting code/name abstain. No embeddings. No new master entities.

### E3 selection rationale (owner closure)

Matched-policy oracle-extraction comparison favored E3: higher Facility recall, identical Facility precision, identical novel-edge F1, better disposition accuracy, no added false acceptances. Soft supplier context on E4 can down-score a correct facility when the document asserts an incorrect operator, obscuring the ownership conflict. No further threshold or weight optimization was performed.

## Incident identity

`DOCINC-{document_id}-{local_event_id}` with deterministic escaping. Collisions with base incidents block the candidate. **No cross-document event identity merge** (deferred beyond M3.3). Evaluation may align predicted vs gold events without rewriting runtime ids.

Identity does **not** depend on type, start date, or status, so incomplete incidents remain stable within the existing document-local identity scope (M4.1).

## Original event description preservation (M4.1)

| Stage | Where stored |
|---|---|
| Extraction | `ExtractedIncident.event_description` |
| Candidate | `incident_attributes.description` (plus `type_original` / `status_original` / `start_date_text`) |
| Accepted fact | `AcceptedCanonicalFact.incident_attributes` |
| Canonical dataset / Neo4j | `IncidentRecord.description` / `Incident.description` |

Limitations: structured historical records without a description do not fabricate one; raw type/status labels on candidates are not separate Neo4j properties beyond `description` and normalized fields when known. **M4.2** persists assertions, decisions, and value-specific attribute evidence in Neo4j when materializing with `--construction-run` (see [`provenance.md`](provenance.md)).

## Promotion policy

| Policy | Version | Completeness gates |
|---|---|---|
| M3 frozen (evaluation) | `m3.3-promotion-1.0.0` (`FROZEN_PROMOTION_CONTROLS`) | Incident type, start_date, status and PRODUCES lead time required for novel facts |
| M4.1 default (live) | `m4.1-promotion-1.0.0` (`M4_1_PROMOTION_CONTROLS`) | Those descriptive attributes optional; invalid non-null values still rejected |

**Endorsed-only** novel materialization is preserved. No document-specific exceptions.

Novel facts require: structural validity, evidence refs, resolved endpoints, positive polarity, asserted modality, endorsed stance, temporal eligibility (`as_of=2026-06-01`), no authority/batch conflict. Under M4.1, missing descriptive attributes alone do not block acceptance.

| Predicate | Materialization (M4.1) |
|---|---|
| AFFECTS | New incidents allowed with ≥1 resolved Facility; type/start_date/status may be unknown. Historical incidents eligible. Original `event_description` preserved on the incident when available. |
| PRODUCES | Novel edges need resolved Facility+Item; `lead_time_days` may be unknown. Ambiguous stated lead times are not converted to unknown. Historical/planned/conditional excluded. |
| OPERATES | ERP authoritative — corroborate or conflict only; never overwrite `supplier_id`. |

**Partial knowledge vs semantic acceptance:** absence of a descriptive attribute is not a general bypass for polarity, modality, stance, linking, evidence, or temporal gates.

Corroboration is distinct from novel promotion. Negative/possible/rejected claims remain as candidates. Batch conflicts withhold disputed novel facts without order dependence.

**Deterministic validation is not semantic entailment or real-world truth.**

## Dual-reference evaluation (for M3.4)

Preserve two distinct references; do not collapse them:

| Ref | Definition | Role |
|---|---|---|
| **A** | Novel edges in frozen `expected_final_graph` minus `base_graph` | **Primary independent benchmark** |
| **B** | Accepted facts from X0 (gold extraction + oracle identities + same frozen construction policy) | **Diagnostic only** — isolates extraction/linking errors under the chosen policy |

Reference B must **not** be presented as independent ground truth or as evidence that the promotion policy is correct. Do not use B to tune promotion. Do not remove difficult cases from A.

On development, Ref A has 18 novel edges; Ref B has 17. The sole A\B discrepancy is `PRODUCES(M3DFAC-0051, M3DITM-008)` from `M3DDOC019` (gold/X0 `source_stance=reported` → withheld under endorsed-only policy; expected-final still includes the edge).

### X2 novel-edge vs both references (development)

| Run | vs Ref A (TP/FP/FN) | vs Ref B (TP/FP/FN) |
|---|---|---|
| X2 E4 (historical) | 8 / 0 / 10 | **7 / 1 / 10** |
| X2 E3 (selected) | 8 / 0 / 10 | **7 / 1 / 10** |

The Ref B FP is exactly `PRODUCES(M3DFAC-0051, M3DITM-008)`: L2 incorrectly labels the attributed supplier briefing as `endorsed`, so X2 promotes a fact that is a **TP against Ref A** (expected-final) and an **FP against Ref B** (policy-conditioned X0). Helpers: `supply_chain_kg.evaluation.construction.dual_reference`.

## Known limitations (not fixed in M3.3)

1. **`M3DDOC019`:** Gold marks attributed supplier briefing assertions as `reported` while also labeling the novel PRODUCES as `eligible_novel_fact`. Runtime correctly withholds under endorsed-only promotion. Expected-final still contains the edge → Ref A/B diverge.
2. **`FXDOC03` A1:** Annotated `eligible_corroboration`, but base `INC-002` affects a different facility; without cross-doc event identity the runtime correctly novels a DOCINC (fixture X0 FP vs expected-final).
3. **`FXDOC03` A2 / `FXDOC14`:** `outside_materialization_scope` is a corpus design exclusion not inferable from runtime-available signals under current DOCINC policy → fixture X0 FPs.
4. **Gold incident `open` without status evidence:** many development events annotate `open` with empty `attribute_evidence.reported_status`; L2 often emits reporting verbs that normalization correctly abstains on.
5. **No cross-document event identity** in M3.3 by design.

Frozen corpus annotations and expected graphs were **not** modified to paper over these cases.

## Ablation-ready checks (for M3.4)

Ordinary toggles: modality, polarity, stance, temporal cutoff, conflict filtering, evidence presence, entity abstention.

Not toggles: M1 dataset invariants, ERP ownership authority, test-DB safety gates.

## Artifacts

```text
construction_output/runs/<run>/
  run_metadata.json
  local_entities.jsonl
  entity_resolutions.jsonl
  canonical_candidates.jsonl
  promotion_decisions.jsonl
  accepted_facts.jsonl
  reconstructed_dataset/
construction_output/verification/dual_reference_x2_development.json
configs/m3.3_frozen_construction_config_1.0.0.json   # E4-selected archive
configs/m3.3_frozen_construction_config_1.1.0.json   # E3-selected closure
configs/m3.3_frozen_construction_config.json         # current (=1.1.0)
```

Bulk outputs are gitignored; freeze manifests are versionable.
