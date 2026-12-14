# RDF Knowledge Representation

This document describes the complementary RDF representation of accepted canonical knowledge. Neo4j remains the operational store. The RDF export is offline, read-only, and does not write inferred triples back to the graph.

## Motivation

The operational graph already stores accepted entities, direct relationships, relationship attributes, and partial knowledge. A formal RDF representation makes that accepted content inspectable with the complementary ontology without changing construction, retrieval, or question answering.

The representation question is whether the accepted canonical graph can be expressed in RDF without materially changing its information content or semantic commitments.

## Source of truth

The export source is a named snapshot of the materialized accepted canonical graph. Extraction reads domain nodes and domain edges after integration, resolution, construction, promotion, partial-knowledge handling, and authorized updates.

Documentary assertions, retrieval payloads, Semantic GraphRAG contexts, and Text-to-Cypher schemas are not authoritative representations of stored properties. Retrieval contracts can disagree with stored canonical attributes. The exporter uses the canonical storage model and the actual graph contents.

A validated Dataset may be used as an independent structured reference where its semantics match the materialized graph. A Dataset conversion is not a Neo4j extraction and is not reported as verification of the live extraction boundary.

## Architecture

The pipeline has distinct stages:

1. Read-only Neo4j snapshot extraction
2. Explicit canonical snapshot representation
3. Deterministic RDF mapping
4. RDF serialization
5. Snapshot manifest generation
6. Export fidelity verification

Mapping is independently testable from a snapshot without a live database. There is one mapping implementation.

Extraction uses allowlisted `MATCH` queries inside one `execute_read` transaction. It does not use APOC, generated Cypher, retrieval convenience APIs, or automatic fallback to another database. Writes are rejected by construction of the query set. Result summaries must report a read query type.

Neo4j uses read-committed isolation by default. A read transaction alone does not guarantee a repeatable snapshot if concurrent writers mutate the graph. Extraction is therefore performed against an identified, quiescent graph. Concurrent mutation is outside the tested guarantee. No stronger snapshot isolation is claimed.

## Entity mapping

| Neo4j label | RDF class |
|---|---|
| Supplier | `sc:Supplier` |
| Facility | `sc:Facility` |
| Item | `sc:Item` |
| Customer | `sc:Customer` |
| Order | `sc:Order` |
| Incident | `sc:Incident` |

Each exported entity receives a world-scoped IRI, an explicit canonical `rdf:type`, `sc:canonicalId`, and every supported attribute actually present.

Stored attributes:

| Entity | Attributes |
|---|---|
| Supplier | `id`, `name` |
| Facility | `id`, `name`, `country`, `city` |
| Item | `id`, `name`, `category` |
| Customer | `id`, `name` |
| Order | `id`, `status`, `due_date` |
| Incident | `id`, optional `type`, `status`, `start_date`, `description` |

Supplier and Customer country are not stored and are not invented. Facility operator and Order customer remain relationships. Item categories remain attributes. Organization membership is an inference, not an explicit exported type.

## Datatype mapping

| Source kind | RDF representation |
|---|---|
| strings and controlled vocabulary values | `xsd:string` |
| lead time integers | `xsd:integer` |
| quantities | `xsd:double` |
| calendar dates | `xsd:date` |

Quantities are mapped through Python `float` without rounding. Equality is exact float identity after that mapping. No tolerance is applied.

`xsd:date` matches the canonical calendar-date model. It is outside the OWL 2 RL datatype list. Representation is distinct from datatype reasoning.

## Partial knowledge

Missing optional values remain absent. The exporter does not emit default incident status, default incident type, zero lead time for unknown lead time, or empty strings for missing optional fields. A known lead time of zero is exported as `"0"^^xsd:integer`.

## Relationship mapping

| Neo4j relationship | RDF predicate |
|---|---|
| OPERATES | `sc:operates` |
| PRODUCES | `sc:produces` |
| USED_IN | `sc:usedIn` |
| REQUIRED_BY | `sc:requiredBy` |
| PLACES | `sc:places` |
| AFFECTS | `sc:affects` |

Endpoint identity, direction, and predicate meaning are preserved. Inverse and derived predicates are not exported as accepted facts. Direct `USED_IN` remains direct. `REQUIRED_BY` remains explicit order-line demand. Incident effects are not expanded to sibling facilities.

## Qualified relationships

Every accepted relationship remains a direct object-property triple. It also receives a deterministically identified resource:

| Predicate | Resource class |
|---|---|
| OPERATES | `sc:OperatesRelation` |
| PRODUCES | `sc:ProductionRelation` |
| USED_IN | `sc:BOMRelation` |
| REQUIRED_BY | `sc:OrderLineRelation` |
| PLACES | `sc:PlacesRelation` |
| AFFECTS | `sc:AffectsRelation` |

A production resource is created even when lead time is unknown. Relationship identity does not depend on quantity, lead time, Neo4j internal IDs, export time, or snapshot identity.

If a source edge stores `fact_id`, that value is copied to `sc:canonicalFactId`. Absence of `fact_id` does not invent provenance. A `CanonicalFact` node without a corresponding domain edge is not treated as an accepted relationship.

Qualified resources and direct triples are generated from the same snapshot record. They must agree on endpoints and attributes. No axiom lets a qualified or claim resource generate a canonical domain edge.

## Identity and snapshots

Entity IRIs:

```text
https://supply-chain-kg.invalid/world/{world_id}/{entity_type}/{canonical_id}
```

Relationship IRIs:

```text
https://supply-chain-kg.invalid/world/{world_id}/relation/{predicate}/{subject_type}/{subject_id}/{object_type}/{object_id}
```

Independent worlds do not share individual IRIs merely because canonical identifiers coincide. Snapshots of the same world reuse the same world identifier, so individual identity remains stable. Snapshot identity is not part of individual identity. Different IRIs are not, by themselves, OWL inequality.

## Manifests

Each export writes a machine-readable manifest with world identity, snapshot identity, source description, extraction timestamp, ontology identity and version, mapping version, construction policy version when established, provenance-presence flag, counts, missing optional counts, accepted triple count, content digest, warnings, and limitations.

Extraction timestamps are volatile. The accepted-content digest hashes a sorted N-Triples representation of the accepted graph and excludes timestamps and self-referential digest metadata.

## Graph organization

The ontology remains separately identifiable from instance data. The accepted export contains explicit accepted knowledge only. Inferred triples are produced later by the isolated reasoner and are not written into the accepted graph. A complementary provenance export may add assertion and provenance named graphs without changing accepted RDF content. Named graphs are partitions rather than a belief model. Details are in `docs/semantic_provenance.md`.

The default serialization is Turtle plus a JSON manifest. TriG is available as an optional dataset serialization and is not required for ordinary export.

## Epistemic boundaries

The exporter does not resolve identities, re-evaluate promotion, promote rejected claims, convert documentary claims into domain facts, retract accepted relationships because a negative claim exists, replace accepted values with alternate AttributeFacts, infer negative knowledge from missing edges, or apply `owl:sameAs`.

The accepted RDF export is not a lossless representation of the entire Neo4j database or its provenance overlay.

Unexpected canonical properties, unsupported datatypes, malformed identities, duplicate relationships, and invalid endpoints fail the export. An export with unresolved fidelity errors is not reported as successful.

## Fidelity evaluation

The reference is the captured accepted snapshot, not the reasoner closure. Where an independent structured Dataset is available, extraction is also compared with that Dataset.

Comparisons are identity-aware. Principal acceptance is exact set equality for entities, direct relationships, attributes, and qualified resources. Precision and recall use the denominators `true_positives + false_positives` and `true_positives + false_negatives`. Aggregate scores are not used to conceal discrepancies.

## Reproducibility

Repeated export of the same captured snapshot is required to preserve entity IRIs, relationship IRIs, literal mappings, counts, and the accepted-content digest. Serialization and reload must preserve semantic content. Turtle statement order is not a measure of equivalence.

The tested guarantees are semantic content reproducibility and repeated extraction from an unchanged quiescent source graph. Byte-identical Turtle files are not claimed.

## Reasoning smoke test

The existing OWL RL-style reasoner can consume an exported accepted graph. Representative checks include Organization classification, inverses, transitive dependence, production association, and structural exposure. The accepted graph must remain unchanged.

`owlrl` reports disjointness problems as diagnostic triples rather than exceptions. A closure with detected incompatibilities is not treated as validated inferred knowledge. Absence of diagnostics is not proof of complete logical consistency.

## Execution

```bash
uv run --locked python -m supply_chain_kg.ontology.export \
  --world m1 \
  --uri bolt://127.0.0.1:7688 \
  --password changeme-test-password \
  --snapshot-id m1-accepted-1 \
  --out artifacts/m7_2/m1 \
  --smoke
```

```bash
uv run --locked python -m supply_chain_kg.ontology.export \
  --world m5-development \
  --uri bolt://127.0.0.1:7688 \
  --password changeme-test-password \
  --snapshot-id m5-development-accepted-1 \
  --out artifacts/m7_2/m5_development \
  --smoke
```

The URI must be explicit. `--world` selects the identity scope and the independent structured reference. It does not select, load, or materialize database contents. The operator must first place the intended accepted graph on the identified database.

Safe M1 sequence on the isolated test database:

1. Verify `bolt://127.0.0.1:7688` and Docker identity `sckg-neo4j-test`.
2. Clear only that test graph through the established safety-checked procedure.
3. Ingest `data/synthetic`.
4. Export with `--world m1` and the explicit test URI.

Safe M5 development sequence on the isolated test database:

1. Verify the same test target.
2. Materialize the captured combined graph and provenance bundle through the established M5 materialization procedure.
3. Export with `--world m5-development` and the explicit test URI.

Export from the development port requires `--allow-development-read` and remains read-only. Do not substitute the development database for the isolated test graph.

The equivalent CLI command is `supply-chain-kg export-rdf` with the same arguments.

## Limitations

- Accepted export remains independent of the complementary provenance overlay documented in `docs/semantic_provenance.md`.
- Offline SHACL validation of accepted RDF is documented in `docs/semantic_validation.md`. It is not part of export or the Neo4j write path.
- Semantic reasoning and SPARQL competency evaluation are documented in `docs/semantic_reasoning_evaluation.md`.
- `xsd:date` is preserved despite the OWL 2 RL datatype limitation.
- Extraction isolation is read-committed and assumes a quiescent source graph.
- The M6 evaluation world is not used for this representation work.
