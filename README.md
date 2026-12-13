# Supply Chain Knowledge Graph

*An experimental study of knowledge construction, provenance, graph-based retrieval, and question answering over heterogeneous supply-chain data.*

This repository investigates when explicit knowledge representation and structural computation improve question answering. It does not assume that graph-based architectures are universally superior. The implementation is a research system evaluated on synthetic worlds, not a production deployment.

## 1. Overview and research objectives

Supply-chain information is distributed across structured records, narrative documents, and product catalogs. The same supplier, facility, or incident may appear under different identifiers and formulations. Documentary claims may be asserted, conditional, negative, historical, or incomplete. Downstream questions often require multi-hop structure: which pending orders are exposed by a facility disruption, which customers are reachable through bill-of-materials dependencies, and which claims remain uncertain.

The project studies four related questions:

1. How should heterogeneous structured sources and documentary claims be represented without collapsing source claims into accepted facts?
2. When does knowledge construction improve question answering, and when does it lose information that raw documents retain?
3. When do structured retrieval, validated Text-to-Cypher, or semantic retrieval with graph expansion outperform text retrieval of constructed knowledge?
4. Which failures arise in construction, retrieval, computation, generation, or validation?

The work is diagnostic. Negative results are treated as valid outcomes.

## 2. System architecture

The implemented system is a labeled property graph with a provenance overlay and several retrieval strategies. Comparative evaluation used one generation model and a shared evaluation protocol, but two generation pipelines. The text-retrieval baselines share a conventional RAG answer pipeline. The three graph strategies share grounded graph-QA generation, citation validation, and deterministic rendering. Those pipelines do not use the same generation prompt or the same validation implementation.

```mermaid
flowchart TD
  sources[Heterogeneous structured sources]
  docs[Narrative documents and catalog]
  er[Entity resolution and canonical reconstruction]
  extract[Document extraction and grounding]
  construct[Controlled construction and promotion]
  graph[Canonical graph plus provenance overlay]
  ragA[Raw-source RAG]
  ragB[Canonical-knowledge RAG]
  c1[Structured graph retrieval]
  c2[Validated Text-to-Cypher]
  c3[Semantic retrieval and typed expansion]
  ragQa[Shared A/B RAG generation]
  graphQa[Shared C1/C2/C3 graph QA generation and validation]

  sources --> er
  sources --> ragA
  docs --> extract
  docs --> ragA
  er --> construct
  extract --> construct
  construct --> graph
  graph --> ragB
  graph --> c1
  graph --> c2
  graph --> c3
  ragA --> ragQa
  ragB --> ragQa
  c1 --> graphQa
  c2 --> graphQa
  c3 --> graphQa
```

Neo4j Community stores the graph. The Python application is packaged with `uv`. Comparative evaluation used five architectures:

| Architecture | Knowledge available at runtime | Retrieval and computation |
|---|---|---|
| Raw-source RAG | Original records, documents, and catalog | Single-stage text retrieval |
| Canonical-knowledge RAG | Constructed entities, facts, assertions, and provenance | The same text-retrieval policy |
| Structured GraphRAG | Constructed knowledge graph | Allowlisted typed operations |
| Text-to-Cypher | Constructed knowledge graph | Validated read-only dynamic queries |
| Semantic GraphRAG | Constructed graph and semantic index | Semantic seed retrieval, epistemic filtering, and typed expansion |

Retrieval strategy is explicit. The system does not automatically route questions across strategies or fall back from one strategy to another.

## 3. Knowledge representation and construction

The canonical model represents suppliers, facilities, items, customers, orders, incidents, production relationships, bill-of-materials dependencies, and structural exposure. Competency queries include identity and attribute lookup, transitive dependencies, alternative producers, and pending-order or customer exposure. Structural exposure is not treated as confirmed delay.

Construction proceeds in layers:

- **Structured integration.** ERP, procurement, and risk records are mapped to a common schema. Opaque external identifiers are retained. Supplier and facility identities are resolved with exact, fuzzy, multi-attribute, and relationship-aware matchers. Ambiguous or conflicting records are quarantined rather than silently merged.
- **Documentary extraction.** Documents are extracted into grounded mentions, events, and assertions. An extracted assertion is a document proposition, not a graph fact. Evidence quotes are aligned to document text; invalid components are rejected and preserved for inspection.
- **Assertion semantics.** Polarity, modality, temporal scope, and source stance are separate dimensions. Conditional, negative, historical, rejected, and alternate claims are not automatically promoted to positive canonical edges.
- **Controlled promotion.** Accepted canonical facts are created only after identity resolution and promotion checks. Partial knowledge is represented without fabricating missing descriptive values. Unknown is not zero.
- **Provenance.** Direct relationships remain the traversal surface. Selectively reified facts, attribute facts, documentary assertions, construction decisions, and structured source records preserve evidence, conflicts, and non-accepted claims.
- **Authorized updates.** A narrow incident-status update supports enrichment and revision under explicit identity, evidence, authorization, and expected-status preconditions. Ordinary ingest rejects incompatible known-to-known overwrites.

The canonical graph is the currently accepted interpretation under explicit policies. It is not independent evidence for the assertions that produced it. The system does not implement a formal RDF/OWL ontology or general-purpose logical inference.

## 4. Retrieval and question answering

Three graph retrieval strategies operate over the constructed knowledge:

- **Structured retrieval** executes deterministic, allowlisted operations and returns a typed retrieval result. Answer computation is independent of later context bounding.
- **Text-to-Cypher** generates read-only Cypher, validates a restricted query subset, and can abstain when entities are unresolved or the request is unsupported.
- **Semantic GraphRAG** indexes entities and assertions, selects seeds from natural-language questions, applies epistemic filtering, and expands selected seeds through typed graph operations.

Graph question answering then assembles bounded context, generates a grounded answer, and validates citations and required qualifications before rendering the delivered response. The text-retrieval baselines use a separate shared RAG generation path: they generate an answer from retrieved units and record that generated text as the delivered answer. Evaluation scores the delivered answer text for all five architectures. Hidden computation that is omitted from that text is not credited.

Two text-retrieval baselines use the same single-stage retrieval policy. The raw-source baseline must integrate information from retrieved original records. The canonical-knowledge baseline retrieves constructed knowledge cards, including non-accepted assertions and their epistemic status.

## 5. Experimental evaluation

Evaluation used synthetic worlds. Entity resolution was measured on a held-out integration benchmark. Document extraction and construction were measured on a frozen held-out corpus. Comparative question answering used a separately generated evaluation world and a frozen 40-question benchmark.

### Entity resolution

Held-out Python metrics, with matcher configurations selected on development data only:

| Method | ER precision | ER recall | ER F1 | Coverage | Graph F1 | Order F1 | Customer F1 | Evidence F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 1.000 | 0.556 | 0.715 | 0.515 | 0.920 | 0.701 | 0.715 | 0.691 |
| Fuzzy | 0.971 | 0.831 | 0.896 | 0.792 | 0.982 | 0.992 | 0.998 | 0.990 |
| Multi-attribute | 0.985 | 0.919 | 0.950 | 0.864 | 0.998 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.989 | 0.914 | 0.950 | 0.857 | 0.998 | 0.994 | 0.990 | 0.995 |

The original multi-attribute and relationship-aware comparison uses independently optimized pipelines. It is not a pure context ablation. Synthetic scores do not establish production accuracy. Details: [entity-resolution benchmark](docs/m2_benchmark.md).

### Extraction and construction

On the held-out document corpus, the few-shot LLM extractor recovered mentions well and recovered qualified assertions less well. Grounded mention F1 was 0.942; grounded qualified-assertion F1 was 0.527. Construction of novel canonical facts was incomplete: the primary deployable pipeline recovered 16 of 37 held-out novel facts, with no false positives against the primary reference, for F1 0.604. The rule baseline promoted no novel facts. Downstream exposure queries improved relative to the structured-only baseline, but a substantial gap remained. Qualified-assertion performance also fell from development to held-out evaluation. Details: [end-to-end construction evaluation](docs/m3_end_to_end_evaluation.md) and [architecture retrospective](docs/architecture_retrospective_m3.md).

### Comparative question answering

The primary benchmark contains 40 deliberately selected questions: 8 lookup, 12 structural, 8 semantic, 6 evidence/epistemic, and 6 narrative or unanswerable. Each architecture produced one captured answer per question. Strict task success requires a correct and sufficiently complete delivered answer, with required qualifications and no material unsupported claims. Appropriate abstention can succeed on genuinely unanswerable questions. All 200 primary outcomes remain in the denominator.

Frozen comparative controls include the same generation model, `gpt-5.4-mini-2026-03-17`, a 2048-token generation limit, and a comparable 3500-token context budget estimated as characters divided by four. All systems start from the same frozen original sources. The raw-source baseline uses prompt `m6.2-rag-answer-v1`. The three graph strategies use prompt `m5.4-answer-gen-v1` and the existing graph validation and rendering path. The text baselines share retrieval settings, including `text-embedding-3-small`, exact cosine similarity, top-k 12, and an exact-ID lexical boost. Graph strategies may compute over the full graph before context bounding. These controls make the comparison diagnostic rather than a perfectly isolated causal contrast. Configurations: `artifacts/m6_2_run/config/ab_frozen_config.json` and `artifacts/m6_2_run/config/c_systems_config.json`.

| Architecture | Strict task success |
|---|---:|
| Raw-source RAG | 19/40 (47.5%) |
| Canonical-knowledge RAG | 17/40 (42.5%) |
| Structured GraphRAG | 8/40 (20.0%) |
| Text-to-Cypher | 17/40 (42.5%) |
| Semantic GraphRAG | 22/40 (55.0%) |

Per-family strict success:

| Family | n | Raw-source RAG | Canonical RAG | Structured GraphRAG | Text-to-Cypher | Semantic GraphRAG |
|---|---:|---:|---:|---:|---:|---:|
| Lookup | 8 | 6 | 5 | 3 | 6 | 6 |
| Structural | 12 | 0 | 2 | 4 | 7 | 4 |
| Semantic | 8 | 4 | 3 | 0 | 2 | 5 |
| Evidence / epistemic | 6 | 4 | 4 | 0 | 0 | 4 |
| Narrative / unanswerable | 6 | 5 | 3 | 1 | 2 | 3 |

Structured GraphRAG left 28 of 40 questions unsupported. Text-to-Cypher was the strongest structural system at 7/12. Semantic GraphRAG led the semantic family at 5/8 and tied both text-retrieval baselines on evidence/epistemic questions at 4/6. Semantic GraphRAG also produced a non-abstaining delivered status on 39 of 40 questions while achieving only 22 strict successes. High answer coverage is not supported correctness.

These totals describe this diagnostic benchmark. They are not a universal architecture ranking, and they do not establish graph-database-engine superiority.

### Controlled graph expansion

A ten-question subset compared full Semantic GraphRAG with a seed-local condition that reused the same interpretation, seeds, and epistemic filtering, then supplied local entity cards, one-hop facts, and qualified claims. The seed-local condition omitted multi-hop expansion and global computed aggregates. It is not a strict subset of every full claim-retrieval context, because it adds approved one-hop facts.

| Quantity | Result |
|---|---:|
| Seed-local strict successes | 2/10 |
| Full Semantic GraphRAG strict successes | 8/10 |
| Full wins | 6 |
| Seed-local wins | 0 |
| Both succeed | 2 |
| Both fail | 2 |

The observed difference is not a pure graph-traversal effect. Full answers are reused primary outcomes; seed-local answers are separate single generations. The clearest structural-computation benefits were multi-hop information needs whose required orders, customers, or transitive parents were unavailable locally and recovered by the full condition. An additional structural-computation benefit was establishing a correct empty pending-order set rather than abstaining. Other full-condition wins came from generation and validation differences rather than multi-hop discovery: one answer omitted a documentary value that was already present locally, and another lost document identifiers after citation validation rejected a generation that cited non-accepted claims. Local knowledge was sufficient for indirect product-and-facility identification and for a documentary production-and-lead-time lookup. A shared upstream facility-identification error caused both conditions to fail on one narrative identification question. Detailed question identifiers and mechanism notes remain in the [comparative evaluation closure](docs/m6_closure_report.md). The subset was deliberately selected and is not a general question population.

Authoritative records: [comparative evaluation closure](docs/m6_closure_report.md), `artifacts/m6_3_evaluation/final_1_3_0/`, and `artifacts/m6_3_expansion/final/`.

## 6. Key findings

- **Knowledge construction can introduce both benefits and information loss.** Canonical identities and integrated facts help some lookup and identity tasks. Construction also dropped narrative detail that raw documents retained, as when the raw-source system quoted a customer-facing reassurance sentence that the canonical assertion representation no longer contained.
- **Correctly constructed knowledge is not necessarily retrieved.** Operating-facility facts for one supplier existed in the canonical corpus and were not retrieved in the top-ranked units. The canonical-knowledge system then abstained.
- **Correct retrieval does not guarantee correct generation.** One baseline retrieved the required Austin lead time and still answered with a different facility's value.
- **Structural computation helps particular multi-hop information needs.** Graph computation recovered exposure sets, customer paths, and transitive parents that local text retrieval did not deliver. Large set questions can still fail completeness even when the delivered set is high-precision.
- **Retrieval strategies have complementary strengths and failure modes.** Allowlisted structured operations fail when a question falls outside the catalog. Text-to-Cypher can compute structural answers and also abstains often. Semantic retrieval helps indirect identification and some mixed semantic-structural questions, while still producing many answered but incorrect responses.
- **Generation faithfulness does not imply source-level correctness.** One documentary production claim was extracted with incorrect planned/future modality and then repeated faithfully by systems that consumed the constructed assertion.

## 7. Limitations

- Evaluation worlds are synthetic, and the comparative questions were deliberately selected.
- Structured GraphRAG has incomplete operation coverage on this benchmark.
- Deterministic scoring is heuristic. Semantic judgments are single-reviewer and assistant-supported. There is no LLM judge.
- Each primary question-system pair has one captured run. Generation variability is not independently estimated.
- Errors occur in construction, retrieval, computation, generation, and validation. A delivered answer can fail for more than one reason.
- The expansion comparison measures the full Semantic GraphRAG condition as implemented. It does not isolate a pure causal effect of graph traversal.
- The system is upsert-oriented, uses conservative quarantine for ownership conflicts, and treats match scores as uncalibrated.
- Results do not establish production accuracy, operational readiness, or superiority of a graph database engine.

Documented protocol deviations, scoring corrections, reference errata, and integrity checks are recorded in the [comparative evaluation closure](docs/m6_closure_report.md), [comparative execution record](docs/m6_2_comparative_execution_report.md), and [integrity remediation report](docs/m5_integrity_remediation_closure.md).

## 8. Getting started and reproducibility

### Prerequisites

- Python 3.12
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker Engine and Docker Compose
- Ports `7474`/`7687` free for the development Neo4j instance, and `7475`/`7688` for the isolated test instance

### Setup

```bash
uv sync --locked
cp .env.example .env
docker compose up -d
docker compose ps
uv run --locked supply-chain-kg ping
```

### Offline workflows

These commands do not require a model API key.

```bash
# Canonical dataset ingest and competency queries
uv run --locked supply-chain-kg ingest
uv run --locked supply-chain-kg query q4 --incident-id INC-001
uv run --locked supply-chain-kg relational --incident-id INC-001

# Heterogeneous fixture integration
uv run --locked supply-chain-kg integrate-fixture --method E1
uv run --locked supply-chain-kg evaluate-oracle-fixture

# Document corpus inspection
uv run --locked supply-chain-kg corpus validate
uv run --locked supply-chain-kg corpus stats
uv run --locked supply-chain-kg corpus verify-hashes

# Offline extraction checks
uv run --locked supply-chain-kg-extract verify-integrity
uv run --locked supply-chain-kg-extract run --extractor oracle --partition fixture --run-name oracle_fixture
uv run --locked supply-chain-kg-extract run --extractor rules --partition development --run-name rules_development

# Tests
uv run --locked pytest tests/unit -q
docker compose --profile test up -d neo4j-test
uv run --locked pytest tests/integration -q
docker compose stop neo4j-test
```

Integration tests run against the isolated Neo4j test graph and may clear or modify that graph. A previously materialized experimental graph on the test instance should not be assumed to survive integration-test execution. Re-materialize after those tests if the experimental graph is needed again.

Offline reconstruction of the unified development graph from frozen extraction archives is documented in [offline materialization](docs/m5_0_offline_materialization.md):

```bash
docker compose --profile test up -d neo4j-test
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --verify-archive-replay
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --all --skip-extract
```

Materialize experimental graphs only on the isolated test database. Do not clear the development database. Destructive test cleanup uses the fail-closed helper `supply_chain_kg.safety.clear_test_graph`. Do not run `docker compose --profile test down -v`.

### Workflows that require paid model access

Paid extraction and generation require `OPENAI_API_KEY` and an explicit authorization flag. Held-out extraction is refused by default. Cost estimates can be computed without an API call:

```bash
uv run --locked supply-chain-kg-extract estimate --prompt L1-zero-shot-v1 --partition development
```

Do not re-run frozen comparative experiments merely to inspect published results. Captured outcomes and scores are stored under `artifacts/`.

Machine-readable benchmark outputs are written to gitignored directories such as `benchmark_output/` and `extraction_output/`. Do not overwrite frozen configurations or original held-out artifacts when running diagnostics.

## 9. Documentation

### Architecture and knowledge representation

- [Domain model](docs/domain_model.md)
- [Synthetic evaluation dataset](docs/synthetic_dataset.md)
- [Document and assertion architecture](docs/m3_design.md)
- [Assertion model](docs/assertion_model.md)
- [Document corpus](docs/document_corpus.md)

### Data integration and entity resolution

- [Heterogeneous source integration](docs/data_integration.md)
- [Entity resolution](docs/entity_resolution.md)
- [Entity-resolution benchmark](docs/m2_benchmark.md)

### Knowledge extraction and construction

- [Knowledge extraction](docs/knowledge_extraction.md)
- [Knowledge construction](docs/knowledge_construction.md)
- [Partial knowledge representation](docs/m4_1_closure_report.md)
- [Unified development dataset](docs/m5_0_dataset.md)

### Provenance and maintenance

- [Provenance architecture](docs/provenance.md)
- [Persistent assertions and provenance](docs/m4_2_closure_report.md)
- [Authorized knowledge updates](docs/m4_3_closure_report.md)

### Retrieval and question answering

- [Structured graph retrieval](docs/m5_1_graph_retrieval.md)
- [Validated Text-to-Cypher](docs/m5_2_text_to_cypher.md)
- [Semantic retrieval and graph expansion](docs/m5_3_semantic_graphrag.md)
- [Grounded question answering](docs/m5_4_question_answering.md)

### Experimental methodology and results

- [Comparative experimental design](docs/m6_experimental_design.md)
- [Comparative execution record](docs/m6_2_comparative_execution_report.md)
- [Comparative evaluation closure](docs/m6_closure_report.md)
- [End-to-end construction evaluation](docs/m3_end_to_end_evaluation.md)

### Scientific audits and methodological retrospectives

- [Independent evaluation audit and remediation](m3_5a_remediation/M3_5a_REMEDIATION_CLOSURE_REPORT.md)
- [Architecture retrospective](docs/architecture_retrospective_m3.md)
- [Integrity remediation report](docs/m5_integrity_remediation_closure.md)
- [Evaluation-world construction](docs/m6_1_stage_a_report.md) and [evaluation-world extraction and materialization](docs/m6_1_stage_b_report.md)
- [Benchmark review](docs/m6_1_benchmark_review.md) and [benchmark review corrections](docs/m6_1_benchmark_review_delta.md)

### Setup and reproducibility

- [Offline materialization](docs/m5_0_offline_materialization.md)
- [Development-dataset closure](docs/m5_0_closure_report.md)
- [Structured retrieval closure](docs/m5_1_closure_report.md)
- [Text-to-Cypher closure](docs/m5_2_closure_report.md)
- [Semantic retrieval closure](docs/m5_3_closure_report.md)
- [Question-answering closure](docs/m5_4_closure_report.md)

## 10. Future work

The next planned research direction is formal semantic modeling. That work is not implemented here. Potential topics include RDF, RDFS, OWL, SPARQL, SHACL, formal inference, and standardized provenance. The current system remains a labeled property graph with explicit assertion semantics and provenance, not a deployed ontology service.
