# Supply Chain Knowledge Graph — Enterprise Dependency Intelligence

Deterministic knowledge graph for multi-level supply-chain dependency analysis and disruption exposure, built with Neo4j and Cypher (no LLMs).

## Motivation

Enterprise supply networks are multi-hop dependency structures. Relational joins struggle to express variable-depth BOM traversal and evidence paths clearly. This project builds an independently useful labeled property graph that can answer dependency and exposure questions with auditable graph traversal, then (in later milestones) support richer integration, extraction, provenance, and GraphRAG evaluation.

## Business problem

When a production facility is disrupted, which products, pending customer orders, and customers are **potentially structurally exposed**, and through which dependency paths? Which items have known alternative production sources that are unaffected by the same incident?

## Current milestone scope (M1)

**Implemented**

- Domain model for suppliers, facilities, items, BOMs, customers, orders, incidents
- Synthetic deterministic dataset with documented ground truth
- Pydantic validation + Neo4j ingestion (idempotent upsert)
- Seven competency Cypher queries with Python API and CLI
- Unit tests (no Neo4j) and integration tests (isolated Neo4j)
- SQLite relational baseline for pending-order exposure (Q4-equivalent)
- Domain, dataset, and operator documentation

**Not implemented (later milestones)**

- Entity resolution, document extraction, provenance systems
- Formal RDF/OWL/SHACL/SPARQL ontologies
- GraphRAG / LLMs / embeddings

## Architecture overview

```text
CSV synthetic data
    → Pydantic load + dataset validation
    → Neo4j upsert (constraints + single write transaction)
    → Parameterized Cypher competency queries (Q1–Q7)
    → CLI / pytest

Parallel: SQLite recursive CTE baseline for Q4 comparison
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
| Tests | Pytest |
| Relational baseline | SQLite |

## Repository structure

```text
supply-chain-knowledge-graph/
├── README.md
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
├── .python-version
├── .env.example
├── data/synthetic/          # CSV source dataset
├── docs/
│   ├── domain_model.md
│   └── synthetic_dataset.md
├── queries/
│   ├── constraints.cypher
│   └── dependency_queries.cypher
├── src/supply_chain_kg/
│   ├── config.py
│   ├── models.py
│   ├── dataset.py
│   ├── validation.py
│   ├── database.py
│   ├── ingestion.py
│   ├── queries.py
│   ├── relational_baseline.py
│   └── cli.py
└── tests/
    ├── fixtures/ground_truth.py
    ├── unit/
    └── integration/
```

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker Engine + Docker Compose
- Ports `7474`/`7687` free for development Neo4j; `7475`/`7688` for the test instance

## Setup

```bash
# Reproduce the Python environment
uv sync --locked

# Configure environment
cp .env.example .env

# Start development Neo4j
docker compose up -d

# Wait until healthy
docker compose ps
# or:
docker inspect --format='{{.State.Health.Status}}' sckg-neo4j-dev
```

Verify Bolt connectivity:

```bash
uv run --locked supply-chain-kg ping
```

## Ingest the dataset

```bash
uv run --locked supply-chain-kg ingest
```

Repeated ingestion of the unchanged dataset is idempotent (no duplicate nodes/relationships). Ingestion is upsert-only: records removed from source files are **not** deleted from Neo4j in M1.

## Example queries

```bash
# Q1 — items produced by Stuttgart plant
uv run --locked supply-chain-kg query q1 --facility-id FAC-001

# Q2 — direct parents of Pressure Sensor
uv run --locked supply-chain-kg query q2 --item-id ITM-004

# Q3 — transitive dependents of Pressure Sensor
uv run --locked supply-chain-kg query q3 --item-id ITM-004

# Q4 — pending orders exposed to INC-001
uv run --locked supply-chain-kg query q4 --incident-id INC-001

# Q5 — customer exposure + evidence paths
uv run --locked supply-chain-kg query q5 --incident-id INC-001

# Q6 — alternative unaffected producers
uv run --locked supply-chain-kg query q6 --incident-id INC-001

# Q7 — single-source items
uv run --locked supply-chain-kg query q7
```

### Example results (INC-001)

After ingesting the synthetic dataset, Q4 returns pending orders:

`ORD-001`, `ORD-002`, `ORD-003`, `ORD-008`, `ORD-010`

Q5 unique exposed customers:

`CUS-001`, `CUS-002`, `CUS-003`, `CUS-005` (`CUS-004` unaffected)

Representative evidence path:

```text
INC-001 → FAC-001 → ITM-001 → ITM-009 → ITM-012 → ORD-001 → CUS-001
```

Q6 reports `FAC-002` as a known alternative for `ITM-002`, and no known unaffected alternatives for `ITM-001`, `ITM-007`, and `ITM-009`.

`INC-003` (labor strike at both Meridian facilities) preserves the same pending-order exposure as `INC-001` for this corpus, but Q6 reports **no** unaffected alternative for `ITM-002` because both `FAC-001` and `FAC-002` are affected.

Full ground truth: [`docs/synthetic_dataset.md`](docs/synthetic_dataset.md).

## Neo4j Browser

Open [http://127.0.0.1:7474](http://127.0.0.1:7474) (user `neo4j`, password from `.env`).

Example Browser query:

```cypher
MATCH path = (inc:Incident {id:'INC-001'})-[:AFFECTS]->(:Facility)
  -[:PRODUCES]->(:Item)-[:USED_IN*0..5]->(:Item)-[:REQUIRED_BY]->(o:Order {status:'pending'})
RETURN path LIMIT 25;
```

## Stop services (keep data)

```bash
# Stop all Compose services for this project; named volumes are retained
docker compose stop

# Stop only the test service; development Neo4j and all volumes remain
docker compose stop neo4j-test
```

Removing containers without deleting volumes:

```bash
docker compose down                 # removes containers for default services; keeps volumes
docker compose rm -f neo4j-test     # remove stopped test container only; keeps volumes
```

**Do not** use `docker compose --profile test down -v` to “clean up tests”.
With the `test` profile enabled, Compose also activates the default `neo4j`
development service, so `down -v` would delete **development** volumes as well
as test volumes.

Optional destructive removal of **test data only** (explicit, manual):

```bash
docker compose stop neo4j-test
docker compose rm -f neo4j-test
# Verify the volume name before deletion, e.g.:
docker volume ls | grep neo4j_test_data
# Only after confirming the name is the test volume for this project:
# docker volume rm <exact_test_volume_name>
```

## Testing

### Unit tests (no Neo4j)

```bash
uv run --locked pytest tests/unit -q
```

### Integration tests (isolated Neo4j on port 7688)

```bash
# Start test database only (separate volume + credentials; no image pull if local)
docker compose --profile test up -d neo4j-test

# Wait until healthy, then run
uv run --locked pytest tests/integration -q

# Stop test service; retain the test volume for faster restarts
docker compose stop neo4j-test
```

Destructive graph cleanup inside tests runs only through a fail-closed safety
gate (`supply_chain_kg.safety.clear_test_graph`): exact local URI
`bolt://127.0.0.1:7688` (or `localhost`), database `neo4j`, plus Docker
confirmation that container `sckg-neo4j-test` publishes host port 7688 and
mounts a `neo4j_test_data` volume. Development port `7687` is rejected.
If the test instance is down, those tests are **skipped** with an explicit
reason — not silently treated as passed verification of Neo4j behavior.

Run everything:

```bash
uv run --locked pytest -q
```

## Relational baseline

SQLite recursive CTE equivalent of Q4:

```bash
uv run --locked supply-chain-kg relational --incident-id INC-001
```

See comparison notes below. Implementation: `src/supply_chain_kg/relational_baseline.py`.

### Graph vs relational (illustrative)

| Concern | Graph (Neo4j) | Relational (SQLite CTE) |
|---|---|---|
| Multi-hop BOM | Variable-length `USED_IN` paths | Recursive CTE |
| Evidence paths | First-class path values | Requires extra path-array bookkeeping |
| Readability for dependency Qs | Often more direct | Verbose joins / recursion |
| Tabular reporting / BI | Possible via export | Often preferable |
| When relational may suffice | — | Fixed shallow depth, strong SQL tooling, no path evidence needed |

No performance superiority is claimed without measurement.

## Current limitations

- Upsert-only ingestion (no deletion sync of removed source rows)
- Conflicting order/facility ownership changes are **rejected** (no automatic edge rewrite)
- Structural exposure ≠ confirmed operational impact
- Traversal depth default/limit: 10 (`MAX_TRAVERSAL_DEPTH` / `--max-depth`); results are exhaustive only within that bound
- Community Edition constraints only (uniqueness)
- Synthetic data only
- Executable Cypher lives in Python; `queries/*.cypher` files are illustrative defaults

## Future milestones

- M2 — Data integration and entity resolution
- M3 — Knowledge extraction from documents
- M4 — Provenance, validation, knowledge maintenance
- M5 — GraphRAG and AI-assisted retrieval
- M6 — Comparative evaluation and failure analysis
- M7 — RDF / OWL / SHACL / SPARQL (optional)

## Documentation

- Domain model: [`docs/domain_model.md`](docs/domain_model.md)
- Dataset & ground truth: [`docs/synthetic_dataset.md`](docs/synthetic_dataset.md)
- Cypher reference copies: [`queries/`](queries/)
