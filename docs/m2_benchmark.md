# M2 — Benchmark Design and Results

Synthetic benchmark performance does **not** establish production accuracy on real enterprise data.

## Partitions

| Partition | Seed | ID prefix | Purpose |
|---|---:|---|---|
| development | 20260301 | `D` | Threshold/weight selection |
| heldout_test | 20260399 | `T` | Frozen-config evaluation |
| m1_fixture | n/a | M1 ids | Correctness / oracle checks |

Development and test worlds use disjoint supplier/facility identity spaces.

## Corruption

Documented mechanisms and approximate frequencies live in `evaluation.corruption.CORRUPTION_FREQUENCIES` (case, punctuation, accents, suffixes, abbreviations, token reorder, typos, alternative naming, missing attributes, conflicting attributes). Hard negatives and no-match records are included. Canonical answers are not encoded in source ids, row order, or matchable hidden fields.

## Metrics

See `evaluation.metrics` docstrings for ER link-level TP/FP/FN definitions, graph relationship identity, and downstream micro/macro treatment of missing incidents.

## Commands

```bash
# Materialize small M1-derived fixture CSVs
uv run --locked supply-chain-kg-benchmark write-fixture

# Generate partition metadata summaries
uv run --locked supply-chain-kg-benchmark generate

# Select and freeze thresholds on development data
uv run --locked supply-chain-kg-benchmark select

# Small fixture correctness benchmark
uv run --locked supply-chain-kg-benchmark run --partition m1_fixture

# Development evaluation with frozen configs
uv run --locked supply-chain-kg-benchmark run --partition development \
  --frozen-config benchmark_output/frozen_configurations.json

# Held-out evaluation (+ optional isolated Neo4j)
uv run --locked supply-chain-kg-benchmark run --partition heldout_test \
  --frozen-config benchmark_output/frozen_configurations.json \
  --live-neo4j

# Inspect outputs
ls benchmark_output/*/comparison_summary.json
```

Outputs are written under `benchmark_output/` (gitignored). Curated summary tables belong in the README / this document after each executed run.

## Dataset scale (executed generation)

**Development** (seed `20260301`, prefix `D`):

- 120 suppliers, 237 facilities, 220 items, 12 customers, 280 orders, 45 incidents
- 654 PRODUCES, 147 USED_IN, 59 AFFECTS
- 132 procurement vendors, 252 sites; 72 risk orgs, 69 risk facilities
- 525 identity mappings including 39 no-match records

**Held-out test** (seed `20260399`, prefix `T`): independently generated disjoint identities (130 suppliers target config; see `benchmark_output/heldout_test/run_metadata.json` for exact counts).

## Frozen matching configurations

Selected on development only (`precision_target=0.90`, met for E2–E4):

| Method | min_score | min_margin | similarity |
|---|---:|---:|---|
| E1 Exact | n/a | n/a | normalized equality |
| E2 Fuzzy | 0.70 | 0.04 | token_sort_ratio |
| E3 Multi-attribute | 0.70 | 0.05 | token_sort_ratio + default weights |
| E4 Relationship-aware | 0.70 | 0.08 | E3 + supplier context weight 0.25 |

## Held-out comparative results (executed)

| Method | ER precision | ER recall | ER F1 | Coverage | Graph F1 | Order F1 | Customer F1 | Evidence F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 1.000 | 0.556 | 0.715 | 0.515 | 0.920 | 0.701 | 0.715 | 0.691 |
| Fuzzy | 0.971 | 0.831 | 0.896 | 0.792 | 0.982 | 0.992 | 0.998 | 0.990 |
| Multi-attribute | 0.985 | 0.919 | 0.950 | 0.864 | 0.998 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.989 | 0.914 | 0.950 | 0.857 | 0.998 | 0.994 | 0.990 | 0.995 |

Oracle graph reconstruction F1 = 1.0 on all partitions. Live Neo4j held-out run: development fingerprint unchanged (42 nodes / 63 relationships); sequential test-graph isolation verified.
