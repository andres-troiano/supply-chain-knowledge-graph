# Supply Chain Knowledge Graph — Enterprise Dependency Intelligence

Deterministic knowledge graph for multi-level supply-chain dependency analysis and disruption exposure, built with Neo4j and Cypher. Milestone 2 adds heterogeneous structured-source integration and entity resolution. Milestone 3.1 freezes the document corpus and assertion model. Milestone 3.2 adds rule/LLM/oracle knowledge extraction and document-local evaluation (**no document-derived graph writes yet**).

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

### M3.1 — Document Corpus & Assertion Model (v1.1 frozen)

- Typed document, mention, incident-event, assertion, and evidence models
- Polarity / modality / temporal scope / **source stance** as separate dimensions
- Typed PRODUCES attributes; cessation and corroboration policies documented
- Fixture, development, and held-out partitions with gold annotations
- Base vs expected-final graphs; integrity hashes; **FREEZE.json** overwrite protection
- Corpus validation, statistics, and inspection CLI

### M3.2 — Knowledge Extraction (implemented; frozen L2)

- Raw → grounded extraction contracts with deterministic evidence alignment
- X0 oracle (evaluation-only), X1 rule baseline, X2 OpenAI structured extraction
- Versioned L1 zero-shot and L2 few-shot prompts; local cache + USD spend ledger
- Document-local mention/event/assertion evaluation (raw vs grounded)
- CLI: `supply-chain-kg-extract` (fixture/development only; held-out refused)
- See [`docs/knowledge_extraction.md`](docs/knowledge_extraction.md)

### M3.3 — Knowledge Construction (implemented)

- Document-local grouping, M2-based Supplier/Facility linking, deterministic Item linking
- Canonical incident identities, validation, batch conflicts, promotion policy
- Accepted dataset deltas + M1 validation; optional isolated test Neo4j materialization
- CLI: `supply-chain-kg-construct` (X0–X4; held-out refused)
- See [`docs/knowledge_construction.md`](docs/knowledge_construction.md)

### M3.4 — End-to-End Evaluation (complete)

- Frozen protocol: `configs/m3.4_evaluation_protocol.json` (immutable SHA preserved)
- Phase B authorization: `configs/m3.4_phase_b_authorization.json` (separate from experimental settings)
- Matrix B0/X0–X4, dual references A/B, Q4–Q7, ablations, domain counterfactuals, Neo4j parity
- CLI: `supply-chain-kg-e2e`
- See [`docs/m3_end_to_end_evaluation.md`](docs/m3_end_to_end_evaluation.md)

### M3.5a — Independent Audit & Remediation (complete; documented limitations)

- Audit verdict: **PASS WITH DOCUMENTED LIMITATIONS** (`m3_5a_audit/report/`)
- Bounded remediations (F7 construction 1.2.0 post-hoc, F1/F9/F2/F8/F11); original M3.4 results remain primary
- Human semantic review **deferred** (14-claim sample + supplemental pack prepared; no owner labels)
- See `m3_5a_remediation/M3_5a_REMEDIATION_CLOSURE_REPORT.md`

### M3.5b — Architecture Retrospective (complete)

- Owner design conclusions and reduced M4 scope: [`docs/architecture_retrospective_m3.md`](docs/architecture_retrospective_m3.md)

### M4.1 — Partial Knowledge (complete; pending owner review)

- Optional canonical `Incident.type` / `start_date` / `status` and `PRODUCES.lead_time_days`
- Descriptive incompleteness separated from semantic acceptance; no fabricated defaults
- Original extracted event descriptions preserved on document-derived incidents
- Closure: [`docs/m4_1_closure_report.md`](docs/m4_1_closure_report.md)

### M4.2 — Persistent Assertions & Provenance (complete; pending owner review)

- Hybrid Neo4j layer: direct canonical relationships + selectively reified `CanonicalFact` / `AttributeFact`
- Documentary assertions, construction decisions, and structured M2 source-record lineage
- Attribute-level vs relationship-level evidence; atomic idempotent ingest
- Retrieval helpers for future GraphRAG (no answer generation in M4.2)
- Architecture: [`docs/provenance.md`](docs/provenance.md) · Closure: [`docs/m4_2_closure_report.md`](docs/m4_2_closure_report.md)

### M4.3 — Basic Update & Verification (complete; pending owner review)

- Authorized `update_incident_status` for enrichment (unknown→known) and revision (known→known)
- Explicit identity, evidence, authorization, and expected-status precondition
- Ordinary ingest rejects incompatible known→known status overwrites
- Prior AttributeFacts retained; current support is value-specific
- Closure: [`docs/m4_3_closure_report.md`](docs/m4_3_closure_report.md)

### M5.0 — Unified GraphRAG Dataset (complete)

- Shared development world (`G*` identities) combining M2 structured sources and M3-style documents
- Source complementarity, topology enrichment for converging paths, 110 deterministic documents
- Full L2 extraction (`X2:L2-few-shot-v1:gpt-5.4-mini-2026-03-17`), non-oracle construction, combined provenance
- Frozen offline L2 archive under `data/m5_world/archives/l2_extraction/`
- Dataset root: `data/m5_world/` · Docs: [`docs/m5_0_dataset.md`](docs/m5_0_dataset.md) · Closure: [`docs/m5_0_closure_report.md`](docs/m5_0_closure_report.md)
- Offline rematerialization: [`docs/m5_0_offline_materialization.md`](docs/m5_0_offline_materialization.md)
- **Does not implement GraphRAG** (retrieval / generation deferred to M5)

### M5.1 — Graph Retrieval Foundation (complete; pending owner review)

- Deterministic structured retrieval over the frozen M5.0 graph (entity-by-ID + Q1–Q7)
- Typed `RetrievalResult` contract: request / answer / context / coverage
- Answer computation independent of explanatory context limits
- Bounded multi-source BOM BFS for explanatory paths; provenance enrichment reused from M4.2
- Docs: [`docs/m5_1_graph_retrieval.md`](docs/m5_1_graph_retrieval.md) · Closure: [`docs/m5_1_closure_report.md`](docs/m5_1_closure_report.md)
- **Does not implement** NL query interpretation, embeddings, Text-to-Cypher, or LLM generation

### M5.2 — Controlled Text-to-Cypher (complete; pending owner review)

- Dynamic Cypher generation with structured abstention; restricted-subset validation; EXPLAIN read-only checks
- Known-entity + lexical candidate modes; M5.1 `RetrievalResult` integration; ≤1 repair
- Server-side read-only verified on disposable test Neo4j; authorized 14-question real-model pilot executed
- Docs: [`docs/m5_2_text_to_cypher.md`](docs/m5_2_text_to_cypher.md) · Closure: [`docs/m5_2_closure_report.md`](docs/m5_2_closure_report.md) · Pilot: [`docs/m5_2_pilot_proposal.md`](docs/m5_2_pilot_proposal.md)

### M5.3 — Semantic GraphRAG (complete; pending owner review)

- Entity (341) + assertion (139) indexing; exact cosine (NumPy); controlled + real (`text-embedding-3-small`) indexes
- Epistemic seed mapping; multi-seed M5.1 expansion; `RetrievalResult` strategy `semantic_graphrag`
- Bounded real-embedding/LLM pilot executed (12 questions; offline replay artifacts)
- Docs: [`docs/m5_3_semantic_graphrag.md`](docs/m5_3_semantic_graphrag.md) · Closure: [`docs/m5_3_closure_report.md`](docs/m5_3_closure_report.md) · Artifacts: `artifacts/m5_3_pilot/`

### M5.4 — Question Answering (complete; pending owner review)

- Explicit-strategy QA over structured / Text-to-Cypher / semantic GraphRAG
- NL selection of predefined M5.1 operations; deterministic context assembly + references
- Shared grounded answer generation; deterministic validation/rendering; authorized real-model pilot executed
- Docs: [`docs/m5_4_question_answering.md`](docs/m5_4_question_answering.md) · Closure: [`docs/m5_4_closure_report.md`](docs/m5_4_closure_report.md) · Artifacts: `artifacts/m5_4_pilot/`

### Next milestones (reduced scope)

| Milestone | Objective | Status |
|---|---|---|
| **M4.1** | Partial Knowledge (optional descriptive attrs where appropriate) | Complete (pending owner review) |
| **M4.2** | Persistent Assertions & Provenance | Complete (pending owner review) |
| **M4.3** | Basic Update & Verification (narrow controlled update) | Complete (pending owner review) |
| **M5.0** | Unified GraphRAG dataset (compatibility, scale, depth, diversity) | **Complete** |
| **M5.1** | Graph retrieval foundation (deterministic structured retrieval) | **Complete** (pending owner review) |
| **M5.2** | Controlled Text-to-Cypher | **Complete** (pending owner review) |
| **M5.3** | Semantic retrieval + typed graph expansion | **Complete** (pending owner review) |
| **M5.4** | NL integration + grounded answer generation | **Complete** (pending owner review) |
| **M6** | Comparative evaluation of GraphRAG vs simpler baselines | **Complete** (pending owner review) |
| **M7** | Bounded semantic-ontology learning (RDF/RDFS/OWL/SPARQL/SHACL/PROV-O subset) | Next planned milestone |

**M4 required vs deferred:** see the retrospective §4–§6. M4 is **not** a general knowledge-management, event-sourcing, or authority-engine rewrite.

## Architecture overview

```text
Heterogeneous structured sources (ERP / Procurement / Risk)
    → Source adapters + schema mapping
    → Entity linking (Supplier, Facility) → resolution decisions
    → Canonical relationship construction (+ quarantine)
    → M1 Dataset validation
    → Neo4j upsert (constraints + single write transaction)
    → Parameterized Cypher competency queries (Q1–Q7)

M3.2: documents → rule/LLM/oracle extraction → grounded assertions → extraction metrics
M3.3: grounded assertions → linking / promotion → validated canonical delta
       → optional test-DB Neo4j materialization (dev graph untouched)
M4.2: ProvenanceBundle → atomic Neo4j write with Dataset
       → ProvDocument / ProvAssertion / ProvDecision / CanonicalFact / AttributeFact / ProvSourceRecord
       → retrieval helpers (relationship / attribute / non-accepted / path)
M4.3: update_incident_status → authorized enrichment/revision of Incident.status
       → expected-status precondition; AttributeFact + update decision metadata
Parallel: SQLite recursive CTE baseline for Q4 comparison
M2 benchmark: generator → frozen configs → ER / graph / downstream metrics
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
| LLM extraction | Official OpenAI Python SDK (Responses API) |
| Tests | Pytest |
| Relational baseline | SQLite |

## Repository structure

```text
supply-chain-knowledge-graph/
├── data/synthetic/                 # M1 canonical CSV dataset
├── data/heterogeneous/m1_fixture/  # M1-derived ERP/Procurement/Risk CSVs
├── data/documents/                 # M3.1 fixture / development / held-out corpus
├── docs/
│   ├── domain_model.md
│   ├── m3_design.md
│   ├── architecture_retrospective_m3.md  # M3.5b (reduced M4 roadmap)
│   ├── assertion_model.md
│   ├── document_corpus.md
│   └── ...
├── src/supply_chain_kg/
│   ├── knowledge_extraction/       # M3 models, grounding, rules, LLM
│   ├── knowledge_construction/     # M3.3 linking / promotion / materialization
│   ├── provenance/                 # M4.2 hybrid assertions & lineage
│   ├── retrieval/                  # M5.1 structured retrieval foundation
│   ├── text_to_cypher/             # M5.2 controlled Text-to-Cypher
│   ├── semantic/                   # M5.3 semantic GraphRAG
│   ├── qa/                         # M5.4 question answering
│   ├── integration/                # M2 source schemas, adapters, reconstruction
│   ├── entity_resolution/          # M2 matching
│   └── evaluation/
│       ├── document_corpus/        # M3.1 annotations, validation, build
│       ├── extraction/             # M3.2 oracle, metrics, benchmark CLI
│       ├── construction/           # M3.3 construction evaluation
│       └── e2e/                    # M3.4 end-to-end evaluation
├── configs/m3.4_evaluation_protocol.json
├── extraction_output/              # gitignored run artifacts / cache / ledger
├── m3_benchmark_output/            # gitignored M3.4 artifacts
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

## M3.1 usage

```bash
# Validate documents, annotations, evidence offsets, and graphs
uv run --locked supply-chain-kg corpus validate

# Corpus statistics (computed from artifacts)
uv run --locked supply-chain-kg corpus stats

# Inspect a fixture example (add --with-annotations for gold)
uv run --locked supply-chain-kg corpus inspect \
  --partition fixture --document-id FXDOC01 --with-annotations

# Verify document + integrity hashes
uv run --locked supply-chain-kg corpus verify-hashes

# Rebuild only into a separate directory (active corpus is frozen)
uv run --locked supply-chain-kg-corpus-build --root /tmp/m3-corpus-rebuild --no-freeze
```

Active corpus version: `m3.1-corpus-1.1.0`. Overwriting the frozen tree requires an explicit `--allow-replace-frozen` flag (backup written first).

## M3.2 usage

```bash
# Integrity + offline extractors (no paid API)
uv run --locked supply-chain-kg-extract verify-integrity
uv run --locked supply-chain-kg-extract run --extractor oracle --partition fixture --run-name oracle_fixture
uv run --locked supply-chain-kg-extract run --extractor rules --partition development --run-name rules_development
uv run --locked supply-chain-kg-extract inspect --extractor rules --partition fixture --document-id FXDOC09 --with-gold

# Paid-run estimate only (still no API call)
uv run --locked supply-chain-kg-extract estimate --prompt L1-zero-shot-v1 --partition development

# Authorized paid LLM runs require OPENAI_API_KEY and --allow-paid-api
# uv run --locked supply-chain-kg-extract run --extractor llm --prompt L1-zero-shot-v1 \
#   --partition development --allow-paid-api --mode paid
```

Held-out extraction is refused by default. Details: [`docs/knowledge_extraction.md`](docs/knowledge_extraction.md).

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

### Reader-facing records

- M6 experimental design: [`docs/m6_experimental_design.md`](docs/m6_experimental_design.md)
- M6 scientific closure: [`docs/m6_closure_report.md`](docs/m6_closure_report.md)
- M6.2 primary execution: [`docs/m6_2_comparative_execution_report.md`](docs/m6_2_comparative_execution_report.md)
- M5.4 question answering / closure: [`docs/m5_4_question_answering.md`](docs/m5_4_question_answering.md), [`docs/m5_4_closure_report.md`](docs/m5_4_closure_report.md)

### Supplementary scientific records

- M6.0 execution plan: [`docs/m6_0_execution_plan.md`](docs/m6_0_execution_plan.md)
- M6.1 construction and benchmark freeze: [`docs/m6_1_stage_a_report.md`](docs/m6_1_stage_a_report.md), [`docs/m6_1_stage_b_report.md`](docs/m6_1_stage_b_report.md), [`docs/m6_1_benchmark_review.md`](docs/m6_1_benchmark_review.md), [`docs/m6_1_benchmark_review_delta.md`](docs/m6_1_benchmark_review_delta.md), [`docs/m6_1_closure_report.md`](docs/m6_1_closure_report.md)
- M6.2 baseline readiness: [`docs/m6_2_baseline_readiness_report.md`](docs/m6_2_baseline_readiness_report.md)
- Earlier milestone documentation listed below remains available at the existing paths.

### Milestone documentation

- Domain model: [`docs/domain_model.md`](docs/domain_model.md)
- M1 dataset & ground truth: [`docs/synthetic_dataset.md`](docs/synthetic_dataset.md)
- M2 integration: [`docs/data_integration.md`](docs/data_integration.md)
- M2 entity resolution: [`docs/entity_resolution.md`](docs/entity_resolution.md)
- M2 benchmark: [`docs/m2_benchmark.md`](docs/m2_benchmark.md)
- M3 architecture: [`docs/m3_design.md`](docs/m3_design.md)
- Assertion model: [`docs/assertion_model.md`](docs/assertion_model.md)
- Document corpus: [`docs/document_corpus.md`](docs/document_corpus.md)
- Knowledge extraction (M3.2): [`docs/knowledge_extraction.md`](docs/knowledge_extraction.md)
- Knowledge construction (M3.3 / M4.1): [`docs/knowledge_construction.md`](docs/knowledge_construction.md)
- Provenance (M4.2 / M4.3): [`docs/provenance.md`](docs/provenance.md)
- M4.1 / M4.2 / M4.3 closure: [`docs/m4_1_closure_report.md`](docs/m4_1_closure_report.md), [`docs/m4_2_closure_report.md`](docs/m4_2_closure_report.md), [`docs/m4_3_closure_report.md`](docs/m4_3_closure_report.md)
- M5.0 dataset / offline materialization / closure: [`docs/m5_0_dataset.md`](docs/m5_0_dataset.md), [`docs/m5_0_offline_materialization.md`](docs/m5_0_offline_materialization.md), [`docs/m5_0_closure_report.md`](docs/m5_0_closure_report.md)
- M5.1 graph retrieval / closure: [`docs/m5_1_graph_retrieval.md`](docs/m5_1_graph_retrieval.md), [`docs/m5_1_closure_report.md`](docs/m5_1_closure_report.md)
- M5.2 Text-to-Cypher / pilot / closure: [`docs/m5_2_text_to_cypher.md`](docs/m5_2_text_to_cypher.md), [`docs/m5_2_pilot_proposal.md`](docs/m5_2_pilot_proposal.md), [`docs/m5_2_closure_report.md`](docs/m5_2_closure_report.md)
- M5.3 semantic GraphRAG / pilot / closure: [`docs/m5_3_semantic_graphrag.md`](docs/m5_3_semantic_graphrag.md), [`docs/m5_3b_pilot_proposal.md`](docs/m5_3b_pilot_proposal.md), [`docs/m5_3_closure_report.md`](docs/m5_3_closure_report.md)
- M5.4 question answering / pilot / closure: [`docs/m5_4_question_answering.md`](docs/m5_4_question_answering.md), [`docs/m5_4b_pilot_proposal.md`](docs/m5_4b_pilot_proposal.md), [`docs/m5_4_closure_report.md`](docs/m5_4_closure_report.md)
- M6 design / closure: [`docs/m6_experimental_design.md`](docs/m6_experimental_design.md), [`docs/m6_closure_report.md`](docs/m6_closure_report.md)

### M6 comparative findings

M6 evaluated five architectures on a frozen 40-question primary benchmark and a separately reported ten-question expansion subset. The primary totals were A 19/40, B 17/40, C1 8/40, C2 17/40, and C3 22/40. These results do not establish a universal architecture ranking. Construction helped some identity and lookup tasks and lost some narrative detail. Graph computation helped selected structural and mixed semantic-structural questions. C1 left 28 questions unsupported. On the expansion subset, full C3 succeeded on six questions that the seed-local condition failed; S01, S02, and S06 are the clearest structural-computation cases. The expansion subset is not a general question population. M7 semantic ontologies are the next planned milestone.

## Current limitations

- Upsert-only ingestion (no deletion sync)
- Conservative ownership conflict rejection / quarantine
- Exhaustive candidate generation (fine at current scale)
- Scores are not calibrated match probabilities
- Structural exposure ≠ confirmed operational impact
- Synthetic data only

## Future milestones

Authoritative roadmap: [`docs/architecture_retrospective_m3.md`](docs/architecture_retrospective_m3.md) §7.

- **M4** (reduced): M4.1 Partial Knowledge → M4.2 Persistent Assertions & Provenance → M4.3 Basic Update & Verification
- **M5.0** — Unified GraphRAG dataset (complete)
- **M5.1** — Deterministic graph retrieval foundation (complete; pending owner review)
- **M5.2** — Controlled Text-to-Cypher (complete; pending owner review)
- **M5.3** — Semantic GraphRAG (complete; pending owner review)
- **M5.4** — Question answering (complete; pending owner review); functional M5 closed
- **M6** — Comparative evaluation (complete; pending owner review). Design: [`docs/m6_experimental_design.md`](docs/m6_experimental_design.md). Closure: [`docs/m6_closure_report.md`](docs/m6_closure_report.md).
- **M7** — Bounded semantic ontologies / standards exploration (next planned milestone; not wholesale migration)

Deferred outside M4 commitment: general event resolution, full replay reconstruction, temporal maintenance engine, probabilistic truth discovery, broad longitudinal re-benchmark, owner human semantic review of frozen M3 packs.
