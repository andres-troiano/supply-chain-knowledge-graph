# Formal Domain Ontology

This document describes the complementary formal semantic layer for the supply-chain knowledge graph. Neo4j remains the operational representation. RDF and OWL provide an isolated, offline vocabulary and reasoning surface. Inferred triples are not written back to Neo4j. Existing construction, retrieval, and question-answering pipelines are unchanged.

The ontology is designed to target the OWL 2 RL profile. That statement records design intent and the checks performed with the selected rule engine. It is not a formally verified profile-compliance certificate.

## Motivation

The operational graph already distinguishes accepted domain facts from documentary claims, computes structural exposure, and treats missing descriptive values as unknown. Those commitments were previously encoded in application models, Cypher, and promotion policy. A formal ontology makes a selected subset of the domain vocabulary and its logical consequences explicit, so that classification, inverse access, transitive dependence, and property-chain exposure can be inspected independently of Neo4j traversal.

OWL is used for declarative domain semantics and selected logical consequences. Integrity validation of accepted graphs is documented separately in `docs/semantic_validation.md`. Application logic remains responsible for entity resolution, knowledge promotion, source authority, authorization, mutable operational state, closed-world counts and negation, bounded structural queries, and answer validation.

## Architecture

The semantic layer is complementary:

- Neo4j remains the operational knowledge graph.
- Reasoning is offline and isolated.
- The reasoner consumes an explicit input graph containing only the ontology and accepted domain facts.
- Assertion and provenance graphs are not part of that reasoning input.
- Named graphs partition data. They are not a belief or truth model.

Conceptual partitions for the semantic layer:

1. Domain ontology graph
2. Assertion and provenance ontology graph
3. Accepted knowledge graph
4. Assertion graph
5. Provenance graph
6. Inferred knowledge graph

Ontology loading, accepted-graph construction from fixtures or export, isolated reasoning, inferred-triple separation, SPARQL evaluation over accepted graphs, SHACL integrity validation, and a complementary assertion and provenance representation are implemented. The assertion and provenance ontology is a separate module. Details are in `docs/semantic_provenance.md`. The implemented named graphs also include a distinct assertion-and-provenance ontology partition.

Documentary claims must remain claim resources. They must not be encoded as accepted domain predicate triples merely because their endpoints are resolved.

## Namespace and identity

Schema vocabulary:

- Ontology IRI: `https://supply-chain-kg.invalid/ontology`
- Version IRI: `https://supply-chain-kg.invalid/ontology/1.1.0`
- Version: `1.1.0`
- Term namespace: `https://supply-chain-kg.invalid/ontology#`

The `.invalid` host is reserved by RFC 2606. These identifiers are project-specific experimental names. They do not claim ownership of a public namespace.

Domain individual IRIs follow:

```text
https://supply-chain-kg.invalid/world/{world_id}/{entity_type}/{canonical_id}
```

Construction is deterministic. Components are percent-encoded. Entity type and world identity are part of the IRI, so the same canonical identifier string in two worlds, or on two entity types, yields distinct IRIs. Canonical identifiers are also stored as `canonicalId` values where fixtures include them. Neo4j internal identifiers are not used.

Independent worlds are distinct identity scopes. Snapshots of the same world should reuse the same `world_id` so individual identity remains stable.

Different IRIs are not logically distinct individuals solely because their names differ. OWL does not generally assume unique names. Shared `canonicalId` values do not cause automatic `owl:sameAs`. External source-record identifiers are not converted into canonical entity IRIs.

Source records, mentions, assertions, decisions, and canonical fact resources occupy separate identity spaces from accepted domain individuals. The complementary provenance representation now mints world-scoped IRIs for documents, assertions, decisions, propositions, attribute propositions, and source records. Mentions and events are not persisted as overlay nodes and are not reconstructed. Details are in `docs/semantic_provenance.md`.

## Domain vocabulary

### Classes

| Class | Role |
|---|---|
| `Organization` | Conceptual superclass for organizations |
| `Supplier` | Organization that may operate facilities; subclass of `Organization` |
| `Customer` | Organization that may place orders; subclass of `Organization` |
| `Facility` | Physical production site; disjoint from `Organization` |
| `Item` | Unified item class |
| `Order` | First-class order |
| `Incident` | First-class disruption event |

`Supplier` and `Customer` are not disjoint. The same organization may play both roles. There is no blanket pairwise disjointness among all domain classes.

Item categories remain attribute values: `component`, `subassembly`, `finished_product`, `raw_material`. They are not OWL subclasses. An item may participate in a BOM and also be ordered.

### Direct object properties

| Property | Domain | Range | Meaning |
|---|---|---|---|
| `operates` | Supplier | Facility | Supplier operates a facility |
| `produces` | Facility | Item | Known production association, not capacity or allocation |
| `usedIn` | Item | Item | Direct BOM participation, constituent to parent |
| `requiredBy` | Item | Order | Direct order-line demand |
| `places` | Customer | Order | Customer placed the order |
| `affects` | Incident | Facility | Facility-scoped incident impact |

Domain and range axioms support type inference. They are not equivalent to endpoint integrity validation. A reasoner may classify an untyped resource from its use in a triple. That classification is not a substitute for checking that an accepted graph used the intended labels.

`affects` does not propagate to sibling facilities of the same supplier. Structural exposure does not imply confirmed operational disruption.

### Inverse properties

| Direct | Inverse |
|---|---|
| `produces` | `producedBy` |
| `usedIn` | `hasConstituent` |
| `places` | `placedBy` |

### Transitive dependency

`usedIn` is a subproperty of `usedInTransitively`. `usedInTransitively` is transitive, with domain and range `Item`. It means direct-or-indirect BOM participation through one or more steps. It is not reflexive. `usedIn` itself is not transitive.

Direct relationship quantities are not inferred for indirect dependence. Quantity and lead time qualify relationships; they are not Facility or Item attributes. Qualified relationship resources are defined below and are used by the accepted RDF export.

The ontology defines unbounded transitive dependence. Operational transitive-dependency queries intentionally impose a maximum traversal depth. The two semantics are related but not identical. Standard SPARQL 1.1 property paths do not provide Cypher-style bounded repetition such as `*1..10`.

### Property chains

`hasProductionAssociation` (Supplier to Item):

```text
operates ∘ produces ⊑ hasProductionAssociation
```

The inferred relationship means that a supplier operates a facility that produces the item. It does not imply organization-level production without a facility, available capacity, commercial allocation, or exclusive sourcing.

`structurallyExposesOrder` (Incident to Order):

```text
affects ∘ produces ∘ requiredBy ⊑ structurallyExposesOrder
affects ∘ produces ∘ usedInTransitively ∘ requiredBy ⊑ structurallyExposesOrder
```

This property is independent of order status and of operational traversal bounds. A completed order may be structurally exposed in the ontology while remaining outside the operational pending-order exposure query.

`structurallyExposesCustomer` (Incident to Customer):

```text
structurallyExposesOrder ∘ placedBy ⊑ structurallyExposesCustomer
```

Neither exposure property implies confirmed delay, disruption, inventory shortage, order failure, or customer impact.

## Attributes and partial knowledge

Datatype properties cover canonical identifiers, names, facility country and city, item category, order status and due date, and incident type, status, start date, and description.

Missing optional values are represented by absence of the corresponding triple. Unknown incident status is not `open` or `resolved`. Unknown incident type is not a default type. Unknown lead time is not zero. OWL minimum-cardinality axioms are not introduced merely because a Pydantic field is required. Representation of a datatype value is separate from integrity constraints over that value.

Calendar dates use `xsd:date` to match the canonical model. `xsd:date` is outside the OWL 2 RL supported datatype list, which includes `xsd:dateTime` and `xsd:dateTimeStamp` instead. No OWL 2 RL datatype reasoning is claimed for dates. The selected rule engine may still parse date literals operationally.

## Reasoning

Implementation: RDFLib graphs and `owlrl` OWL 2 RL-style deductive closure.

Recorded configuration:

| Option | Value |
|---|---|
| Closure class | `OWLRL_Semantics` |
| `improved_datatypes` | `true` |
| `rdfs_closure` | `true` |
| `axiomatic_triples` | `false` |
| `datatype_axioms` | `false` |

The reasoner copies the ontology and accepted graphs into a working graph. Caller graphs are not mutated. Complete closure, newly added triples, and a domain-level projection are returned separately. Generic RDF, RDFS, OWL, and equality-related triples remain in the complete closure. A reflexive `owl:sameAs` triple is not an entity-resolution result.

The intended OWL inferences are exercised through the ontology axioms and the selected reasoner. There is no hidden procedural fallback that inserts the target triples.

Rule-based closure, detected incompatibility, data integrity validation, and complete logical consistency checking are distinct. The selected engine reports disjointness violations as diagnostic error triples and messages rather than by raising an exception. Failure to materialize a triple is not a general proof of logical non-entailment. Negative competency tests report that a conclusion was not derived by this reasoner and configuration.

## Competency examples

Positive examples exercised by the ontology and reasoner:

- A `Supplier` is classified as an `Organization`.
- An untyped subject of `produces` is classified as a `Facility`.
- `produces` yields inverse `producedBy`, and conversely.
- Direct `usedIn` yields `usedInTransitively`.
- A two-step BOM yields a transitive dependence that is not a direct `usedIn` edge.
- `operates` plus `produces` yields `hasProductionAssociation`.
- Direct and multi-level BOM paths yield `structurallyExposesOrder`.
- Order exposure plus `placedBy` yields `structurallyExposesCustomer`.
- One individual may be both `Supplier` and `Customer`.

Boundary examples:

- Transitive dependence does not become a direct `usedIn` edge.
- An acyclic fixture does not gain self-dependence.
- An incident affecting one facility does not affect a sibling facility.
- Missing producer information does not become negative production knowledge.
- One known producer does not become universal exclusivity.
- Missing incident status remains absent.
- Item category does not become an undeclared subclass.
- Shared identifier strings do not create `owl:sameAs` between distinct individuals.
- Structural exposure is not rewritten as confirmed delay.
- A supplier without a facility-production path does not receive `hasProductionAssociation`.
- A documentary claim kept outside the accepted reasoning input does not create a domain `produces` fact.
- A completed order can still be structurally exposed.

## Deliberately excluded semantics

The ontology does not introduce:

- Automatic `owl:sameAs` from canonical identifiers. Identity resolution is an application decision, not a naming side effect.
- `owl:hasKey` as a uniqueness validator. In OWL, `owl:hasKey` expresses identity semantics for individuals that share key values. It is not a database uniqueness constraint. Inverse-functional characteristics, when used, apply to object properties, not datatype properties.
- Functional or inverse-functional ownership axioms. Single-operator expectations remain integrity and ingest rules.
- Real-world exact producer cardinality. One known producer in a graph is not proof that exactly one producer exists.
- Closed-world completion or negative facts inferred from missing relationships.
- Universal sourcing-completeness assertions.
- Status-based deletion or retraction.
- Automatic promotion of documentary claims.
- Quantity or lead-time inference.
- OWL axioms intended to enforce BOM acyclicity.

These exclusions keep OWL reasoning from being presented as closed-world data validation.

## Relationship to the operational graph

The operational system continues to answer bounded structural questions in Neo4j. The ontology can infer a broader, unbounded structural exposure relation that ignores order status. Those results are complementary and must not be silently substituted for operational query answers.

Accepted Neo4j facts can be mapped into the accepted knowledge graph. The mapping is documented in `docs/rdf_knowledge_representation.md`.

Qualified relationship resources use this hybrid pattern:

- Direct domain predicate for traversal and reasoning
- Separate qualified relationship resource for identity and attributes
- Stable relationship identity independent of current attribute values
- Optional source `fact_id` copied only when the domain edge already stores one

Version `1.1.0` adds representation vocabulary only:

- Classes: `AcceptedRelation`, `OperatesRelation`, `ProductionRelation`, `BOMRelation`, `OrderLineRelation`, `PlacesRelation`, `AffectsRelation`
- Endpoint properties for those resources
- Datatype properties: `leadTimeDays` (`xsd:integer`), `quantity` (`xsd:double`), `canonicalFactId` (`xsd:string`)

These additions do not introduce domain/range, inverse, chain, or transitivity axioms. Direct-property inference from version `1.0.0` is unchanged. Existing competency fixtures remain valid because they do not use the new terms. Ontology version `1.1.0` does not itself add SHACL shapes or a provenance ontology. Offline SHACL shapes are maintained separately.

## Limitations

- Accepted RDF export is documented separately and does not write inferred triples to Neo4j.
- Offline SHACL validation is documented in `docs/semantic_validation.md` and is not part of the ontology axioms.
- The assertion and provenance ontology is a complementary module, not part of the domain OWL axioms. PROV-O alignment is selective and is documented in `docs/semantic_provenance.md`.
- No complete consistency checking.
- OWL 2 RL profile compliance is targeted, not formally verified.
- `xsd:date` is outside the OWL 2 RL datatype list.
- `owlrl` is a rule implementation with documented caveats; it is not a substitute for an OWL DL reasoner.
- Competency fixtures are synthetic and independent of the operational worlds.
- Operational SPARQL competency queries and their evaluation are documented separately.

## Implementation locations

- Ontology: `src/supply_chain_kg/ontology/vocab/supply_chain.ttl`
- IRI utilities: `src/supply_chain_kg/ontology/iri.py`
- Graph partitions and loading: `src/supply_chain_kg/ontology/graphs.py`
- Reasoning: `src/supply_chain_kg/ontology/reasoning.py`
- Tests: `tests/unit/ontology/`
- Fixtures: `tests/fixtures/ontology/`
- Accepted RDF export: `src/supply_chain_kg/ontology/export/`

Technical references: [OWL 2 Profiles](https://www.w3.org/TR/owl2-profiles/), [OWL 2 RDF-Based Semantics](https://www.w3.org/TR/owl2-rdf-based-semantics/), [RDFLib](https://rdflib.readthedocs.io/), [OWL-RL](https://owl-rl.readthedocs.io/).
