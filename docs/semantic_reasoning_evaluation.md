# Semantic Reasoning and SPARQL Evaluation

This document evaluates isolated OWL RL-style reasoning and SPARQL querying over accepted RDF graphs. Neo4j remains the operational knowledge graph. Inferred triples are not written back to Neo4j. Existing construction, retrieval, and question-answering pipelines are unchanged.

The evaluation is deterministic. It compares implemented reasoning and query results with independently computed references on the M1 synthetic world and the captured M5 development world. It does not estimate generalization to other datasets, and it does not use language models or natural-language query interpretation.

## Motivation and research questions

Accepted canonical knowledge is already stored and queried in Neo4j. The complementary RDF representation makes the same accepted facts available to ontology axioms and SPARQL. The scientific questions are whether the implemented reasoner derives the approved domain consequences, whether SPARQL can reproduce operational competency-query semantics, how materialized semantic properties change query formulation, and what representational and computational costs the current implementation incurs.

**RQ1.** Does the implemented reasoner derive exactly the domain knowledge expected from the approved ontology axioms?

**RQ2.** Can SPARQL reproduce the existing Q1–Q7 competency-query semantics over the RDF representation?

**RQ3.** How does materialized semantic knowledge change query formulation and execution while preserving equivalent answer semantics?

**RQ4.** What are the observed costs of ontology loading, closure materialization, additional inferred triples, and query execution in the current implementation?

## Existing ontology and RDF representation

Ontology version `1.1.0` declares Supplier and Customer as subclasses of Organization, inverse properties, unbounded transitive BOM dependence, production association, and structural exposure. Qualified relationship resources record relationship identity and optional attributes. Export mapping version `1.0.0` produces the accepted RDF instance graph.

Four graph representations are distinguished:

| Representation | Contents |
|---|---|
| G-explicit | Accepted RDF export. No reasoner-added domain conclusions. |
| G-closure | Complete closure of ontology plus G-explicit, including generic scaffolding and diagnostics. |
| G-inferred-domain | Newly inferred domain class and object-property triples projected by the existing reasoner. |
| G-query-materialized | G-explicit plus G-inferred-domain. Default materialized SPARQL graph. |

G-explicit is not mutated. The complete closure is retained as a diagnostic representation and is not silently substituted for the projected query graph. Ontology triples, explicit instance knowledge, generic closure additions, and domain inferences remain separate.

`--world` identifies the identity scope of an export. It does not load or materialize database contents. Evaluation used the isolated test database at `bolt://127.0.0.1:7688` after explicit materialization of each world. The M6 evaluation world was not used.

## Evaluation design

For M1 and M5, the accepted RDF graphs were regenerated from the materialized Neo4j graphs and compared with the approved M7.2 accepted-content digests. Canonical node and relationship counts were recorded before and after each world evaluation.

Operational equivalence compares three conditions against an independent Dataset reference:

| Condition | Engine | Graph |
|---|---|---|
| A | Existing Cypher competency queries | Materialized Neo4j graph |
| B | SPARQL competency queries | G-explicit |
| C | The same operational SPARQL queries | G-query-materialized |

Condition C preserves operational restrictions. Depth-bounded queries continue to consult direct `usedIn` relationships. Inferred unbounded properties are not substituted when that would change the question.

Ontology-level comparison uses a separate pair of SPARQL formulations that omit operational status and depth restrictions:

| Condition | Formulation |
|---|---|
| B-semantic | Joins, inverse traversal, and property paths over G-explicit |
| C-semantic | Lookup of inferred domain properties over G-query-materialized |

Small adversarial fixtures cover cases that the operational worlds do not contain. Those fixtures are independent of M1 and M5.

## Independent reference construction

The inference reference uses canonical Dataset records, set operations, adjacency, and graph traversal. It does not call `owlrl`, SPARQL, the reasoner projection, or previously observed inference counts.

The reference covers:

- Organization membership of Supplier and Customer individuals
- Inverses of `produces`, `usedIn`, and `places`
- Direct-or-indirect reachability induced by one or more `usedIn` edges
- Composition of `operates` and `produces`
- Structural order exposure through affected facilities, produced items, unbounded BOM parents, and explicit order requirements
- Structural customer exposure by composition with `places`

Already explicit facts are removed before the expected newly inferred set is formed. Supplier and Customer membership is not treated as mutual disjointness. Transitive dependence is not assumed irreflexive. Validated canonical BOMs in these worlds are acyclic; that is a data-integrity property.

The operational reference recomputes Q1–Q7 from the same Dataset records and the documented query contracts, including pending-order filters, depth bounds, witness paths, missing-entity behavior, and graph-scoped Q6/Q7 counts.

Agreement among Cypher and SPARQL is not treated as correctness. Each condition is compared with the independent reference.

## Inference correctness and completeness

Both evaluated graphs were publishable. No incompatibility diagnostics were present. Absence of diagnostics is not treated as proof of complete logical consistency.

Newly inferred domain triples matched the independent reference exactly.

| Family | M1 expected | M1 observed | M5 expected | M5 observed | Exact equality |
|---|---:|---:|---:|---:|---|
| Organization | 9 | 9 | 80 | 80 | yes |
| producedBy | 16 | 16 | 234 | 234 | yes |
| hasConstituent | 17 | 17 | 207 | 207 | yes |
| placedBy | 10 | 10 | 350 | 350 | yes |
| usedInTransitively | 27 | 27 | 1507 | 1507 | yes |
| hasProductionAssociation | 15 | 15 | 233 | 233 | yes |
| structurallyExposesOrder | 22 | 22 | 4375 | 4375 | yes |
| structurallyExposesCustomer | 15 | 15 | 1171 | 1171 | yes |
| Total | 131 | 131 | 8157 | 8157 | yes |

Precision and recall were 1.0 on every non-empty family. No unexpected inference category was produced. Empty-set ratios are reported as undefined by the comparison metric; the evaluated families were non-empty.

This result evaluates the approved domain inference semantics over these graphs. It does not establish correctness or completeness of the reasoning library for arbitrary ontologies, and it is not a claim of complete OWL 2 RL or OWL DL entailment.

A contradictory fixture that asserted Organization membership of a Facility was fail-closed: the graph was marked incompatible and inferred domain triples were not published as validated query knowledge.

## Operational SPARQL and Cypher equivalence

The operational SPARQL module implements Q1–Q7 with validated parameter binding. Standard SPARQL 1.1 does not provide Cypher-style `*1..10` repetition. Bounded traversal is therefore expressed as a deterministic UNION of fixed-length `usedIn` sequences. Q3 uses one through `max_depth` hops. Q4 and Q5 use zero through `max_depth` hops, including direct order exposure.

Zero-hop identity is expressed as a `canonicalId` join. In RDFLib 7.6.0, `BIND` or `FILTER` equality did not reliably constrain an endpoint that later patterns also bind. That engine behavior was observed during evaluation and corrected in the query construction. The initial M1 operational discrepancy is preserved under `artifacts/m7_3/initial_observed/`.

A later review found that the `canonicalId` join alone could select another resource with the same identifier string. Canonical identifiers are unique per type within a world, not globally. The current query keeps the join and additionally requires `FILTER(sameTerm(start, end))`. Operational queries remain single-world scoped by `world_id`. The M7.3 artifacts were not rewritten. The correction and its regression tests are recorded with the later integrity-validation work.

Comparison contracts distinguish core identities, associated attributes, aggregate counts, and witness paths. Q3 and Q5 enumerate explicit path witnesses. A set of reachable endpoints is not treated as equivalent to a set of paths.

After the zero-hop correction, every attempted instance matched the independent reference for core answers and the evaluated attributes or paths.

| World | Query | Instances | A core | B core | C core | Path matches |
|---|---|---:|---:|---:|---:|---|
| M1 | Q1 | 6 | 6 | 6 | 6 | n/a |
| M1 | Q2 | 16 | 16 | 16 | 16 | n/a |
| M1 | Q3 | 16 | 16 | 16 | 16 | 16/16/16 |
| M1 | Q4 | 4 | 4 | 4 | 4 | n/a |
| M1 | Q5 | 4 | 4 | 4 | 4 | 4/4/4 |
| M1 | Q6 | 4 | 4 | 4 | 4 | n/a |
| M1 | Q7 | 1 | 1 | 1 | 1 | n/a |
| M5 | Q1 | 63 | 63 | 63 | 63 | n/a |
| M5 | Q2 | 201 | 201 | 201 | 201 | n/a |
| M5 | Q3 | 201 | 201 | 201 | 201 | 201/201/201 |
| M5 | Q4 | 40 | 40 | 40 | 40 | n/a |
| M5 | Q5 | 40 | 40 | 40 | 40 | 40/40/40 |
| M5 | Q6 | 40 | 40 | 40 | 40 | n/a |
| M5 | Q7 | 1 | 1 | 1 | 1 | n/a |

The instance counts include one missing-entity case for each parameterized family. Empty answers and missing entities matched. No query errors or timeouts occurred. Sampling was not used.

Q7 counts distinct known producing facilities and excludes items with zero known producers. The implementation retrieves production rows with SPARQL and performs the distinct count in a small normalization step. That count remains a closed-world graph computation. It is not encoded as OWL exact cardinality.

Q6 uses explicit membership of producing facilities and negation over the known affected-facility set. Absence from that set is not interpreted as verified real-world safety.

Missing lead time remains unbound. Known zero lead time remains zero.

## Ontology-level query abstraction

Explicit and materialized semantic formulations answered the same ontology-level questions and matched the independent reference on both worlds.

| Semantic question | Explicit formulation | Materialized formulation | M1 instances | M5 instances |
|---|---|---|---:|---:|
| Organizations | Supplier or Customer type | Organization membership | 1 set | 1 set |
| Facilities producing an item | reverse `produces` | `producedBy` | 15 | 200 |
| Direct or indirect BOM parents | `usedIn+` | `usedInTransitively` | 15 | 200 |
| Supplier production association | `operates`/`produces` join | `hasProductionAssociation` | 4 | 40 |
| Structurally exposed orders | affects/produces/`usedIn*`/requiredBy | `structurallyExposesOrder` | 3 | 39 |
| Structurally exposed customers | exposure pattern plus `places` | `structurallyExposesCustomer` | 3 | 39 |

Representative explicit structural exposure:

```sparql
SELECT DISTINCT ?oid WHERE {
  ?incident sc:affects ?facility .
  ?facility sc:produces ?item .
  ?item sc:usedIn* ?ordered .
  ?ordered sc:requiredBy ?order .
  ?order sc:canonicalId ?oid .
}
```

Representative materialized structural exposure:

```sparql
SELECT DISTINCT ?oid WHERE {
  ?incident sc:structurallyExposesOrder ?order .
  ?order sc:canonicalId ?oid .
}
```

The explicit formulation requires knowledge of the domain topology: which predicates connect incidents, facilities, items, orders, and customers, and that zero BOM hops are included by `usedIn*`. The materialized formulation replaces that topology with a named semantic property. The complexity moves into ontology design and offline materialization. Remaining operational filters, depth bounds, witness paths, and closed-world counts are still required when the question is the operational competency query.

## Semantic boundaries

The adversarial fixture contains a 12-hop BOM chain, a branch that creates two paths to `ITM-02`, pending/completed/cancelled orders, resolved and unknown-status incidents, known-zero and unknown lead times, and items with zero, one, and multiple known producers.

Observed intentional differences:

- Operational Q3 with `max_depth=10` excluded `ITM-12`. Unbounded explicit and materialized semantic queries included `ITM-12` and agreed with each other.
- Operational Q4 returned only pending order `ORD-P`. Ontology-level structural exposure also included completed `ORD-C` and cancelled `ORD-X`.
- Resolved and unknown incident status produced the same structural exposure set.
- Two distinct paths supported reachability of `ITM-02`. The inferred relation records the endpoint, not the path count.
- Known lead time `0` remained `0`. Missing lead time remained unknown.
- Q6 listed known unaffected alternatives `FAC-B` and `FAC-C` for the affected item. Q7 classified only `ITM-SOLO` as known single-sourced and excluded the zero-producer item.
- An incident with no affected facility had no exposed orders.
- A non-accepted `produces` assertion was kept outside G-explicit and did not create a domain inference.

These differences are expected. They are not counted as reasoning errors.

## Materialization and query costs

The measurements characterize this implementation on one machine. They are not general claims about RDF, SPARQL, OWL, Cypher, or graph databases.

Environment: Python 3.12.12, RDFLib 7.6.0, owlrl 7.6.2, Neo4j driver 5.28.8, Neo4j 5.26.4 Community, macOS arm64, 10 CPUs. Timing used `time.perf_counter`, two warm-up executions, seven recorded repetitions, reused connections and graph objects, and included SPARQL parsing and result materialization. The timeout bound was 30 seconds. No timing sample timed out.

| Cost | M1 | M5 development |
|---|---:|---:|
| Accepted RDF triples | 526 | 13659 |
| Ontology triples | 256 | 256 |
| Complete closure triples | 1862 | 33178 |
| Newly added triples | 1080 | 19263 |
| Domain-inferred triples | 131 | 8157 |
| Generic semantic additions | 949 | 11106 |
| Query-materialized triples | 657 | 21816 |
| Closure / (ontology + explicit) | 2.381 | 2.384 |
| (explicit + domain inferences) / explicit | 1.249 | 1.597 |
| Ontology loading | 0.0067 s | 0.0038 s |
| Accepted graph extraction and mapping | 0.0197 s | 0.2849 s |
| Reasoning and projection | 0.224 s | 6.972 s |
| Domain projection recompute | 0.00048 s | 0.0094 s |

Serialized Turtle size is reported separately from runtime memory. Memory was not measured.

Median query times on the preselected inputs:

| Workload | M1 median | M5 median |
|---|---:|---:|
| Q1 SPARQL B / C | 0.00256 / 0.00257 s | 0.00622 / 0.00627 s |
| Q3 SPARQL B / C | 0.05174 / 0.05175 s | 0.05595 / 0.05479 s |
| Q4 SPARQL B / C | 0.05520 / 0.05627 s | 0.12995 / 0.13134 s |
| Q7 SPARQL B / C | 0.00631 / 0.00621 s | 0.29317 / 0.29424 s |
| Structural exposure, explicit query on G-explicit | 0.00156 s | 0.00282 s |
| Same explicit query on G-query-materialized | 0.00155 s | 0.00281 s |
| Materialized exposure lookup | 0.00093 s | 0.00193 s |
| Transitive dependents, explicit / materialized | 0.00086 / 0.00085 s | 0.00113 / 0.00109 s |
| Cypher Q1 / Q3 / Q4 / Q7 | 0.00208 / 0.00101 / 0.00097 / 0.00070 s | 0.00107 / 0.00127 / 0.00141 / 0.00154 s |

The diagnostic comparison shows that executing the explicit exposure query on the larger materialized graph was essentially unchanged. Replacing the join and path pattern with the inferred property reduced median time. That separation is approximate: the formulations still differ.

Cypher timings are contextual measurements of the existing Neo4j driver architecture. They are not evidence that one query language or graph model is intrinsically faster. Bounded SPARQL UNIONs are substantially more expensive in this RDFLib implementation than the corresponding Cypher traversals.

Illustrative amortization uses `materialization_cost + n × materialized_query_cost` against `n × explicit_query_cost`. For structural exposure, the measured descriptive break-even was about 356 queries on M1 and about 7857 queries on M5. Transitive lookup savings were much smaller, with descriptive break-even counts of about 12718 and 189288. Operational Q3 showed no finite break-even on M1 and a descriptive break-even near 5995 queries on M5; that M5 difference is small relative to a query that still performs bounded path enumeration. These figures are workload-dependent estimates. Materialized knowledge is reusable only while the accepted graph is unchanged.

## Limitations

- The evaluation covers two accepted worlds and a small adversarial fixture.
- The independent reference evaluates approved domain axioms over these graphs. It is not a second general-purpose reasoner.
- SPARQL path enumeration is implemented for Q3 and Q5 by explicit fixed-length witnesses. Property-path connectivity alone would not preserve distinct paths.
- Q7 distinct counting is a normalization over SPARQL production rows.
- RDFLib evaluation is in-process. Cypher evaluation includes database, driver, and transport effects.
- Extraction assumes an identified quiescent graph under Neo4j read-committed isolation.
- **Current-status note.** This evaluation did not implement assertion export or a provenance ontology. Those complementary representations were added later and are documented in `docs/semantic_provenance.md`. The reasoning and SPARQL results above remain the record of this evaluation. Offline SHACL validation is documented in `docs/semantic_validation.md`.
- Historical immutability verification for this evaluation compared canonical node and relationship counts. Later digest checks do not rewrite that method.
- Timing observations are not required to be identical across runs. Semantic digests and set comparisons are the reproducibility criteria for answers.

## Architectural implications

The accepted RDF export can support exact domain inference and operational SPARQL answers for the evaluated worlds, provided operational restrictions remain in the query. Materialized semantic properties simplify ontology-level question formulation. They do not replace bounded operational traversal, pending-order filters, witness paths, or closed-world counts.

Neo4j should remain the operational store. Offline reasoning and SPARQL are complementary inspection and evaluation surfaces. Detected incompatibilities must continue to fail closed before inferred knowledge is treated as validated.

Integrity validation of accepted graphs is documented in `docs/semantic_validation.md`. Further operational query-architecture changes are not required by the reasoning evaluation.
