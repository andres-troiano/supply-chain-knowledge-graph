# M5.0 — Unified GraphRAG Dataset (Stage A)

**Status:** Stage A complete (offline). Stage B (L2 extraction + combined materialization) pending owner authorization.  
**Dataset version:** `m5.0-world-1.0.0`  
**Root:** `data/m5_world/`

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
| Identity prefix | `G` (independent of `D`/`T`/`M3D`/`M3T`) |
| Suppliers / facilities / items | 40 / 62 / 200 |
| Customers / orders / incidents | 40 / 350 / 40 |
| Topology extension | `m5.0-topology-ext-1.0.0` (diamond BOM families into ordered products) |

## Topology extension

**Deficiency:** The initial Option B world had deep chains and exposure diversity, but **zero** multi-path component→order pairs (few diamonds reached ordered products).

**Change:** Deterministic diamond families (`raw → shared → {sub_a, sub_b} → finished`) attached to pending ordered finished products; ERP BOM and ground-truth USED_IN updated consistently. Historical `DEV_CONFIG` / `TEST_CONFIG` paths are untouched.

**After extension (reference):** USED_IN 207; multi-path item–order pairs ≥100; diamond patterns abundant; ordered deep dependencies increased.

## Source complementarity

`SourceCoverageManifest` withholds selected observations from structured sources while retaining them in evaluation-only reference data:

- Documentary-only PRODUCES (default 20): removed from procurement `sourcing`
- Documentary-only incidents (default 18): entire risk incident + impacts removed
- Corroboration PRODUCES (default 20): remain in structured sources and are also documented

Incident coverage is partitioned at the **reference-event** level (no cross-document incident resolution).

## Documentary corpus

- ~110 documents under `data/m5_world/development/documents/`
- Types: `risk_bulletin`, `supplier_announcement`, `incident_report`
- Deterministic templates + paraphrase families (no LLM generation)
- Gold annotations under `data/m5_world/reference/annotations/` only

## Runtime vs reference isolation

| Location | Contents |
|---|---|
| `development/` | Reconstructed `base_graph`, `item_catalog.json`, documents, runtime manifest |
| `reference/` | Full reference world, coverage manifest, annotations, eval bundle |
| `structured/` | Reconstruction report, lineage, coverage, provenance summary |
| `reports/` | Suitability, cross-source path candidates, extraction plan, review sample |

Non-oracle runtime must **not** receive: reference world CSVs, annotations, scenario labels, oracle mappings, expected final graphs, or documentary-only manifests as construction inputs.

## Pipeline preparation

- **M2 ER:** frozen `E3_multi_attribute_frozen_dev` (`benchmark_output/frozen_configurations.json`)
- **M3 linker:** `M33_E3_CONFIGURATION` (distinct from M2 E3)
- **Promotion:** `M4_1_PROMOTION_CONTROLS` (live default)
- **Extraction:** L2 few-shot frozen config; fixture demos unchanged; separate ledger `extraction_output/m5_usage_ledger.json`
- **Provenance:** `build_structured_provenance` + (Stage B) `build_documentary_provenance` + `merge_provenance_bundles`

## Rebuild

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.build --force
uv run --locked python -m supply_chain_kg.evaluation.m5_world.build --verify-repro
```

Do **not** run historical `supply-chain-kg-corpus-build` against `data/documents`.

## Stage B (not executed in Stage A)

1. Owner-authorized L2 pilot (~14 stratified docs)
2. Full L2 run on 110 documents (offline replay thereafter)
3. Non-oracle construction with M4.1 controls
4. Combined provenance materialization on test Neo4j (7688)
5. Representative Q1–Q7 + provenance smoke checks

**No paid extraction or embedding calls were made during Stage A.**

## Future evaluation world (M6)

Reuse the same generator, coverage, and template machinery with a new seed and prefix. Shared templates limit full linguistic independence; this is an accepted limitation, not a distribution-shift research programme.

## Known limitations

- Documents create `DOCINC-*` identities; they do not resolve to structured `GINC-*` incidents
- OPERATES documentary assertions are not fact-bound in current provenance builders
- Attribute corroboration does not auto-update existing structured attributes
- No M4.3 status-update vignette in this dataset
- Stage A cross-source paths are **intended**; recovery depends on Stage B extraction/construction
