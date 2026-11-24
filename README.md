# Supply Chain Knowledge Graph — Enterprise Dependency Intelligence

Deterministic knowledge graph for multi-level supply-chain dependency analysis and disruption exposure, built with Neo4j and Cypher (no LLMs). Milestone 2 adds heterogeneous structured-source integration and entity resolution.

## Motivation

Enterprise supply networks are multi-hop dependency structures. Relational joins struggle to express variable-depth BOM traversal and evidence paths clearly. This project builds an independently useful labeled property graph that can answer dependency and exposure questions with auditable graph traversal, then support richer integration, extraction, provenance, and GraphRAG evaluation.

## Business problem

When a production facility is disrupted, which products, pending customer orders, and customers are **potentially structurally exposed**, and through which dependency paths? Which items have known alternative production sources that are unaffected by the same incident?

**M2 research question:** How do different entity resolution strategies affect the correctness and operational usefulness of an integrated enterprise knowledge graph?

## Current milestone scope

### M1 — Knowledge Graph Foundation (complete)

- Domain model, synthetic dataset, Pydantic + dataset validation
- Neo4j ingestion (idempotent upsert) and competency queries Q1–Q7
- SQLite relational baseline for pending-order exposure
- Isolated Neo4j integration tests with fail-closed destructive guards

### M2 — Data Integration & Entity Resolution (implemented)

- Three complementary structured sources: ERP (master), Procurement, Risk
- Schema mapping adapters and opaque external identifiers
- Entity linking for Supplier and Facility (exact, fuzzy, multi-attribute, relationship-aware + oracle control)
- Explicit `accepted` / `ambiguous` / `unresolved` decisions with evidence
- Canonical reconstruction into the existing M1 domain model (quarantine on conflicts / unresolved endpoints)
- Reproducible synthetic benchmark with development / held-out partitions
- Three-level evaluation: entity resolution, graph reconstruction, downstream queries
- Isolated Neo4j experimental evaluation; development DB preserved

### Not implemented (later milestones)

- Document extraction (M3), full provenance (M4), GraphRAG / LLMs (M5)
- Formal RDF/OWL/SHACL/SPARQL (M7)
- Embedding / supervised matchers, entity clustering, collective ER

## Architecture overview

```text
Heterogeneous structured sources (ERP / Procurement / Risk)
    → Source adapters + schema mapping
    → Entity linking (Supplier, Facility) → resolution decisions
    → Canonical relationship construction (+ quarantine)
    → M1 Dataset validation
    → Neo4j upsert (constraints + single write transaction)
    → Parameterized Cypher competency queries (Q1–Q7)

Parallel: SQLite recursive CTE baseline for Q4 comparison
Benchmark: generator → frozen configs → ER / graph / downstream metrics
```

Neo4j runs in Docker. The Python application runs locally via `uv`.

## Technology stack

| Component | Choice |
|---|---|
| Python | 3.12 (pinned in `.python-version`) |
| Packaging | `uv` + `pyproject.toml` + `uv.lock` |
| Graph DB | Neo4j Community `5.26.4` (Docker Compose) |
| Driver | Official `neo4j` Python driver |
| Validation | Pydantic v2 |
| Fuzzy matching | RapidFuzz |
| Tests | Pytest |
| Relational baseline | SQLite |

## Repository structure

```text
supply-chain-knowledge-graph/
├── data/synthetic/                 # M1 canonical CSV dataset
├── data/heterogeneous/m1_fixture/  # M1-derived ERP/Procurement/Risk CSVs
├── docs/
│   ├── domain_model.md
│   ├── synthetic_dataset.md
│   ├── data_integration.md
│   ├── entity_resolution.md
│   └── m2_benchmark.md
├── src/supply_chain_kg/
│   ├── (M1 modules)
│   ├── integration/                # source schemas, adapters, reconstruction
│   ├── entity_resolution/          # normalization, scoring, matchers, policy
│   └── evaluation/                 # generator, metrics, benchmark, oracle
└── tests/unit/ + tests/integration/
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker Engine + Docker Compose
- Ports `7474`/`7687` free for development Neo4j; `7475`/`7688` for the test instance

## Setup

```bash
uv sync --locked
cp .env.example .env
docker compose up -d
docker compose ps
uv run --locked supply-chain-kg ping
```

## M1 usage

```bash
uv run --locked supply-chain-kg ingest
uv run --locked supply-chain-kg query q4 --incident-id INC-001
uv run --locked supply-chain-kg relational --incident-id INC-001
```

## M2 usage

```bash
# Ordinary integration on the M1-derived fixture (deployable matchers E1–E4 only)
uv run --locked supply-chain-kg integrate-fixture --method E1

# EVALUATION-ONLY oracle reconstruction
uv run --locked supply-chain-kg evaluate-oracle-fixture

# Materialize fixture CSVs / select frozen configs / run benchmarks
uv run --locked supply-chain-kg-benchmark write-fixture
uv run --locked supply-chain-kg-benchmark select
uv run --locked supply-chain-kg-benchmark run --partition m1_fixture
uv run --locked supply-chain-kg-benchmark run --partition heldout_test \
  --frozen-config benchmark_output/frozen_configurations.json

# Optional Cypher parity check (isolated test Neo4j; not the comparative metric source)
uv run --locked supply-chain-kg-benchmark run --partition heldout_test \
  --frozen-config benchmark_output/frozen_configurations.json \
  --live-neo4j --output verification_output/heldout_parity

# POST-HOC controlled E3/E4 context ablation (separate outputs)
uv run --locked supply-chain-kg-benchmark context-ablation \
  --output posthoc_output/context_ablation
```

Machine-readable outputs land in `benchmark_output/` (gitignored). Do not overwrite original frozen configs or original held-out artifacts when re-running diagnostics.

### How Level-3 metrics are computed

Published order / customer / evidence (and related) F1 scores are **Python reference traversals** over reconstructed datasets versus the canonical reference graph. Expected and predicted outcomes share the same traversal code on different data. Live Neo4j Q4–Q7 checks are a **separate parity** verification against that Python reference on the reconstructed graph—not the source of the comparative table.

### Held-out comparative results (original executed Python metrics)

Frozen configs selected on development only (`precision_target=0.90`). Generator `m2-generator-1.0.0`, test seed `20260399`.

| Method | ER precision | ER recall | ER F1 | Coverage | Graph F1 | Order F1 | Customer F1 | Evidence F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 1.000 | 0.556 | 0.715 | 0.515 | 0.920 | 0.701 | 0.715 | 0.691 |
| Fuzzy | 0.971 | 0.831 | 0.896 | 0.792 | 0.982 | 0.992 | 0.998 | 0.990 |
| Multi-attribute | 0.985 | 0.919 | 0.950 | 0.864 | 0.998 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.989 | 0.914 | 0.950 | 0.857 | 0.998 | 0.994 | 0.990 | 0.995 |

Original E3 vs E4 compares **independently optimized** pipelines (relational context **and** different `min_margin`). It is not a pure context ablation; see [`docs/m2_benchmark.md`](docs/m2_benchmark.md) for attribution, E3 masking analysis, and post-hoc diagnostics. Synthetic results do not establish production accuracy.

Oracle reconstructed the in-scope graph with relationship F1 = 1.0 on fixture, development, and held-out partitions.

## Testing

```bash
# Unit tests (no Neo4j)
uv run --locked pytest tests/unit -q

# Integration tests (isolated Neo4j on port 7688)
docker compose --profile test up -d neo4j-test
uv run --locked pytest tests/integration -q
docker compose stop neo4j-test

uv run --locked pytest -q
```

Destructive cleanup uses `supply_chain_kg.safety.clear_test_graph` (fail-closed). Do **not** run `docker compose --profile test down -v`.

## Database safety (M2 experiments)

Live Neo4j parity runs **only** against `sckg-neo4j-test` (`bolt://127.0.0.1:7688`), sequentially clearing between methods via fail-closed guards. Development graphs are fingerprinted with a deterministic **full-content** digest (nodes, properties, typed relationships, relationship properties)—not merely sample ids.

## Documentation

- Domain model: [`docs/domain_model.md`](docs/domain_model.md)
- M1 dataset & ground truth: [`docs/synthetic_dataset.md`](docs/synthetic_dataset.md)
- M2 integration: [`docs/data_integration.md`](docs/data_integration.md)
- M2 entity resolution: [`docs/entity_resolution.md`](docs/entity_resolution.md)
- M2 benchmark: [`docs/m2_benchmark.md`](docs/m2_benchmark.md)

## Current limitations

- Upsert-only ingestion (no deletion sync)
- Conservative ownership conflict rejection / quarantine
- Exhaustive candidate generation (fine at current scale)
- Scores are not calibrated match probabilities
- Structural exposure ≠ confirmed operational impact
- Synthetic data only

## Future milestones

- M3 — Knowledge extraction from documents
- M4 — Provenance, validation, knowledge maintenance
- M5 — GraphRAG and AI-assisted retrieval
- M6 — Comparative evaluation & failure analysis (expanded)
- M7 — RDF / OWL / SHACL / SPARQL (optional)
