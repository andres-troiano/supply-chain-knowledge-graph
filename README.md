# Supply Chain Knowledge Graph

*A research system for constructing, retrieving, and formally inspecting supply-chain knowledge from heterogeneous structured records and documentary evidence.*

The repository studies how explicit knowledge representation and structural computation affect question answering. It does not assume that graph-based architectures are universally superior. Evaluation uses synthetic worlds. The implementation is not a production deployment.

## 1. Project overview

Supply-chain questions often depend on identities, dependencies, and evidence that no single source stores completely. This project builds a canonical knowledge graph from structured records and documents, preserves the distinction between source claims and accepted facts, answers questions through several retrieval strategies, and inspects the accepted graph with a complementary RDF/OWL/SPARQL/SHACL layer.

The distinguishing contributions are:

- Integration of structured and unstructured knowledge without collapsing source claims into accepted facts.
- Entity resolution and controlled knowledge construction.
- Provenance-aware representation of facts, attributes, assertions, and decisions.
- Graph-based question answering and comparative evaluation.
- Formal semantic representation with declarative reasoning and validation.
- Preservation of epistemic boundaries among claims, decisions, accepted knowledge, and inferred consequences.

## 2. Problem and motivation

ERP, procurement, and risk records use different identifiers and schemas. Documents assert production, incidents, and lead times with polarity, modality, temporal scope, and source stance. Some values are unknown rather than zero. Downstream questions require multi-hop structure: pending-order exposure, customer reachability, and transitive bill-of-materials dependence.

A useful system has to integrate those sources, refuse silent merges, retain non-accepted claims, and distinguish structural exposure from confirmed operational impact. Storing only currently accepted relationships is not enough.

## 3. Key capabilities

- Heterogeneous source integration and entity resolution.
- Documentary extraction into grounded mentions and qualified assertions.
- Controlled promotion of accepted canonical facts, including partial knowledge.
- Fact-level and attribute-level provenance, including authorized incident-status updates.
- Structured graph retrieval, validated Text-to-Cypher, and Semantic GraphRAG.
- Offline RDF export of accepted knowledge and of assertion/provenance history.
- OWL reasoning, SPARQL competency queries, and SHACL integrity validation.
- Selective PROV-O alignment of persisted provenance entities.

The system does not perform ontology-guided extraction, ontology-guided entity linking, or pre-promotion semantic validation.

## 4. System architecture

Neo4j Community is the operational knowledge graph. The Python application is packaged with `uv`. The semantic layer is offline and read-only. Inferred triples are not written back to Neo4j.

```mermaid
flowchart TD
  sources[Structured sources and documents]
  construct[Integration, extraction, resolution, and promotion]
  neo4j[Neo4j accepted graph and provenance overlay]
  qa[Retrieval and question answering]
  rdf[Offline RDF export]
  semantic[OWL, SPARQL, and SHACL inspection]

  sources --> construct
  construct --> neo4j
  neo4j --> qa
  neo4j --> rdf
  rdf --> semantic
```

| Surface | Responsibility |
|---|---|
| Operational Neo4j graph | Accepted entities, direct relationships, and provenance overlay. |
| Construction and acceptance | Mapping, resolution, extraction, promotion, and authorized updates. |
| Retrieval and QA | Raw-source RAG, canonical-knowledge RAG, structured GraphRAG, Text-to-Cypher, and Semantic GraphRAG. |
| Offline semantic layer | RDF representation, OWL consequences, SPARQL queries, SHACL checks, and selective PROV-O alignment. |
| Evaluation infrastructure | Frozen worlds, independent references, and isolated test-database materialization. |

Retrieval strategy is explicit. The system does not automatically route questions across strategies or fall back from one strategy to another. A fuller description is in [architecture overview](docs/architecture_overview.md).

## 5. Knowledge construction and epistemic model

Construction proceeds in layers:

- **Structured integration.** Records are mapped to a common schema. Opaque external identifiers are retained. Ambiguous or conflicting records are quarantined rather than silently merged.
- **Documentary extraction.** Documents become grounded mentions, events, and assertions. An assertion is a document proposition, not a graph fact.
- **Assertion semantics.** Polarity, modality, temporal scope, and source stance remain independent. Conditional, negative, historical, rejected, and alternate claims are not automatically promoted.
- **Controlled promotion.** Accepted facts are created only after identity resolution and promotion checks. Partial knowledge is represented without fabricating missing descriptive values. Unknown is not zero.
- **Provenance.** Direct relationships remain the traversal surface. Reified facts, attribute facts, assertions, decisions, and source records preserve evidence and non-accepted claims.
- **Authorized updates.** A narrow incident-status update supports enrichment and revision under explicit preconditions.

The canonical graph is the currently accepted interpretation under explicit policies. It is not independent evidence for the assertions that produced it. A reified proposition is not itself an accepted domain triple. A favorable historical decision is not current acceptance.

## 6. Retrieval and question answering

Three graph retrieval strategies operate over the constructed knowledge:

- **Structured retrieval** executes deterministic, allowlisted operations and returns a typed retrieval result.
- **Text-to-Cypher** generates read-only Cypher, validates a restricted query subset, and can abstain when entities are unresolved or the request is unsupported.
- **Semantic GraphRAG** indexes entities and assertions, selects seeds from natural-language questions, applies epistemic filtering, and expands selected seeds through typed graph operations.

Graph question answering assembles bounded context, generates a grounded answer, and validates citations and required qualifications. Two text-retrieval baselines use a separate shared RAG generation path: raw-source RAG over original records and documents, and canonical-knowledge RAG over constructed knowledge cards.

Operational SPARQL queries reproduce selected competency-query semantics for evaluation. They do not replace the Neo4j retrieval and QA architecture.

## 7. Formal semantic layer

The semantic layer is complementary:

- **RDF** represents accepted knowledge and, in separate named graphs, documentary assertions and provenance.
- **OWL** declares the domain vocabulary and selected logical consequences, including classification, inverses, unbounded transitive dependence, and structural exposure.
- **SPARQL** queries accepted RDF, ontology-level formulations, and provenance history.
- **SHACL** inspects accepted RDF and assertion/provenance graphs offline.
- **PROV-O** is aligned only where persisted semantics support the mapping. Documents, assertions, decisions, propositions, source records, and evidence spans can be treated as `prov:Entity` resources. Extraction activities and resolved agents are not invented.

Reasoning consumes the domain ontology and accepted knowledge only. Named-graph names do not establish truth or belief. Canonical export validation, inference-compatible semantic validation, and provenance validation are distinct profiles. SHACL conformance does not establish real-world truth.

## 8. Selected experimental findings

Results below are taken from frozen reports and artifacts. Development results and held-out results are distinguished. Unrelated metrics are not combined into one score.

### Entity resolution

Held-out Python metrics, with matcher configurations selected on development data only:

| Method | ER precision | ER recall | ER F1 | Coverage | Graph F1 | Order F1 | Customer F1 | Evidence F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Oracle | 1.000 | 1.000 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 | 1.000 |
| Exact | 1.000 | 0.556 | 0.715 | 0.515 | 0.920 | 0.701 | 0.715 | 0.691 |
| Fuzzy | 0.971 | 0.831 | 0.896 | 0.792 | 0.982 | 0.992 | 0.998 | 0.990 |
| Multi-attribute | 0.985 | 0.919 | 0.950 | 0.864 | 0.998 | 1.000 | 1.000 | 1.000 |
| Relationship-aware | 0.989 | 0.914 | 0.950 | 0.857 | 0.998 | 0.994 | 0.990 | 0.995 |

The multi-attribute and relationship-aware comparison uses independently optimized pipelines. Synthetic scores do not establish production accuracy. Details: [entity-resolution benchmark](docs/m2_benchmark.md).

### Extraction and construction

On the held-out document corpus, grounded mention F1 was 0.942 and grounded qualified-assertion F1 was 0.527. The primary deployable construction pipeline recovered 16 of 37 held-out novel facts, with no false positives against the primary reference, for F1 0.604. The rule baseline promoted no novel facts. Qualified-assertion performance fell from development to held-out evaluation. Details: [end-to-end construction evaluation](docs/m3_end_to_end_evaluation.md).

### Comparative question answering

The primary benchmark contains 40 deliberately selected questions. Strict task success requires a correct and sufficiently complete delivered answer, with required qualifications and no material unsupported claims. All 200 primary outcomes remain in the denominator.

| Architecture | Strict task success |
|---|---:|
| Raw-source RAG | 19/40 (47.5%) |
| Canonical-knowledge RAG | 17/40 (42.5%) |
| Structured GraphRAG | 8/40 (20.0%) |
| Text-to-Cypher | 17/40 (42.5%) |
| Semantic GraphRAG | 22/40 (55.0%) |

Structured GraphRAG left 28 of 40 questions unsupported. Text-to-Cypher was the strongest structural system at 7/12. Semantic GraphRAG led the semantic family at 5/8 and produced a non-abstaining delivered status on 39 of 40 questions while achieving only 22 strict successes. These totals describe this diagnostic benchmark. Details: [comparative evaluation closure](docs/m6_closure_report.md).

### Controlled graph expansion

On a selected ten-question subset, seed-local Semantic GraphRAG achieved 2/10 strict successes and the full condition achieved 8/10. The observed difference is not a pure graph-traversal effect. Details: [comparative evaluation closure](docs/m6_closure_report.md) and `artifacts/m6_3_expansion/final/`.

### RDF export, inference, SPARQL, and validation

Accepted RDF export matched the live Neo4j graphs exactly on the synthetic M1 world and the captured M5 development world. Accepted-content digests are `1d9ff245b8170216cbc9666259a0701e69036666312780f39b74e106e62ddc81` and `7b25f01a97d8120be8c1c2ce60410d02c7c15a23f7ce59fc6b4b20ee8231cfb4`. Details: [RDF knowledge representation](docs/rdf_knowledge_representation.md) and `artifacts/m7_2/`.

Newly inferred domain triples matched an independent reference exactly: 131/131 on M1 and 8157/8157 on M5 development. After the documented zero-hop identity correction, operational SPARQL and Cypher matched that independent operational reference on every attempted instance. Ontology-level explicit and materialized formulations also matched. Details: [semantic reasoning and SPARQL evaluation](docs/semantic_reasoning_evaluation.md) and `artifacts/m7_3/`.

SHACL matched the independent expected outcome on all 41 validation cases. On the 26 cases with a procedural counterpart, 25 agreed. The remaining case is a non-finite quantity accepted by the procedural model and rejected by SHACL. Both accepted worlds conformed. Details: [semantic integrity validation](docs/semantic_validation.md) and `artifacts/m7_4/`.

### Semantic provenance

On the M5 development overlay, RDF representation matched the extracted provenance snapshot exactly. Bundle identity and relationship sets also matched, including 100 documents, 139 assertions, 139 decisions, 1620 canonical propositions, 1243 attribute facts, and 1578 source records. Adding assertion and provenance graphs did not change accepted RDF content or projected domain inference sets.

Provenance query evaluation on M5 development was exact for the attempted instances: P1 135/135, P2/P5 253/253, P3 29/29, P4 9/9, P6 22/22, and P7 139/139. The P4 denominator is the nine negative provenance links present in that overlay. None of those nine propositions was accepted in the snapshot, so P4 correctly returned empty negative-claim lists. The M5 development graph does not contain nine contradicted accepted relationships. Positive coexistence of an accepted proposition and a negative claim is demonstrated on the adversarial fixture, not on those nine M5 links. Details: [semantic provenance and assertions](docs/semantic_provenance.md) and `artifacts/m7_5/`.

## 9. Reproducible usage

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
uv run --locked supply-chain-kg ingest
uv run --locked supply-chain-kg query q4 --incident-id INC-001
uv run --locked supply-chain-kg relational --incident-id INC-001

uv run --locked supply-chain-kg integrate-fixture --method E1
uv run --locked supply-chain-kg evaluate-oracle-fixture

uv run --locked supply-chain-kg corpus validate
uv run --locked supply-chain-kg corpus stats
uv run --locked supply-chain-kg corpus verify-hashes

uv run --locked supply-chain-kg-extract verify-integrity
uv run --locked supply-chain-kg-extract run --extractor oracle --partition fixture --run-name oracle_fixture
uv run --locked supply-chain-kg-extract run --extractor rules --partition development --run-name rules_development

uv run --locked pytest tests/unit -q
docker compose --profile test up -d neo4j-test
uv run --locked pytest tests/integration -q
docker compose stop neo4j-test
```

RDF export from the isolated test database is documented in [RDF knowledge representation](docs/rdf_knowledge_representation.md). Semantic evaluation programs write to gitignored or milestone artifact directories. Do not overwrite frozen artifacts when inspecting published results.

Integration tests run against the isolated Neo4j test graph and may clear or modify that graph. Materialize experimental graphs only on the isolated test database. Do not clear the development database. Destructive test cleanup uses `supply_chain_kg.safety.clear_test_graph`. Do not run `docker compose --profile test down -v`.

### Workflows that require paid model access

Paid extraction and generation require `OPENAI_API_KEY` and an explicit authorization flag. Held-out extraction is refused by default. Cost estimates can be computed without an API call:

```bash
uv run --locked supply-chain-kg-extract estimate --prompt L1-zero-shot-v1 --partition development
```

Do not re-run frozen comparative or semantic experiments merely to inspect published results.

## 10. Documentation and scientific reports

### Architecture

- [Architecture overview](docs/architecture_overview.md)
- [Domain model](docs/domain_model.md)
- [Document and assertion architecture](docs/m3_design.md)
- [Assertion model](docs/assertion_model.md)
- [Provenance architecture](docs/provenance.md)

### Construction

- [Heterogeneous source integration](docs/data_integration.md)
- [Entity resolution](docs/entity_resolution.md)
- [Knowledge extraction](docs/knowledge_extraction.md)
- [Knowledge construction](docs/knowledge_construction.md)
- [Partial knowledge representation](docs/m4_1_closure_report.md)

### Retrieval and question answering

- [Structured graph retrieval](docs/m5_1_graph_retrieval.md)
- [Validated Text-to-Cypher](docs/m5_2_text_to_cypher.md)
- [Semantic retrieval and graph expansion](docs/m5_3_semantic_graphrag.md)
- [Grounded question answering](docs/m5_4_question_answering.md)

### Formal semantic layer

- [Formal domain ontology](docs/formal_ontology.md)
- [RDF knowledge representation](docs/rdf_knowledge_representation.md)
- [Semantic reasoning and SPARQL evaluation](docs/semantic_reasoning_evaluation.md)
- [Semantic integrity validation](docs/semantic_validation.md)
- [Semantic provenance and assertions](docs/semantic_provenance.md)

### Experimental methodology and results

- [Entity-resolution benchmark](docs/m2_benchmark.md)
- [End-to-end construction evaluation](docs/m3_end_to_end_evaluation.md)
- [Comparative experimental design](docs/m6_experimental_design.md)
- [Comparative evaluation closure](docs/m6_closure_report.md)
- [Offline materialization](docs/m5_0_offline_materialization.md)

Historical reports retain the findings and terminology of the experiments they document. Later semantic capabilities are described in the current architecture and semantic-layer documents.

## 11. Limitations and future work

- Evaluation worlds are synthetic, and the comparative questions were deliberately selected.
- Construction, retrieval, generation, and validation can each fail independently.
- Structural exposure is not confirmed operational impact.
- Bounded operational traversal is distinct from unbounded ontology semantics.
- OWL reasoning in this system is OWL RL-style and is not a claim of complete OWL reasoning.
- SHACL and ontology conformance do not establish truth.
- PROV-O alignment is selective and is not full PROV constraint compliance.
- Semantic validation timings describe this implementation and these graphs.
- Results do not establish production accuracy or operational readiness.

Optional research directions, not pending deliverables, include ontology-guided extraction and entity linking, context-aware candidate validation, incremental SHACL validation, more expressive temporal reasoning, inference proof provenance, and additional PROV-O activity and agent representation. Those directions are deferred.
