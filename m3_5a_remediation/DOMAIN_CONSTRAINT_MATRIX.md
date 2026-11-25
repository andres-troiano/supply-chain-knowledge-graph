# Domain constraint implementation matrix (read-only clarification)

**Purpose:** M3.5a §8 clarification; consumed by M3.5b retrospective.  
**No requirements were modified in M3.5a.** This matrix records the **M3-era** constraint surface. **M4.1** subsequently made incident type/start_date/status and PRODUCES lead time optional in the canonical model and live promotion defaults; see [`docs/m4_1_closure_report.md`](../docs/m4_1_closure_report.md). Frozen M3 evaluation still uses `FROZEN_PROMOTION_CONTROLS`.

## Distinctions

| Layer | Meaning |
|-------|---------|
| Technical representability | Can a structure exist in some in-memory / analytical object without the attribute? |
| Valid canonical dataset | Does `Dataset` + `validate_dataset` accept the record for M1 CSV / Neo4j materialization? |
| Accepted document-derived knowledge | Does frozen M3.3 promotion admit the fact into the reconstructed canonical graph? |

**Audit statement verified:** the M1 *edge identity* of PRODUCES is `(facility_id, item_id)`; lead time is a required *property* on canonical `ProducesRecord`. Analytical partial-knowledge graphs can represent PRODUCES with unknown lead time (`AnalyticalProduces.lead_time_days: None`) but are explicitly non-materializable. Mandatory lead time for accepted document-derived PRODUCES is a **construction-policy** control (`require_produces_lead_time=True` in `FROZEN_PROMOTION_CONTROLS`), not a separate ontology axiom beyond the canonical record model.

## Matrix

Legend: **Y** = mandatory / enforced; **N** = not mandatory at that layer; **C** = conditional / policy flag; **P** = property set on ingest but not DB-constrained.

| Attribute | 1. Pydantic/domain | 2. Canonical dataset | 3. Dataset validation | 4. Neo4j ingestion | 5. Neo4j constraint | 6. Query impl. | 7. M3.3 promotion |
|-----------|--------------------|----------------------|-----------------------|--------------------|---------------------|----------------|-------------------|
| Incident status | **Y** (`IncidentRecord.status: IncidentStatus`) | **Y** (CSV `incidents.status`) | **Y** (Pydantic load) | **P** `SET inc.status` | **N** (id uniqueness only) | **N** (exposure queries do not require status) | **C** `require_incident_status=True` (frozen) |
| Incident type | **Y** (`IncidentRecord.type: IncidentType`) | **Y** | **Y** | **P** `SET inc.type` | **N** | **N** | **Y** always checked (`incident_type_valid`) |
| Incident start date | **Y** (`IncidentRecord.start_date: date`) | **Y** | **Y** | **P** `SET inc.start_date` | **N** | **N** | **Y** always checked (`incident_start_date_present`) |
| PRODUCES lead time | **Y** (`ProducesRecord.lead_time_days: NonNegativeLeadTime`) | **Y** | **Y** (+ consistent duplicates) | **P** `SET r.lead_time_days` | **N** | **P** returned / used when present; not a hard null-reject for all queries | **C** `require_produces_lead_time=True` (frozen); D2 flips to False (analytical) |

## Source citations

### 1. Pydantic / domain model
- `src/supply_chain_kg/models.py` — `IncidentRecord` lines 74–78 (`type`, `start_date`, `status` required); `ProducesRecord` lines 81–84 (`lead_time_days: NonNegativeLeadTime` required).

### 2–3. Canonical dataset + validation
- Same Pydantic models compose `Dataset` (`models.py` `Dataset`).
- CSV load via `supply_chain_kg.dataset.load_dataset` → constructs required fields.
- `src/supply_chain_kg/validation.py` — duplicate PRODUCES keys must agree on `lead_time_days` (≈ lines 138–156).

### 4. Neo4j ingestion
- `src/supply_chain_kg/ingestion.py` ≈ 171–180: incident MERGE sets `type`, `start_date`, `status`.
- ≈ 196–207: PRODUCES MERGE sets `r.lead_time_days` from `ProducesRecord` (always an int at this boundary).

### 5. Neo4j constraints
- `src/supply_chain_kg/database.py` `CONSTRAINT_STATEMENTS` ≈ 15–21: uniqueness on entity `id` only (`Supplier`, `Facility`, `Item`, `Customer`, `Order`, `Incident`). **No** property existence constraints on status/type/start_date/lead_time.

### 6. Query implementation
- `src/supply_chain_kg/queries.py` — PRODUCES patterns project `r.lead_time_days` (e.g. facility production ≈ 46–50; alternatives ≈ 314–325; single-source ≈ 363–375). Queries assume the property when reading production edges; they do not independently re-validate M1 Pydantic rules. Incident status/type/start_date are not required predicates for Q4–Q7 exposure logic.

### 7. M3.3 promotion policy
- `src/supply_chain_kg/knowledge_construction/promotion.py`:
  - `PromotionControls.require_incident_status` / `require_produces_lead_time` (≈ 38–39); frozen defaults `True` via `FROZEN_PROMOTION_CONTROLS` (≈ 44).
  - PRODUCES: `missing_required_lead_time` when required and lead time missing/ambiguous (≈ 309–311).
  - AFFECTS: type and start_date always required; status gated by `require_incident_status` (≈ 341–348, 382–383).
- Analytical counterfactual D2: `evaluation/e2e/domain_counterfactuals.py` sets `require_produces_lead_time=False` with `analytical_partial_knowledge=True` (non-materializable).

## Extraction / candidate layer (pre-canonical)

| Attribute | Mandatory? | Citation |
|-----------|------------|----------|
| Incident status / type / start_date | **N** on extraction (`ExtractedIncident` optional fields) | `knowledge_extraction/models.py` (~191–206) |
| PRODUCES lead time | **N** until promotion (`ProducesAttributes.lead_time_days` may be null; `lead_time_status="missing"`) | `knowledge_extraction/models.py` (~234–240) |

`validate_candidate` records incident attr checks; `lead_time_for_novel` is **info**-severity. Blocking for novel facts is in `evaluate_candidate` (`promotion.py`).

**Corroboration nuance:** when `(facility, item)` already exists in the base graph, relationship corroboration may omit lead time (`promotion.py` ~295–300); **novel** PRODUCES still require lead time under frozen controls.

**Queries (Q4/Q6):** need incident id + topology only — not status, type, or start date; lead time is returned where listed, not an exposure gate.

## Bottom line for the owner’s earlier understanding

- **Canonical M1 dataset:** PRODUCES without lead time is **not** a valid `ProducesRecord` / materializable dataset row.
- **Technical representability:** extraction/candidates can represent missing lead time; Neo4j has no property-existence constraint (only id uniqueness).
- **Construction policy:** frozen promotion **additionally** refuses **novel** document-derived PRODUCES lacking usable lead time; relaxing that is analytical ablation D2 (non-materializable), not the accepted knowledge path.
- **Incident status:** required on canonical incidents; frozen promotion requires it for novel AFFECTS; D1 sets `require_incident_status=False` for diagnostics only.
