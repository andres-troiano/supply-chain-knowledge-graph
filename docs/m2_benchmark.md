# M2 — Benchmark Design and Results

Synthetic benchmark performance does **not** establish production accuracy on real enterprise data.

## Evaluation architecture (important)

**Published comparative Level-3 metrics** (order / customer / evidence / alternative-source / single-source F1) are computed by **Python adjacency-based traversal** (`evaluation.reference_graph` + `evaluation.metrics.evaluate_downstream`) over:

1. the canonical **reference** dataset (expected), and  
2. each method’s **reconstructed** dataset (predicted).

Expected and predicted results share the same traversal implementation applied to **different datasets**. These metrics measure the consequences of graph reconstruction errors under the implemented query semantics. They are **not** directly measured from Neo4j Cypher.

**Live Neo4j verification** is a separate optional **implementation parity** check: each reconstructed graph is ingested into the isolated test database, and Cypher Q4–Q7 results are compared to the Python reference on that same reconstructed graph. The original live run sampled five incidents for Q4/Q5 only; the extended verifier covers all held-out incidents for Q4–Q6 and Q7 once per method.

## Partitions

| Partition | Seed | ID prefix | Purpose |
|---|---:|---|---|
| development | 20260301 | `D` | Threshold/weight selection |
| heldout_test | 20260399 | `T` | Frozen-config evaluation |
| m1_fixture | n/a | M1 ids | Correctness / oracle checks |

Development and test worlds use disjoint supplier/facility identity spaces. Shared synthetic **name-root templates** across partitions are a **distribution limitation**, not confirmed identity leakage (opaque source ids remain independent of canonical ids).

## Corruption

Documented mechanisms and approximate frequencies live in `evaluation.corruption.CORRUPTION_FREQUENCIES`. Hard negatives and no-match records are included. Canonical answers are not encoded in source ids, row order, or matchable hidden fields.

## Metrics notes

- ER link-level TP/FP/FN: see `evaluation.metrics`.
- `candidate_recall_at_1` = top-ranked candidate correctness under **exhaustive** type-compatible comparison — not blocking/candidate-generation recall.
- Graph relationship **identity** metrics use typed endpoints; **property** correctness (e.g. lead times) is evaluated separately when reported.
- Overall graph F1 includes many ERP-copied relationships; always also inspect **ER-dependent** (`PRODUCES`/`AFFECTS`) metrics.

## Commands

```bash
# Materialize small M1-derived fixture CSVs
uv run --locked supply-chain-kg-benchmark write-fixture

# Select and freeze thresholds on development data (do not overwrite casually)
uv run --locked supply-chain-kg-benchmark select

# Original held-out evaluation (Python metrics)
uv run --locked supply-chain-kg-benchmark run --partition heldout_test \
  --frozen-config benchmark_output/frozen_configurations.json

# Optional Cypher parity (writes live_neo4j_evaluation.json)
uv run --locked supply-chain-kg-benchmark run --partition heldout_test \
  --frozen-config benchmark_output/frozen_configurations.json \
  --live-neo4j --output verification_output/heldout_parity

# POST-HOC controlled context ablation (separate directory; not untouched test eval)
uv run --locked supply-chain-kg-benchmark context-ablation \
  --frozen-config benchmark_output/frozen_configurations.json \
  --output posthoc_output/context_ablation
```

## Frozen matching configurations (preserved)

Selected on development only (`precision_target=0.90`, met for E2–E4):

| Method | min_score | min_margin | Notes |
|---|---:|---:|---|
| E1 Exact | n/a | n/a | Normalized equality |
| E2 Fuzzy | 0.70 | 0.04 | Name only |
| E3 Multi-attribute | 0.70 | 0.05 | Default attribute weights |
| E4 Relationship-aware | 0.70 | 0.08 | E3 features + supplier context 0.25 |

**Independently optimized pipelines vs controlled ablation:** the original E3 vs E4 comparison differs in **both** relational context **and** `min_margin`. It is a valid comparison of configured pipelines, **not** a pure feature ablation. Post-hoc equal-policy diagnostics live under `posthoc_output/` and must not be used to retune production thresholds after inspecting held-out outcomes.

**Single-feature acceptance:** with one available attribute, the evidence factor yields `0.55 + 0.15 = 0.70`. Combined with frozen `min_score=0.70` and `min_evidence_features=1`, a perfect name-only match can be accepted without corroborating attributes (precision/coverage trade-off; not retuned here).

## Development comparative results (original, Python metrics)

| Method | ER F1 | Graph F1 | ER-dep Graph F1 | Order F1 | Customer F1 | Evidence F1 |
|---|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 0.718 | 0.919 | 0.743 | 0.560 | 0.575 | 0.590 |
| Fuzzy | 0.923 | 0.990 | 0.973 | 0.961 | 0.964 | 0.966 |
| Multi-attribute | 0.951 | 0.997 | 0.992 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.955 | 0.998 | 0.996 | 1.000 | 1.000 | 1.000 |

## Held-out comparative results (original, Python metrics)

Generator `m2-generator-1.0.0`, seed `20260399`. Artifacts under `benchmark_output/heldout_test/` (preserved).

| Method | ER P | ER R | ER F1 | Cov. | Graph F1 | ER-dep F1 | Order F1 | Cust. F1 | Evid. F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 1.000 | 0.556 | 0.715 | 0.515 | 0.920 | 0.732 | 0.701 | 0.715 | 0.691 |
| Fuzzy | 0.971 | 0.831 | 0.896 | 0.792 | 0.982 | 0.947 | 0.992 | 0.998 | 0.990 |
| Multi-attribute | 0.985 | 0.919 | 0.950 | 0.864 | 0.998 | 0.994 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.989 | 0.914 | 0.950 | 0.857 | 0.998 | 0.994 | 0.994 | 0.990 | 0.995 |

Additional held-out detail for E3 (verified against artifacts / independent recalculation):

- Supplier ER F1 ≈ 0.891; Facility ER F1 ≈ 0.985 (296 TP / 6 FP / 3 FN)
- No-match false-accept rate ≈ 0.154 (6/39)
- Graph: 7 missing PRODUCES, 1 missing AFFECTS, 0 extras
- Incident availability 49/50; unavailable `TINC-048` has empty gold pending exposure
- Q6/Q7 and fuller CSVs: regenerate into a separate verification directory with the updated exporter (do not overwrite original artifacts)

### Why E3 order/customer/evidence F1 can be 1.0 despite imperfect ER

Verified mechanisms on this synthetic world:

1. Most overall ER errors are **supplier** misses; E3 `PRODUCES`/`AFFECTS` construction depends on **facility** links.
2. Facility FPs were no-match sites **without sourcing rows** → no false production edges.
3. Missing production/incident edges were masked by **multi-source redundancy** and non-critical paths for evaluated incidents.
4. The unavailable incident contributed **no gold pending orders**, so micro-averaged set F1 did not fall.

Preserving reachable entity sets does **not** generally guarantee preserving every evidence path; on this world, evidence path sets also matched. These observations show robustness under **this** benchmark, not general operational robustness.

## E3 vs E4 interpretation

- Original table: independently optimized pipelines (context **and** margin differ).
- Audit/post-hoc attribution: several “hurt” flips (including `PS-493566`) are **acceptance-policy-only** (identical scores; E4 `min_margin=0.08`).
- True context score changes exist (e.g. `PS-773265`, `PS-898922`) where supplier context improved margins/scores.
- Controlled equal-policy ablation: `supply-chain-kg-benchmark context-ablation` → `posthoc_output/`.
