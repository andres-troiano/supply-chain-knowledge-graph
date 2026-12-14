# Semantic Integrity Validation

This document evaluates declarative integrity validation of accepted RDF knowledge. Neo4j remains the operational knowledge graph. SHACL is used as an offline inspection layer. Validation does not write to Neo4j, repair graphs, promote knowledge, or resolve entities.

The evaluation uses the versioned ontology `1.1.0`, export mapping `1.0.0`, and the canonical and semantic SHACL profiles at version `1.0.0`. It covers a tiny accepted fixture, independently specified valid and invalid cases, and the accepted M1 and M5 development graphs. A later complementary provenance profile validates assertion and provenance graphs and is documented in `docs/semantic_provenance.md`. That provenance profile is now versioned separately as `1.0.1`. Canonical export validation continues to target G-explicit only.

## Motivation

Accepted supply-chain graphs already encode entity attributes, direct relationships, qualified relationship resources, and partial knowledge. OWL reasoning can derive classifications, inverses, and transitive dependence. It does not replace checks that an accepted order has a status, that a BOM quantity is positive, or that a facility has one operator.

The questions examined here are:

- Which reviewed integrity constraints can be expressed with SHACL Core and SHACL-SPARQL?
- How closely does SHACL reproduce procedural validation for semantically equivalent inputs?
- How do OWL reasoning and SHACL respond to incomplete, malformed, and incompatible knowledge?
- Which responsibilities should remain procedural?

## Reasoning and integrity validation

OWL reasoning derives consequences from the approved ontology. SHACL checks whether a graph satisfies declared integrity constraints. The two operations answer different questions.

A missing order status is a validation failure. The reasoner does not invent the missing status, and absence of a status is not an OWL incompatibility.

An untyped resource used as the subject of `produces` can later be classified as a Facility from the property domain. That inferred classification does not restore the explicit type required by the canonical export.

A Facility asserted to be an Organization is logically incompatible with the declared disjointness. The reasoner reports that incompatibility. SHACL reports it only because the disjointness constraint is also represented in the shapes. An incompatible reasoning result is not published as validated knowledge.

Two suppliers operating one facility violate the accepted-graph cardinality contract. OWL does not treat that fact as equality of the suppliers and does not necessarily report incompatibility.

## Validation architecture

The isolated component lives under `src/supply_chain_kg/ontology/validation/`. It loads one of three versioned shape profiles, validates a clone of the input graph, and returns a structured outcome.

Each outcome records execution status, conformance, profile, shapes version, inference setting, normalized diagnostics, and the complete SHACL report graph. Diagnostics include constraint identifier, focus node, result path, constraint component, source shape, severity, offending value, and message. Constraint identifiers are stable shape names. Engine-generated messages are retained, not used as the sole correctness criterion.

Statuses distinguish a conforming graph, a non-conforming graph, invalid shapes, and validator execution failure. An execution failure is not reported as successful detection of invalid data. Validation runs with inference explicitly set to `none`. The caller's data graph and shapes graph remain unchanged.

Shapes are stored as Turtle:

- `src/supply_chain_kg/ontology/shapes/shared.ttl`
- `src/supply_chain_kg/ontology/shapes/canonical_export.ttl`
- `src/supply_chain_kg/ontology/shapes/semantic.ttl`

The shapes IRI is `https://supply-chain-kg.invalid/shapes/1.0.0`. The previously evaluated integrity shapes digest remains `ce7a1a4f3bc43dda86ba9ffd3d6555c7416d948bee92761c4458d584e3c67f6d`. That historical digest hashes `shared.ttl`, `canonical_export.ttl`, and `semantic.ttl`. It is preserved as the identity of the evaluated canonical and semantic profiles.

Current profile identities:

| Profile | Version | Loaded files | Current content digest |
|---|---|---|---|
| Canonical export | `1.0.0` | `shared.ttl`, `canonical_export.ttl` | `22f7591ba680ba2ca2983823eb4bd8c91860041a5a4184c2815ca0fb924a54dd` |
| Semantic | `1.0.0` | `shared.ttl`, `semantic.ttl` | `b8112c5c7b57212bd5531f6f6dc14cc8d6b6f870804a9f0fee5aa5a58decef83` |
| Provenance | `1.0.1` | `provenance.ttl` | `ca034315b93e7ee54ec5bf6f5db6d52a9e6a36b918281ceeeeb9ba5cac471c0d` |

The frozen evaluation manifests under `artifacts/m7_4/` retain the historical combined integrity digest. They are not rewritten to the later per-profile digests.

## Constraint inventory and scope

The inventory in `artifacts/m7_4/constraint_inventory.json` is grounded in the current models, dataset validator, ingestion guards, RDF mapping, and ontology. It distinguishes canonical model constraints, dataset-level checks, ingestion policies, RDF representation constraints, and proposed semantic checks.

Several reviewed constraints are not continuously enforced by Neo4j after ingestion. Dataset validation rejects duplicate identifiers, missing references, BOM cycles, orders without items, and incidents without affected facilities. Facility operator uniqueness is represented by `FacilityRecord.supplier_id` and an ingestion ownership guard, not by a separate dataset count of operators. SHACL evaluates the accepted graph contract without claiming that Neo4j rechecks every constraint on later reads.

IRI minting, percent-encoding, knowledge promotion, source authority, authorization, entity resolution, and transactional write protection remain procedural. Q7 single-source counting remains a query computation, not an integrity failure.

One audited discrepancy is material. `PositiveQuantity` uses `gt=0` and does not reject a non-finite quantity. The procedural validator therefore accepts infinity. The independent integrity contract treats a non-finite quantity as invalid. SHACL checks finiteness with a SPARQL constraint. The procedural validator was not changed to improve agreement.

The reviewed inventory contains 30 entries. Twenty-five are represented in SHACL. Five are intentionally retained as procedural responsibilities. Six represented constraints use SHACL-SPARQL: finite quantity, BOM acyclicity, scoped identifier uniqueness, single-world scope, qualified correspondence, and exclusion of derived export predicates. Lead-time finiteness is also checked with SPARQL. This coverage describes the reviewed inventory of this project. It is not a general measure of SHACL expressivity.

## Validation profiles

Canonical export integrity validates G-explicit before reasoning. It requires explicit canonical types, direct and qualified relationship correspondence, closed export shapes, and the absence of derived predicates and `Organization` membership. Closed shapes are limited to this profile. They reject unexpected properties on canonical entities and qualified resources while ignoring `rdf:type`.

Semantic integrity may be evaluated on G-explicit or on G-explicit plus domain inferences. It keeps attribute, vocabulary, endpoint, cardinality, identity, and BOM constraints. It permits inferred `Organization` membership, inverse properties, and transitive dependence. It does not require qualified resources for inferred relationships. Present quantities and lead times remain numerically constrained.

The semantic profile is the inference-compatible subset used for the before-and-after reasoning comparison. Post-reasoning conformance does not imply that the original explicit graph satisfied the export contract.

## Representative shapes

Order status is a shared Core constraint:

```turtle
sh:path sc:orderStatus ;
sh:minCount 1 ;
sh:maxCount 1 ;
sh:datatype xsd:string ;
sh:in ( "pending"^^xsd:string "completed"^^xsd:string "cancelled"^^xsd:string ) .
```

Endpoint coverage does not rely only on `sh:targetClass`. A `produces` subject is targeted because it is the subject of that predicate:

```turtle
sh:targetSubjectsOf sc:produces ;
sh:class sc:Facility .
```

The canonical profile additionally requires the explicit type:

```turtle
sh:targetSubjectsOf sc:produces ;
sh:property [
  sh:path rdf:type ;
  sh:hasValue sc:Facility ;
  sh:minCount 1 ;
] .
```

`sh:class` is SHACL class membership. It is not treated as proof that the export asserted `rdf:type`.

BOM cycles are detected on the direct `usedIn` graph:

```sparql
SELECT $this WHERE {
  $this sc:usedIn+ $this .
}
```

Scoped uniqueness compares identifier, canonical type, and world segment. The same identifier string on an Item and a Facility is allowed. Mixed-world graphs are rejected by the single-world export contract.

## Validation benchmark

The case manifest is versioned in `artifacts/m7_4/case_manifest.json`. Expected outcomes were specified independently of both validators. Each mutation copies the tiny accepted graph. Original world artifacts are not modified.

The benchmark contains 41 cases: 12 positive controls and 29 negative cases. Positive controls include missing optional incident attributes, unknown lead time, known zero lead time, a positive fractional quantity, multiple producers, an item with no producer, a branching BOM, and a repeated identifier across canonical types. Supplier and Customer co-membership is evaluated on the semantic profile only, because the canonical Dataset model does not represent that dual typing.

Negative cases cover required attributes, conflicting scalar values, vocabulary, datatype, numeric range, non-finite and malformed numbers, invalid dates, endpoint typing, missing explicit types, dangling references, scoped identity, mixed worlds, operator and customer cardinality, order and incident completeness, BOM cycles, qualified-resource correspondence, and attribute placement.

Fifteen cases are not applicable to the procedural validator. Examples include conflicting literal status values, RDF datatype errors, untyped endpoints, duplicate qualified resources, and mixed-world graphs. Those cases have no manufactured Dataset counterpart.

## Procedural and declarative results

SHACL matched the independent expected outcome on all 41 applicable cases. Precision, recall, F1, and specificity were 1.0. There were no missed invalid cases, no false rejections, and no execution errors. Expected constraint identifiers were present whenever a case was expected to fail. Additional violations were recorded when one mutation affected more than one constraint. Raw result counts are not treated as independent defect counts.

On the 26 cases with a procedural counterpart, 25 agreed with the independent expected outcome and with SHACL. The remaining case is the non-finite quantity. Model construction rejected invalid statuses, categories, quantities, lead times, dates, and BOM self-loops before dataset validation. Dataset validation rejected dangling references, duplicate identifiers, orders without items, incidents without facilities, and multi-item cycles.

The procedural validator is not treated as ground truth. SHACL does not replace transaction guards, entity resolution, authorization, or promotion policy.

## Reasoning and validation comparison

Eight diagnostic fixtures were evaluated with the semantic profile before reasoning, OWL reasoning, and the same semantic profile after reasoning. Validation after reasoning was performed only when reasoning was compatible. Internal SHACL inference remained disabled.

| Case | SHACL before | OWL | SHACL after |
|---|---|---|---|
| Missing order status | nonconforming | compatible; status not inferred | nonconforming |
| Untyped `produces` subject | nonconforming | Facility type inferred | conforming |
| Facility also typed Organization | nonconforming | incompatible | blocked |
| Two operators of one facility | nonconforming | compatible | nonconforming |
| Production relation without lead time | conforming | compatible; lead time not inferred | conforming |
| Cyclic BOM | nonconforming | compatible; self-reachability inferred | nonconforming |
| Negative BOM quantity | nonconforming | compatible | nonconforming |
| Direct `produces` removed, qualified resource retained | semantic profile conforming; canonical profile nonconforming | compatible | semantic profile conforming |

The untyped facility case shows validation masking in a controlled form. Reasoning supplies the missing classification, and the inference-compatible class constraint then passes. The explicit export graph remains incomplete. Canonical export validation continues to require the explicit type and continues to fail on that graph.

Cycle self-reachability was inferred. That conclusion did not make the cyclic graph OWL-incompatible, and SHACL continued to reject the direct cycle.

The broken qualified representation is an export-integrity defect. The semantic profile does not require qualified correspondence, so it can conform while the canonical profile rejects the disagreement. OWL does not reconcile the two representations.

## Accepted-world results

Live extraction reproduced the approved digests:

| World | Digest | Canonical profile | Semantic profile before reasoning | Semantic profile after reasoning |
|---|---|---|---|---|
| M1 | `1d9ff245b8170216cbc9666259a0701e69036666312780f39b74e106e62ddc81` | conforming | conforming | conforming |
| M5 development | `7b25f01a97d8120be8c1c2ce60410d02c7c15a23f7ce59fc6b4b20ee8231cfb4` | conforming | conforming | conforming |

Reasoning was compatible on both worlds, so inferred domain knowledge remained publishable under the existing fail-closed rule. No world failure required a shapes or data correction.

Controlled mutations of isolated copies detected a missing order status, an introduced BOM cycle, an unsupported item category, a negative BOM quantity, and a duplicated item identifier on both worlds. The M1 identifier mutation also disturbed qualified correspondence because the copied item retained its original relationships. The M5 mutation reported the scoped uniqueness violation.

## Preflight observations

The earlier zero-hop SPARQL construction joined resources by `canonicalId`. Canonical identifiers are unique per type within a world, not globally. A focused regression showed that the same identifier string on another type or in another world could be selected by that join. The query now binds both endpoints through `canonicalId` and then requires `FILTER(sameTerm(start, end))`. Operational SPARQL queries remain single-world scoped: they bind individuals with one `world_id`. Mixed-world query graphs are outside that contract. Previous M7.3 artifacts were not rewritten.

M7.3 before-and-after graph verification compared canonical node counts and relationship counts. Counts alone do not establish content immutability. A supplementary non-destructive re-export compared content digests before and after the validation run. Both digests were unchanged and matched the approved representations. That supplementary check is recorded in `artifacts/m7_4/preflight.json`.

## Diagnostic examples

An order without `orderStatus` fails `ENT-ORDER-STATUS` on focus node `.../order/ORD-A`. The reasoner leaves the status absent.

A facility whose explicit type was removed fails `TYPE-PRODUCES-SUBJECT` before reasoning. After reasoning, the semantic profile conforms because Facility membership was inferred. The canonical profile still fails because the explicit type is absent.

A BOM quantity of `-1.0` fails the canonical quantity constraint and the semantic quantity constraint. Reasoning does not replace that check.

## Computational costs

Timing used a monotonic high-resolution timer. Shapes and graphs were reused across repetitions. M1 used 2 warm-ups and 7 repetitions. M5 used 1 warm-up and 3 repetitions because validation was substantially more expensive. The recorded bound was 180 seconds; no timed validation exceeded it. Package versions were Python 3.12.12, RDFLib 7.6.0, owlrl 7.6.2, and pyshacl 0.40.2.

| Workload | Median | Dispersion |
|---|---:|---|
| Canonical shapes load | 0.009 s | single observation |
| Semantic shapes load | 0.004 s | single observation |
| M1 canonical validation | 4.274 s | 4.256–4.315 s |
| M1 semantic validation | 1.053 s | 1.023–1.092 s |
| M5 canonical validation | 112.876 s | 112.062–124.785 s |
| M5 semantic validation | 34.977 s | 34.975–35.358 s |
| M1 reasoning materialization | 0.211 s | single observation |
| M5 reasoning materialization | 6.654 s | single observation |

Conforming worlds produced zero validation results. Timing includes report construction inside the validator. These measurements describe this implementation and these graphs. They are not a general performance comparison of SHACL Core and SHACL-SPARQL. RDF export and OWL materialization costs are recorded separately from SHACL execution.

## Architectural implications

| Responsibility | Python | SHACL | OWL | Neo4j |
|---|---|---|---|---|
| Model parsing | current | not used | not used | not used |
| Required attributes | current | complementary offline check | does not require them | not continuously rechecked |
| Datatype constraints | current record parsing | complementary RDF check | OWL RL datatype support is limited | storage types only |
| Controlled vocabularies | current enums | `sh:in` | not a closed vocabulary check | not continuously rechecked |
| Numeric restrictions | current, except finite quantity | complementary, including finiteness | does not enforce positivity | not continuously rechecked |
| Endpoint typing | ingestion labels | target subject and object shapes | may infer class membership | relationship endpoints are labeled at write |
| Explicit type requirements | export mapping | canonical profile | inference can supply class membership | labels stored operationally |
| Graph-scoped identity uniqueness | dataset and database | SPARQL uniqueness and single-world scope | not encoded as keys | uniqueness constraints |
| Cardinality | model fields, dataset checks, ingest guards | inverse-path counts | not functional axioms | not continuously rechecked |
| BOM acyclicity | dataset cycle detection | direct `usedIn` SPARQL | transitivity may derive self-reachability | not continuously rechecked |
| Qualified relationship consistency | export mapping | canonical profile | does not reconcile representations | not an RDF concern |
| Logical classification | not the authority | may require explicit types | current | not used |
| Logical incompatibility | fail-closed publication rule | only if represented | current diagnostic | not used |
| Entity resolution | current | not proposed | not used | not used |
| Knowledge promotion | current | possible later candidate check, not implemented | not used | current write boundary |
| Source authority | current | not proposed | not used | not used |
| Authorization | current | not proposed | not used | current |
| Transactional write protection | current | not on the write path | not used | current |
| Provenance and evidence | current pipeline | not represented | not used | stored separately |

Overlapping checks are useful as defense in depth only when each layer keeps its own contract. Procedural models reject values that cannot be constructed. SHACL inspects the RDF representation, including graphs that never passed through those constructors. OWL classifies and reports selected incompatibilities. Neo4j remains the operational store and write boundary.

SHACL could later inspect candidate facts or construction deltas before promotion. That use is an assessment only. It is not implemented, and it would still require procedural authority, authorization, and promotion policy.

Initial semantic-profile observations from the first validation evaluation were not preserved. They were not reconstructed. The frozen artifacts record the corrected evaluation. Later digest checks of accepted graphs are supplementary evidence for those later runs. They do not rewrite the count-based historical immutability check used during the earlier reasoning evaluation.

## Limitations

- The benchmark is deterministic and independently specified. It is not a statistical sample of operational failures.
- Closed shapes apply only to the canonical export profile. Future provenance links are outside that profile.
- Identifier uniqueness uses the world segment of the export IRI. Full IRI minting and percent-encoding remain procedural.
- Mixed-world graphs are rejected by the accepted validation contract. Operational SPARQL queries are separately single-world scoped.
- RDFLib may warn when a malformed literal cannot be converted. The malformed value still reaches SHACL and is rejected.
- `xsd:date` remains a representation datatype even though it is outside the OWL 2 RL datatype list.
- SHACL validation is offline. It is not integrated into Neo4j writes or knowledge construction.
- Timing results are specific to this machine, these graphs, and this validator.
