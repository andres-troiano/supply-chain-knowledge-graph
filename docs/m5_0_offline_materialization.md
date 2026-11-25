# M5.0 — Offline materialization procedure

Reconstruct and materialize the M5 development graph from **versioned artifacts** with **no paid API calls** and **no OpenAI API key**.

## Required artifacts

| Path | Role |
|---|---|
| `data/m5_world/development/base_graph/` | M2 reconstructed Dataset (runtime) |
| `data/m5_world/development/item_catalog.json` | Runtime item catalog |
| `data/m5_world/development/documents/` | Frozen documents |
| `data/m5_world/archives/l2_extraction/` | Frozen L2 grounded outputs + cache |
| `data/m5_world/structured/source_coverage_manifest.json` | Coverage (for structured provenance rebuild) |
| `benchmark_output/frozen_configurations.json` | Frozen M2 E3 |
| `extraction_output/m5_full/construction_run.json` *or* rebuild via archive | Construction decisions |

Operational ledgers and `extraction_output/cache/` are **not** required.

## Safety

- Materialize **only** on isolated test Neo4j: `bolt://127.0.0.1:7688` (`neo4j-test`).
- Do **not** clear or overwrite the development database (`7687`).

```bash
docker compose --profile test up -d neo4j-test
```

## Commands

```bash
# 1–2. Verify archive replay (isolated temp cache; paid disabled)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --verify-archive-replay

# 3–5. Construct from archive + build combined provenance
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --construct --provenance

# 6–7. Materialize combined dataset + provenance on test Neo4j (clears test DB only)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize
```

One-shot (skips paid extract):

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --all --skip-extract
```

## What is reproduced

1. Structured base loaded from `development/base_graph` (or rebuilt offline from generator + frozen E3 + coverage).
2. Structured provenance from reconstruction + observable sources.
3. Documentary extraction input from `archives/l2_extraction/` (documents + cache).
4. Documentary construction under `M33_E3_CONFIGURATION` + `M4_1_PROMOTION_CONTROLS`.
5. Accepted canonical delta → `development/combined_graph/`.
6. Combined provenance → `development/provenance/`.
7. Neo4j ingest with provenance (idempotent re-ingest supported).

## Equivalence checks

Compare:

- Accepted fact IDs (`construction_run.json` / reports)
- Combined dataset entity/relationship counts
- Provenance summary counts
- Representative `CanonicalFact` IDs with both `ProvSourceRecord` and documentary `ProvDecision` support

Byte-identical Neo4j store state is **not** claimed; semantic equivalence of identities and counts is the target.

## Archive layout

See `data/m5_world/archives/l2_extraction/README.md`.
