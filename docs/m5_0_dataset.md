# M5.0 — Unified GraphRAG Dataset

**Status:** **Closed.** Dataset preparation and integrated knowledge construction complete. GraphRAG retrieval is **not** implemented (M5).  
**Dataset version:** `m5.0-world-1.0.0`  
**Root:** `data/m5_world/`  
**Closure report:** [`docs/m5_0_closure_report.md`](m5_0_closure_report.md)  
**Offline materialization:** [`docs/m5_0_offline_materialization.md`](m5_0_offline_materialization.md)

M5.0 creates a moderately sized, reproducible development world in which structured sources and documents describe the **same** reference identities, enabling end-to-end GraphRAG work without reopening M1–M4 algorithm decisions.

## Why M5.0 exists

Historical M2 and M3 worlds used incompatible identity namespaces. The M3 corpus was small and structurally shallow. M5.0 addresses:

1. Shared-world compatibility (structured + documentary)
2. Structural scale beyond historical M3
3. Relevant dependency depth, branching, and converging paths
4. Explicit source complementarity
5. Controlled semantic and documentary diversity

## World configuration

| Field | Value |
|---|---|
| Generator | Existing M2 `generate_world` (unchanged historical behaviour) |
| Config | `M5_DEV_CONFIG` in `evaluation/m5_world/config.py` |
| Seed | `20261125` |
| Identity prefix | `G` |
| Suppliers / facilities / items | 40 / 62 / 200 |
| Customers / orders / incidents (reference) | 40 / 350 / 40 |
| Topology extension | `m5.0-topology-ext-1.0.0` |

## BOM depth (clarified)

| Statistic | Value | Meaning |
|---|---|---|
| Before topology extension `max_bom_depth` | **12** | Longest USED_IN chain pre-enrichment |
| After extension `max_bom_depth` | **17** | Longest USED_IN chain in reference / reconstructed world |
| Acyclicity | **DAG** | Generator + topology extension preserve lower→higher layer acyclicity; offline check on `combined_graph/used_in.csv` found **0** cycles |
| Max shortest pending-order exposure hops | **11** | Shortest USED_IN distance from an affected produced item to a pending ordered item |
| Concrete under-reach at default depth 10 | **DOCINC-GDOC060-EV1** | Offline CSV oracle: **73** pending orders at depth 10 vs **86** at depth 11 or 17 |

These are item→item BOM chain lengths, not Q3–Q5 hop budgets. Historical query defaults (`max_depth=10`) are unchanged for structured/semantic retrieval (`DEFAULT_BOM_DEPTH=10`). Text-to-Cypher permits variable-length depth up to **17**. This world needs **up to 11 BOM hops** for complete shortest-path incident→pending-order exposure; supporting-path enumeration may need more.

**M6 policy:** whether to keep depth 10 as an explicit experimental limitation or treat depth as a factor remains an owner-level design decision. Depth limits were **not** changed in the integrity remediation.

## Source complementarity

Incident coverage is partitioned at the **reference-event** level (no cross-document / cross-source incident resolution). Documents mint `DOCINC-*` identities distinct from structured `GINC-*`.

Stage B preflight replaced unsupported AFFECTS “corroboration” filler with PRODUCES corroboration and aligned unknown-lead-time gold with M4.1 (missing ≠ ambiguous).

## Extraction and construction (executed)

| Item | Value |
|---|---|
| Configuration | `X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17` |
| Documents | 110 (14 pilot cache reuse + 96 new paid) |
| Partial outcomes | 18 (preserved) |
| Cumulative estimated cost | ~USD 0.87 (ceiling USD 5) |
| Construction | `M33_E3_CONFIGURATION` + `M4_1_PROMOTION_CONTROLS` |
| Combined graph | `development/combined_graph/` |
| L2 archive | `archives/l2_extraction/` (offline replay verified) |

## Runtime vs reference isolation

| Location | Contents |
|---|---|
| `development/` | base_graph, combined_graph, documents, catalogs, provenance, construction_run |
| `reference/` | Full reference world + gold annotations |
| `structured/` | Reconstruction lineage / coverage |
| `archives/l2_extraction/` | Frozen L2 outputs + cache for offline clone |
| `reports/` | Suitability, inventory, verification, closure artifacts |

Non-oracle runtime must **not** receive gold annotations or reference-world facts as construction inputs.

## Rebuild / rematerialize (offline)

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --verify-archive-replay
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --construct --provenance --materialize
```

See [`m5_0_offline_materialization.md`](m5_0_offline_materialization.md). Test Neo4j only (`7688`).

## Known limitations

- `DOCINC-*` ≠ `GINC-*` (no event resolution)
- Partial/failed extractions remain visible
- Not all Stage A *intended* cross-source scenarios survive extraction/linking/promotion
- Default query depth 10 vs world exposure needing 11 BOM hops
- GraphRAG interfaces, embeddings, and answer generation are **out of scope** for M5.0

## M5.1 starting point

Use the combined graph + provenance as the primary development substrate for GraphRAG retrieval design (entity selection, path context, evidence packing)—without reopening M1–M4 or regenerating the world.
