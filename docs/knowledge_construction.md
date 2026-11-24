# Knowledge Construction (M3.3)

Transform grounded document assertions into canonical knowledge while preserving incomplete and conflicting candidates for later reconciliation.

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

# In-memory construction (X0 oracle / X1 rules-v2 / X2 L2 / X3 oracle+runtime link)
uv run --locked supply-chain-kg-construct run --method X0 --partition development --run-name x0_development
uv run --locked supply-chain-kg-construct run --method X2 --partition development --run-name x2_development --linker E4

# Freeze construction config
uv run --locked supply-chain-kg-construct freeze-config

# Optional test-DB materialization (requires NEO4J_URI=bolt://127.0.0.1:7688)
NEO4J_URI=bolt://127.0.0.1:7688 NEO4J_PASSWORD=changeme-test-password \
  uv run --locked supply-chain-kg-construct materialize \
    --dataset construction_output/runs/x0_development/reconstructed_dataset --reset
```

Ordinary commands refuse held-out partitions unless `--allow-heldout-eval` (reserved for M3.4).

## Incident status normalization

Version: `m3.3-incident-status-norm-1.0.0`.

M1 vocabulary: `open | resolved | mitigated`.

Development L2 diagnostic (16 aligned events): original accuracy **0.125** (2/16). Normalized accuracy remains **0.125** because most predictions are reporting/occurrence verbs (`reported`, `occurred`, `struck`) or facility-state phrasing — **intentionally abstained**, not forced to `open`.

Preserves original value, normalized value, rule id, and abstention reason. Does not invent default statuses. Missing status blocks novel incident materialization and keeps the candidate.

## Document-local grouping

Version: `m3.3-local-grouping-1.0.0`.

Merges only same-type `contextual_references` with compatible attributes. Cross-type references are not identity. Identical surface forms alone do not merge. Incompatible cities/countries/codes refuse merge and record conflicts.

Grouped linking outperformed independent mention linking on development X3 (eligible fact recall 0.83 vs 0.67).

## Entity linking

- **Supplier/Facility:** reuses M2 E3/E4 matchers via a document mention adapter. Synthetic local record ids do not contribute to scores. Supplier context is soft (E4). Selected operating point: `min_score=0.70`, `min_margin=0.08` (`M33_E4_rel_aware_doc_v1`). Does not modify frozen M2 benchmark configs.
- **Item:** deterministic catalog lookup by explicit code, unique normalized name/alias; ambiguous aliases abstain; conflicting code/name abstain. No embeddings. No new master entities.

## Incident identity

`DOCINC-{document_id}-{local_event_id}` with deterministic escaping. Collisions with base incidents block the candidate. No cross-document merge. Evaluation may align predicted vs gold events without rewriting runtime ids.

## Promotion policy

Version: `m3.3-promotion-1.0.0`.

Novel facts require: structural validity, evidence refs, resolved endpoints, positive polarity, asserted modality, endorsed stance, temporal eligibility (`as_of=2026-06-01`), complete required attributes, no authority/batch conflict.

| Predicate | Materialization |
|---|---|
| AFFECTS | New incidents allowed when type, start_date, status, and ≥1 resolved Facility are valid. Historical incidents eligible. |
| PRODUCES | Novel edges need resolved Facility+Item and `lead_time_days`. Current-at-publication may persist to as-of under documented assumption. Historical/planned/conditional excluded. |
| OPERATES | ERP authoritative — corroborate or conflict only; never overwrite `supplier_id`. |

Corroboration is distinct from novel promotion. Negative/possible/rejected claims remain as candidates. Batch conflicts withhold disputed novel facts without order dependence.

**Deterministic validation is not semantic entailment or real-world truth.**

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
configs/m3.3_frozen_construction_config.json
```

Bulk outputs are gitignored; the freeze manifest is versionable.
