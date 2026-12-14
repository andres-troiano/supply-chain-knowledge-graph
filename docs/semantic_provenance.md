# Semantic Provenance and Assertions

This document describes the complementary RDF representation of documentary assertions, construction decisions, structured source records, and provenance already stored beside the accepted supply-chain graph. Neo4j remains the operational knowledge graph. The RDF overlay is offline and read-only. It does not promote claims, resolve entities, revise beliefs, or write inferred triples.

The domain ontology version remains `1.1.0`. The assertion and provenance ontology is versioned separately as `1.0.0`. Accepted RDF export mapping remains `1.0.0`. The provenance mapping is `1.0.0`. Canonical and semantic SHACL profiles retain version `1.0.0`. The provenance SHACL profile is versioned separately as `1.0.1` after restoring typed qualifier vocabulary checks.

## Motivation

The operational system already distinguishes accepted relationships from documentary claims. A facility may be accepted as producing an item while another document reports a different lead time, denies current production, or leaves an endpoint unresolved. The semantic question is whether that epistemic history can be represented and queried without changing the accepted domain graph or its intended logical consequences.

The representation task is not to construct new knowledge. It is to preserve propositions, claims, decisions, evidence, and acceptance distinctions that the existing system already records.

## Existing assertion and provenance model

The operational overlay stores:

- `ProvDocument` records with stable document identifiers, optional text, and content hashes.
- `ProvAssertion` records with independent polarity, modality, temporal scope, and source stance.
- `ProvDecision` records with promotion disposition, reason codes, policy version, support role, and materialization status.
- `CanonicalFact` resources that reify `(subject, predicate, object)` propositions.
- `AttributeFact` resources that reify one typed value on an entity or proposition.
- `ProvSourceRecord` resources for structured natural-key contributions.
- Role-specific provenance relationships for document membership, decisions, support, non-support, negative claims, and attribute evidence.

A `CanonicalFact` may exist without a corresponding accepted domain edge. An `AttributeFact` is an evidence target. It does not by itself mark a value as accepted. Negative claims are retained. They are not accepted negative domain facts.

Authorized incident-status updates persist a decision with disposition `authorized_attribute_update`, previous and requested values, authorization metadata, and supporting evidence. Prior attribute claims remain evidence. They are not reconstructed as a full acceptance timeline.

## Semantic representation architecture

The semantic dataset is partitioned into named graphs:

1. Domain ontology
2. Assertion and provenance ontology
3. Accepted knowledge
4. Assertions
5. Provenance
6. Inferred domain knowledge, when a later consumer materializes it

Named graphs organize RDF content. Their names do not establish truth, belief, endorsement, or time. The RDFLib default graph is left empty. Queries select graphs explicitly. Reasoning input remains the domain ontology plus accepted knowledge only.

The assertion and provenance ontology may refer to domain terms such as `sc:produces` as the predicate of a proposition. The domain ontology does not depend on documentary claims.

## Proposition, assertion, and accepted fact

A canonical proposition is an information resource. Representing

```text
Facility A / produces / Item X
```

does not assert `Facility A sc:produces Item X`.

A documentary assertion refers to a document and may refer to a proposition. Multiple assertions may concern the same proposition while remaining distinct resources. Unresolved assertions keep their recorded resolution status. Canonical endpoint IRIs are not invented for unresolved references.

Acceptance is snapshot-scoped. If the accepted snapshot contains the corresponding domain relationship, the proposition is linked with `ap:acceptedInSnapshot`. A favorable historical decision is not treated as current acceptance.

## PROV-O alignment

PROV-O IRIs are used only where the persisted semantics support them. Documents, assertions, decisions, propositions, source records, and evidence spans are `prov:Entity` resources. An assertion is derived from its document. An evidence span is derived from document text. A decision record is derived from the evaluated assertion record.

The overlay does not persist extraction activities, generation timestamps, or resolved agents. Policy identifiers, extraction-configuration strings, `attributed_to`, and `authorized_by` are therefore not represented as `prov:Agent` or `prov:Activity`. Publication date is not generation time. Support roles remain project-specific properties. Generic derivation is not used as a substitute for `ap:supportsFact`, `ap:relatesToFact`, or `ap:negatesFact`.

The representation aligns selected terms. It does not claim PROV constraint compliance or PROV-O reasoning.

## Documentary qualifiers

Polarity, modality, temporal scope, and source stance remain independent. A positive claim may be possible. A negative claim may be endorsed. A historical claim may be withheld from current materialization. These dimensions are not collapsed into a confidence value.

Negative documentary claims are not encoded as OWL negative property assertions.

## Construction decisions

A `ProvDecision` is an information artifact. It is not classified as the promotion activity merely because it records an outcome. Recorded dispositions, reason codes, policy versions, support roles, and materialization statuses are preserved. The RDF representation does not execute promotion policy and does not infer accepted domain facts from disposition.

## Structured and documentary sources

Documents retain identifier, title, publication date, source type, content hash, and text when those fields are persisted. Evidence spans retain quote, start, end, document reference, and the Python Unicode offset convention used by the grounding contract. Quote alignment proves that the recorded text occurs. It does not prove semantic entailment.

Structured source records retain external record identity separately from canonical entity identity. Mapping metadata is preserved when present. No `owl:sameAs` links are generated.

## Fact-level and attribute-level provenance

Support for a production relationship is distinct from support for its current lead time. Queries return those evidence sets separately. Alternate claimed values remain attached to their own attribute propositions and evidence. They do not replace the accepted canonical value. An accepted relationship may have unknown lead time while a source claim remains retained.

## Authorized updates

An authorized incident-status revision is represented as an authorized update record. The representation preserves target incident, previous value, requested value, authorization metadata, decision outcome, policy version, and evidence. The current accepted status is read from the accepted graph. The overlay does not invent a complete revision history or imply that every previous claim was once accepted.

## Identity and graph partitioning

Provenance IRIs are world-scoped and use existing persistent identifiers. They do not use Neo4j internal IDs. Snapshot identity is used for snapshot resources and acceptance scope. It is not inserted into stable proposition identity.

Evidence spans have no native persisted identity. Their RDF identity is derived from the owning assertion or decision, the evidence role, and the recorded list index.

## Provenance competency queries

The query module selects assertion and provenance graphs explicitly.

| ID | Question |
|---|---|
| P1 | Which documentary and structured sources support an accepted relationship? |
| P2 | Which evidence supports the currently accepted attribute value? |
| P3 | Which assertions were withheld, negative, or otherwise non-supporting, and for what recorded reasons? |
| P4 | Which negative claims refer to a currently accepted proposition? P4 returns negative claims only when the proposition is accepted in the evaluated snapshot. |
| P5 | Which alternate attribute values were claimed, and what evidence accompanies them? |
| P6 | Which propositions have provenance but no accepted domain relationship? |
| P7 | Which policy, disposition, and reason codes are recorded for a decision? |
| P8 | What recorded evidence and decision accompany an authorized attribute revision? |

P1 returns supporting sources. Related non-supporting claims and negative claims are returned separately. Missing provenance yields an empty or unavailable result. No source is invented.

## Fidelity evaluation

The primary comparison reference is the extracted provenance overlay. The captured M5 provenance bundle is an independent identity and relationship check.

On the M5 development overlay, resource identity sets, supported attributes, and provenance relationships matched the extracted snapshot exactly. The captured bundle matched the extracted overlay on all supported node and relationship identity sets. Precision and recall use the denominators `true_positives + false_positives` and `true_positives + false_negatives`.

The M1 graph remains a negative control: accepted RDF is unchanged, provenance resources are absent, and provenance queries return empty results.

Query evaluation on M5 development was exact for the attempted instances: P1 135/135, P2/P5 253/253, P3 29/29, P4 9/9, P6 22/22, and P7 139/139.

The P4 figure requires a precise denominator. The nine evaluated P4 instances are the nine negative provenance links in the M5 development overlay. For every one of those instances, the corresponding proposition was not accepted in the snapshot, and P4 returned an empty negative-claim list. Those nine links are therefore correctly handled empty results. They are not nine contradicted accepted relationships. The preserved query rows record `accepted_in_snapshot: false` and `negative_count: 0` for each instance.

A positive coexistence case, in which an accepted proposition also has a negative claim and P4 returns that claim, is demonstrated on the adversarial fixture. That fixture is independent of the nine M5 negative links.

## Epistemic isolation

Adding assertion and provenance graphs did not change accepted RDF content, accepted-content digests, or projected domain inference sets on M1 or M5 development. Documentary claims were not exported as accepted domain triples. Negative claims did not retract accepted relationships. Alternate attribute values did not overwrite current accepted values.

Operational domain queries continue to use the accepted graph scope. Provenance queries do not rely on an implicit union of named graphs.

## Integrity diagnostics

Canonical SHACL validation continues to run on G-explicit only. A complementary provenance profile checks identity, document reference, decision-to-assertion reference, evidence-span structure, and qualifier vocabularies. The earlier `sh:in` mismatch occurred because the provenance export stores qualifier values as `xsd:string` literals. Untyped Turtle strings in an `sh:in` list do not match those typed literals. The restored constraints use the same typed-literal convention as the canonical shapes, for example `"positive"^^xsd:string`. Procedural diagnostics remain complementary safeguards for qualifier values, content hashes, and quote slicing. Validation conformance does not establish truth or support. Unresolved assertions are not required to have canonical endpoints. Not every proposition must be accepted. Not every accepted fact must have provenance.

## Computational characterization

On the isolated evaluation run, M5 provenance extraction took 0.295 s, mapping and dataset assembly took 19.614 s, TriG serialization took 1.175 s, one representative P1 query took 0.022 s, and provenance SHACL validation took 2.068 s. These are measurements of the current implementation, not a scalability claim. The success criterion is fidelity and isolation, not lower latency than the Neo4j provenance API.

## Limitations

- Mentions, events, and extraction activities are not persisted as overlay nodes and are not reconstructed.
- Evidence identity is derived because the source model does not store span identifiers.
- `mapping_method` is absent on the captured M5 source records.
- Authorized updates are evaluated on a dedicated fixture because the M5 development overlay contains none.
- Initial semantic-profile observations from the first validation evaluation were not preserved and were not reconstructed. The corrected evaluation artifacts are the preserved scientific record.
- The first provenance SPARQL implementation used a UNION that could misclassify source records as decisions. The preserved evaluation artifacts are from the corrected query implementation. Debugging observations from the uncorrected queries are not treated as scientific results.
- Historical immutability verification during the reasoning evaluation compared canonical node and relationship counts. Later digest checks establish unchanged accepted content during those later runs. They do not retrospectively change the earlier method.
- Inferred structural exposure may depend on accepted facts without independent documentary evidence. Axiom-level proof provenance is out of scope.
- Extraction isolation is read-committed and assumes a quiescent source graph.

## Architectural implications

The accepted graph remains the authority for current domain relationships. The semantic overlay makes documentary history inspectable without promoting claims. Future construction or validation work can consume this representation only after a separate decision about whether ontology-guided extraction or pre-promotion checks should be introduced.
