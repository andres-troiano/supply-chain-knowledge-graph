# M3.5b — Architecture Retrospective

**Project:** Supply Chain Knowledge Graph  
**Status:** Owner-approved design direction; M4 implementation pending  
**Date:** 2026-11-24  
**Scope:** Architectural lessons from M1–M3 and a deliberately bounded M4

## 1. Purpose and scope

This project is a learning and portfolio exercise in knowledge graph design, entity resolution, knowledge extraction, provenance, GraphRAG, semantic technologies, and experimental evaluation. Supply chain risk is the application domain, not a commitment to build a production-grade supply chain platform.

M1–M3 established a canonical property graph, integration of heterogeneous structured sources, document extraction, semantic assertions, entity linking, conservative knowledge construction, and downstream evaluation. M3.5a independently audited the experimental results and addressed selected implementation and reproducibility defects. The audit verdict was **PASS WITH DOCUMENTED LIMITATIONS**. Human semantic review remains deferred.

This retrospective records the design conclusions reached after those experiments. It distinguishes architectural direction from implementation commitments. Its principal outcome is a small M4 focused on partial knowledge and provenance, with a bounded demonstration of maintenance, rather than a general knowledge management system.

## 2. Experimental evidence

The following observations motivate the design changes. They are results of the synthetic M3 benchmark, not evidence of production performance.

| Observation | Architectural implication |
|---|---|
| Frozen X2 recovered 16 of 37 expected novel facts, with 0 false promotions against Reference A (F1 0.604). | Conservative construction can preserve precision while losing useful information. |
| Document enrichment increased Q4 F1 from 0.245 to 0.523 and Q5 customer F1 from 0.250 to 0.500. | Incomplete acquisition can still improve business queries substantially. |
| D1 (optional incident status) admitted four additional AFFECTS relations, all in Reference A. | Missing descriptive attributes should not automatically prevent acceptance of structural knowledge. |
| D2 (optional lead time) admitted two additional PRODUCES relations absent from Reference A; the audit considered them source-supported. | Benchmark membership and semantic support are distinct; the reference graph reflects the original completeness requirements. |
| V2 (stance relaxation) admitted the two reported-stance PRODUCES facts present only in Reference A; V5 (polarity relaxation) admitted two incorrect AFFECTS relations. | Attribution is not necessarily disqualifying; semantic safeguards must not be removed indiscriminately. |
| Held-out normalized event-type accuracy was 0.333 on 33 aligned events; qualified assertion F1 fell from 0.733 in development to 0.527 in held-out. Temporal scope and source stance were prominent disagreements. | Preserve original descriptions and qualifiers; reconsider classification and annotation contracts rather than forcing every concept into a closed vocabulary. |
| F7 identified an identifier-key mismatch (`product_code` versus `item_code`/`code`). Construction 1.2.0 recovered all three X4-target facts in a post-hoc replay (19/37; F1 0.679). | Explicit, versioned contracts between components matter; oracle interventions help localize failures. |

The original M3.4 evaluation remains the primary frozen result. Construction 1.2.0 results are post-hoc diagnostics, not a new independent held-out evaluation. D1/D2 and V2 observations do not by themselves validate a replacement acceptance policy. Quote validity is not semantic entailment; the owner has deferred manual review of the 14-claim sample and four targeted examples. Full downstream results for the D/V variants were not available in the archived summaries.

## 3. Adopted design principles

### 3.1. Separate structural validity, acceptance, and completeness

The original canonical model requires incident type, start date, status, and PRODUCES lead time at the application/dataset level. Neo4j's uniqueness constraints are not the source of those completeness requirements.

An assertion may be structurally valid and well supported while lacking a descriptive attribute. Conversely, a complete record may still be wrong or disputed. These concerns should be evaluated separately:

- **Structural validity:** compatible entity types, valid references, allowed values, and domain invariants.
- **Epistemic acceptance:** adequate semantic evidence, resolved identities, polarity, modality, source authority, and relevant temporal context.
- **Task-specific completeness:** enough information for a particular query or decision.

The canonical model should support unknown incident status, start date, canonical type, and production lead time. Known values must still satisfy the relevant validation rules. Unknown must not be encoded as a fabricated default, zero, or arbitrary date. A missing value is not a negative assertion; conflicting values are not equivalent to absent evidence. Preserve the reason for absence in assertions or decision metadata where available.

Keep the core supply-chain topology and identity constraints. Document-derived canonical incidents should have sufficient evidence of occurrence and at least one accepted AFFECTS relation for the current risk-analysis scope. Ambiguous entity references remain unmaterialized rather than creating arbitrary master entities.

Structural exposure queries do not require an incident's current status or a producer's lead time. An active-risk or planning application may require more information and must explicitly handle missing values. Existing Q4–Q7 results are structural, not proof of actual disruption, operational feasibility, or exhaustive knowledge of alternative suppliers.

### 3.2. Separate event identification from classification

The flat incident taxonomy mixes event origins, disruptions, and operational consequences. A flood may cause a power outage that suspends production; these are not necessarily mutually exclusive classifications of a single event.

For M4, retain the existing controlled categories for compatibility, allow an unknown canonical classification, and preserve source descriptions and raw type labels when available. A failed normalization is not sufficient reason to reject an otherwise supported incident.

A hierarchical or faceted ontology and explicit causal event relations are promising extensions, but are not required for current exposure queries. Do not infer causation from co-occurrence. Do not expand the taxonomy merely to match observed held-out examples. Explore formal semantic modeling separately in M7.

**Current-status note.** A complementary offline domain ontology and semantic inspection layer were implemented later. Hierarchical event types and causal event relations remain unimplemented. The M3 findings in this retrospective are unchanged.

### 3.3. Separate source assertions from accepted knowledge

Use a pragmatic hybrid representation:

- Persist source assertions, including supported but unaccepted, incomplete, negative, hypothetical, conflicting, or unresolved assertions, together with their evidence and processing outcomes. Preserve local references even if canonical identity is unresolved.
- Retain direct canonical relations such as PRODUCES and AFFECTS for efficient graph traversal. Do not treat unaccepted assertions as canonical positive edges.
- Link accepted relations and attribute values to the assertions or structured records that support them. Record acceptance decisions and reasons.

A source assertion records what a source says, not an unconditional statement of truth. The canonical graph represents the currently accepted interpretation under explicit policies. It is not independent evidence for the assertions that produced it.

The long-term architectural direction is a canonical projection derived from persisted evidence. **M4 does not require full replay-based reconstruction or an event-sourced rewrite.** Existing structured ingestion may remain in place, with sufficient lineage to explain canonical records. Keep the linkage and accepted state consistent on the supported ingestion and update paths; do not maintain two independently editable versions of accepted knowledge.

### 3.4. Provenance and source authority

Provenance must distinguish support for the existence of a relation from support for its attributes. A document confirming production may not support its lead time; a later document may supply that value. Use stable references to source records, assertions, and relevant attributes or evidence spans. Preserve extraction/linking/policy versions and decision reasons where applicable. Provenance for structured sources can use record identifiers, source/version metadata and fields rather than artificial text quotations.

Authority is specific to the knowledge being asserted, not a global ranking of structured versus unstructured sources. Retain ERP authority for master data and ownership, and existing structured-source precedence for conflicting sourcing attributes unless a narrow, explicitly justified update rule applies. Do not implement a general authority engine or probabilistic truth discovery in M4.

The universal endorsed-only gate is a candidate for a narrow conservative revision, not a requirement to accept all reported statements. Attribution, source stance, modality, polarity, and authority are distinct dimensions. If M4 changes this gate, define the trusted attributed-source cases explicitly, test them with positive and negative examples, and retain unsupported or uncertain statements without promoting them. Otherwise preserve the frozen gate and document the limitation. A report that repeats another source is not necessarily independent corroboration.

### 3.5. Conflicts and maintenance

Distinguish corroboration, completion of missing knowledge, changes in the world, corrections of previous claims, and unresolved conflicts. Only compare values as contradictory when their property, context, and relevant temporal scope are comparable. For M4, retain conflicting evidence and an explicit decision reason; keep the existing accepted value when authority policy resolves the choice, or leave the value unresolved when no value can be justified. An attribute conflict need not invalidate the structural relation.

An incident can be represented as soon as its occurrence is sufficiently supported. Unknown status is not `open`; lack of a closure notice does not prove an event is still active. Resolution updates the status without deleting the historical AFFECTS relation. Preserve publication/receipt dates and explicit event or validity dates if available; do not manufacture effective dates from publication dates.

Demonstrate maintenance only for a deliberately narrow case: a trusted, unambiguous update completing an unknown incident status (for example, a closure notice with an explicit incident identifier or verified mapping). Preserve the earlier assertion and evidence, keep incident identity stable, and make repeated ingestion idempotent. Ambiguous references must not trigger updates or automatic merges. General event coreference, conflict arbitration across time, retractions and production cessation are outside the M4 commitment.

## 4. M4 — Minimum implementation scope

The following stages replace the broader M4A/M4B roadmap discussed during the retrospective.

| Stage | Required scope | Boundary |
|---|---|---|
| **M4.1 — Partial Knowledge** | Make incident type, start date, status and PRODUCES lead time optional where appropriate; preserve descriptions/raw labels; update validation, ingestion and query handling; retain structural and semantic safeguards. | No new taxonomy, temporal interval algebra, or schema migration to RDF. |
| **M4.2 — Persistent Assertions & Provenance** | Persist existing document assertions and their outcomes; provide lineage for structured and document-derived knowledge; link accepted facts and attributes to evidence; expose a small evidence/conflict retrieval interface. | No exhaustive conversion of every source to a uniform event-sourced assertion model; no general authority engine. |
| **M4.3 — Basic Update & Verification** | Demonstrate one explicitly identified, authorized attribute update; preserve prior evidence; test conflicts, idempotency and existing business queries. | No event-resolution algorithm, general temporal reconciliation, or new large-scale benchmark. |

If implementation complexity grows, prioritize M4.1 and M4.2 and explicitly defer the update demonstration before expanding the architecture. The owner should approve such a scope change. The main deliverable is a graph whose accepted knowledge can be traced to evidence and used by GraphRAG.

Reuse Python, Pydantic, Neo4j, the M2 adapters/linkers, the M3 extraction and grounding artifacts, and the corrected item-linking contract. Avoid changing the LLM or prompts as part of this architectural change. Select the smallest persistence design that supports the retrieval and consistency requirements; exact schema, APIs and migration details belong to the relevant implementation stage.

## 5. Verification and definition of done

Use regression tests, archived extraction replays and a small number of controlled acceptance scenarios. No new paid LLM extraction or broad independent longitudinal benchmark is required for M4.

M4 is complete when the following are demonstrated:

1. A supported incident without status and a supported production relation without lead time can be represented canonically; unknown type/date are handled without fabricated values. Explicitly invalid values and unresolved identities remain subject to validation.
2. A canonical fact and a selected attribute can be traced to their source, evidence and acceptance decision. Structured-source lineage is recoverable through the supported paths. Unaccepted and conflicting document assertions are retrievable without becoming accepted positive edges.
3. A controlled update with an explicit, unambiguous identity and sufficient authority completes an incident attribute while preserving previous evidence, unless explicitly deferred by the owner.
4. Duplicate ingestion does not duplicate assertions, accepted facts, or incident identities on the supported paths. Existing queries preserve their answers for equivalent canonical knowledge. Partial knowledge does not silently become confirmed active risk or a known lead time.
5. Relevant unit and isolated Neo4j integration checks pass; historical experiment artifacts and the development graph are preserved.

Use the frozen M3 corpus for retrospective checks only. It informed these decisions and is no longer independent evidence of generalization for M4. Do not overwrite its annotations or expected graphs to fit the new model. Distinguish source semantics, accepted knowledge under a policy, and the hidden synthetic world state in any new acceptance fixtures. Where the contract differs, document it and use targeted expected outcomes rather than treating all differences from the original Reference A as semantic errors.

Preserve M3's committed code, locked dependencies, frozen configuration, and archived outputs as the historical reproducibility boundary. Do not require indefinite dual runtime implementations if that would force unnecessary complexity; document version and compatibility boundaries explicitly. Retain established isolated test database safeguards and leave Git mutations to the owner.

## 6. Explicitly deferred work

| Topic | Future direction |
|---|---|
| General cross-document event resolution | Candidate generation, multi-attribute matching, ambiguity handling, false merge/split evaluation. |
| Full knowledge reconstruction | Unified assertions for all sources, replayable canonical projection, migration and event sourcing. |
| General temporal maintenance | Late arrivals, validity intervals, historical queries, state reconciliation, cessation/restart, retractions and retroactive corrections. |
| Advanced authority/conflict handling | Contextual authority engine, source-dependency analysis, probabilistic confidence and truth discovery. |
| Extensive evaluation | Independent longitudinal corpus and broad maintenance ablations, if justified by a later project objective. |
| Semantic ontology expansion | Hierarchical/faceted event types, causal event graphs, formal semantics and inference. |
| M3 annotation cleanup and owner semantic review | Preserve frozen evidence and prepared review packs; revisit separately when useful. |

These are identified design opportunities, not backlog obligations or completion criteria for M4. Production readiness, distributed infrastructure and exhaustive domain coverage are outside the project's current scope.

## 7. Updated roadmap

| Milestone | Objective |
|---|---|
| M1–M3.5 | Completed foundation, integration, extraction, construction, evaluation, audit/remediation and architecture retrospective; human semantic review deferred. |
| M4 | Minimum partial-knowledge, provenance and controlled-update implementation. |
| M5 | GraphRAG over canonical knowledge and recoverable evidence, including unknowns and conflicts. |
| M6 | Comparative evaluation of GraphRAG versus appropriate simpler baselines. |
| M7 | Small practical exploration of RDF, RDFS/OWL, SPARQL, SHACL and provenance standards (e.g. PROV-O), potentially via export of a subset of the graph. No wholesale migration required. |

M7 is a meaningful learning objective, not a commitment to implement every semantic standard comprehensively. Its scheduling relative to M6 can be reconsidered. Prioritize completing the breadth of the original project over progressively hardening one subsystem.

## 8. References and limitations

Internal evidence and design records (paths as reported in the repository; availability may depend on local, gitignored artifacts):

- `docs/m3_end_to_end_evaluation.md`
- `configs/m3.4_evaluation_protocol.json` and `configs/m3.4_protocol_erratum_1.0.0.json`
- `m3_5a_audit/report/M3_5a_INDEPENDENT_AUDIT_REPORT.md` (audited commit `4d7d5a3054c534fbab687ff2b6c10883547d1441`)
- `m3_5a_remediation/M3_5a_REMEDIATION_CLOSURE_REPORT.md`
- `m3_5a_remediation/DOMAIN_CONSTRAINT_MATRIX.md`
- `m3_5a_remediation/f7_replay_construction_1.2.0/`
- `m3_5a_audit/review/heldout_semantic_review.md` and `m3_5a_remediation/semantic_review_supplemental/supplemental_semantic_review.md`

This retrospective is based on the owner's architectural discussions and the reported experimental and audit evidence. It does not establish the validity of untested M4 policies, independent human semantic precision, production generalization, or exact implementation effort. Specific engineering decisions remain to be made in the bounded M4 stages.
