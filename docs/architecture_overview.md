# Architecture Overview

This document describes the integrated system as currently implemented. Neo4j remains the operational knowledge graph. RDF, OWL, SPARQL, SHACL, and selective PROV-O alignment form a complementary offline semantic architecture. The two surfaces share accepted facts and provenance records. They do not share a write path.

The project is a research system evaluated on synthetic worlds. It is not a production deployment.

## A. Problem formulation

Supply-chain information is distributed across structured enterprise records, narrative documents, and catalogs. The same supplier, facility, or incident can appear under different identifiers and formulations. Documentary claims may be asserted, conditional, negative, historical, or incomplete. Later questions often require structure that a single record does not contain: which pending orders are exposed by a facility disruption, which customers are reachable through bill-of-materials dependencies, and which claims remain uncertain.

Storing accepted relationships is necessary and insufficient. Integration also has to preserve:

- Heterogeneous source identities before they are resolved.
- Documentary assertions as claims, distinct from accepted facts.
- Partial descriptive knowledge, including unknown lead time as distinct from known zero.
- Fact-level and attribute-level provenance.
- Structural dependencies that can be traversed without treating exposure as confirmed operational impact.

The system therefore separates source evidence, construction decisions, currently accepted knowledge, retrieval, and later semantic inspection.

## B. Knowledge construction

Structured records and documentary evidence become accepted canonical knowledge only through explicit construction stages.

```mermaid
flowchart TD
  structured[Structured ERP, procurement, and risk records]
  documents[Narrative documents and catalog]
  integrate[Heterogeneous source integration]
  resolve[Entity resolution and quarantine]
  extract[Documentary extraction and grounding]
  mentions[Mentions and events]
  assertions[Qualified documentary assertions]
  candidates[Canonical candidates]
  promote[Promotion decisions]
  accepted[Accepted canonical facts]
  neo4j[Neo4j operational graph]
  overlay[Provenance overlay]
  rdf[Offline RDF export]
  owl[OWL reasoning]
  sparql[SPARQL]
  shacl[SHACL validation]
  qa[Retrieval and question answering]

  structured --> integrate
  integrate --> resolve
  documents --> extract
  extract --> mentions
  mentions --> assertions
  resolve --> candidates
  assertions --> candidates
  candidates --> promote
  promote --> accepted
  accepted --> neo4j
  promote --> overlay
  neo4j --> qa
  overlay --> qa
  neo4j --> rdf
  overlay --> rdf
  rdf --> owl
  rdf --> sparql
  rdf --> shacl
```

The distinctions that matter are:

| Layer | Meaning |
|---|---|
| Mention | A grounded textual span that refers to an entity or event. |
| Assertion | A document proposition with polarity, modality, temporal scope, and source stance. |
| Proposition | A reified `(subject, predicate, object)` or attribute claim. Representing a proposition does not assert the corresponding domain fact. |
| Candidate | A construction object eligible for promotion checks. |
| Promotion decision | A recorded disposition, reason codes, and policy version. A favorable historical decision is not current acceptance. |
| Accepted fact | A currently accepted canonical relationship or attribute under the active policy. |

Structured integration maps ERP, procurement, and risk records to a common schema and retains opaque external identifiers. Entity resolution uses exact, fuzzy, multi-attribute, and relationship-aware matchers. Ambiguous or conflicting records are quarantined rather than silently merged.

Documentary extraction produces grounded mentions, events, and assertions. Evidence quotes are aligned to document text. Invalid components are rejected and preserved for inspection. Construction does not treat extraction success as acceptance.

Promotion is conservative. Negative, possible, planned, conditional, rejected, historical, or unresolved claims are retained as assertions. They are not automatically written as positive canonical edges. Partial knowledge is represented without fabricating missing descriptive values. Unknown is not zero.

Authorized incident-status updates are a narrow maintenance path. They require identity, evidence, authorization, and expected-status preconditions. Ordinary ingest rejects incompatible known-to-known status overwrites.

Ontology-guided extraction, ontology-guided entity linking, semantic candidate validation, and pre-promotion SHACL checks are not implemented. Construction remains procedural.

## C. Operational knowledge and retrieval

The operational store is a labeled property graph in Neo4j Community. Direct relationships remain the traversal surface for competency queries. Selectively reified `CanonicalFact` and `AttributeFact` resources, documentary assertions, construction decisions, and structured source records form a provenance overlay. Provenance relationship types are excluded from domain query patterns.

The canonical model includes suppliers, facilities, items, customers, orders, incidents, production relationships, bill-of-materials dependence, and structural exposure. Direct `USED_IN` edges are distinct from transitive dependence. Operational traversal is bounded. Absence beyond the configured depth bound is not proof of no deeper dependence. Structural exposure is not confirmed delay, capacity loss, or customer impact.

Retrieval and question answering use explicit strategies. The system does not automatically route questions or fall back from one strategy to another.

| Strategy | Knowledge used | Computation |
|---|---|---|
| Raw-source RAG | Original records, documents, and catalog | Single-stage text retrieval |
| Canonical-knowledge RAG | Constructed entities, facts, assertions, and provenance | The same text-retrieval policy |
| Structured GraphRAG | Constructed knowledge graph | Allowlisted typed operations |
| Text-to-Cypher | Constructed knowledge graph | Validated read-only dynamic queries |
| Semantic GraphRAG | Constructed graph and semantic index | Semantic seed retrieval, epistemic filtering, and typed expansion |

Graph question answering assembles bounded context, generates a grounded answer, and validates citations and required qualifications before rendering the delivered response. The text-retrieval baselines use a separate shared RAG generation path. Evaluation scores the delivered answer text. Hidden computation omitted from that text is not credited.

Operational retrieval and QA remain Neo4j-based. SPARQL evaluation does not replace those pipelines.

## D. Formal semantic representation

The semantic layer is offline, read-only, and complementary.

| Technology | Role in this system |
|---|---|
| RDF | Deterministic representation of accepted knowledge and, separately, of assertions and provenance. |
| OWL | Declarative domain vocabulary and selected logical consequences: classification, inverses, unbounded transitive dependence, production association, and structural exposure. |
| SPARQL | Competency queries over accepted RDF, ontology-level formulations, and provenance competency queries. |
| SHACL | Offline integrity inspection of accepted RDF and of assertion/provenance graphs. |
| PROV-O | Selective alignment of persisted entities where the source semantics support it. |

Named graphs partition content. Their names do not establish truth, belief, endorsement, or time. The RDFLib default graph is left empty. Queries select graphs explicitly.

Conceptual partitions:

1. Domain ontology
2. Assertion and provenance ontology
3. Accepted knowledge
4. Assertions
5. Provenance
6. Inferred domain knowledge, when a later consumer materializes it

Reasoning input is the domain ontology plus accepted knowledge only. Assertion and provenance graphs are excluded. A documentary claim is not exported as an accepted domain triple merely because its endpoints resolve.

The semantic layer complements Neo4j because it makes selected commitments inspectable with standard vocabularies and validators. It does not replace operational storage, construction policy, entity resolution, authorization, bounded traversal, or answer validation. Inferred triples are not written back to Neo4j.

Canonical SHACL validation targets the explicit accepted graph. The semantic profile may be evaluated before or after reasoning and does not require qualified resources for inferred relationships. The provenance profile inspects assertion and provenance graphs. Qualifier vocabularies are now also checked declaratively with typed `sh:in` lists matching the exported `xsd:string` literals. Procedural diagnostics remain complementary safeguards for qualifier values, content hashes, and quote slicing.

## E. Evaluation

Evaluation uses synthetic worlds and frozen artifacts. Historical experiments were not rerun for this consolidation.

Principal settings:

- Entity resolution on a held-out integration benchmark, with matcher configurations selected on development data.
- Document extraction and construction on a frozen held-out corpus.
- Comparative question answering on a separately generated evaluation world and a frozen 40-question benchmark.
- A controlled ten-question expansion subset comparing full Semantic GraphRAG with a seed-local condition.
- RDF export fidelity, OWL inference, SPARQL/Cypher operational equivalence, SHACL validation, and provenance-overlay fidelity on the synthetic M1 world and the captured M5 development world.

Selected findings, with denominators and supporting records, are summarized in the README and documented in:

- [Entity-resolution benchmark](m2_benchmark.md)
- [End-to-end construction evaluation](m3_end_to_end_evaluation.md)
- [Comparative evaluation closure](m6_closure_report.md)
- [RDF knowledge representation](rdf_knowledge_representation.md)
- [Semantic reasoning and SPARQL evaluation](semantic_reasoning_evaluation.md)
- [Semantic integrity validation](semantic_validation.md)
- [Semantic provenance and assertions](semantic_provenance.md)

The studies are diagnostic. They do not produce a single project score.

## F. Limitations

The system does not establish:

- Truth of a claim merely because it satisfies the ontology or a SHACL profile.
- Complete knowledge of the real world.
- General-purpose OWL reasoning completeness. The reasoner is an OWL RL-style implementation with documented caveats, not an OWL DL reasoner.
- Actual production capacity, confirmed delay, or confirmed disruption from structural exposure alone.
- General belief maintenance or automatic revision of accepted knowledge.
- Complete temporal reconstruction of every prior accepted state.
- Complete PROV constraint compliance or PROV-O reasoning.
- Production-scale semantic validation performance.

Additional evaluated limitations:

- Evaluation worlds are synthetic. Comparative questions were deliberately selected.
- Extraction isolation is read-committed and assumes a quiescent source graph.
- Canonical identifiers are unique per type within a world, not globally.
- Bounded operational SPARQL is distinct from unbounded ontology semantics.
- The procedural quantity model currently accepts non-finite values that SHACL rejects. That procedural gap was left unrepaired.
- Initial semantic-profile observations from the first SHACL evaluation were not preserved and were not reconstructed.
- Historical immutability checks during the reasoning evaluation compared node and relationship counts. Later digest checks establish unchanged content during those later runs. They do not rewrite the earlier method.
- Ontology-guided construction remains unimplemented.

## Interfaces and boundaries

| Boundary | Authority |
|---|---|
| Operational write path | Neo4j plus procedural construction, promotion, and authorized updates. |
| Knowledge acceptance | Promotion policy and dataset validation. RDF export does not promote claims. |
| Retrieval and QA | Existing Neo4j retrieval strategies and answer-generation pipelines. |
| Semantic inspection | Offline RDF export, OWL reasoning, SPARQL, and SHACL. No write-back. |
| Experimental evaluation | Frozen artifacts, independent references, and isolated test-database materialization. |

These interfaces are intentional. The consolidation documents them. It does not unify them into a new framework.
