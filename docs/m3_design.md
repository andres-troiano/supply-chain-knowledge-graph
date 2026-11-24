# M3 Design — Knowledge Extraction from Documents

**Status:** M3.1 v1.1 frozen (document corpus & assertion model with stance, typed attributes, freeze protection). M3.2–M3.5 are planned and **not** implemented.

## Pipeline (intended)

```text
Source documents
       |
       v
Rule-based / LLM / Oracle extraction          ← M3.2 (planned)
       |
       v
Structured events and typed assertions
       |
       v
Schema and evidence validation                ← partial utilities in M3.1
       |
       v
Entity resolution and event identity          ← M3.3 (planned)
       |
       v
Semantic validation and integration policy    ← M3.3 (planned)
       |
       +------> Candidate / rejected / conflicting assertions
       |
       v
Eligible canonical facts
       |
       v
M1 dataset validation
       |
       v
Isolated Neo4j graph construction             ← not in M3.1
       |
       v
Downstream competency questions               ← M3.4 evaluation (planned)
```

## Stage scope

| Stage | Objective | Status |
|---|---|---|
| **M3.1** | Document corpus, assertion model, evaluation ground truth | **Implemented** |
| M3.2 | Rule-based and LLM-based extraction | Planned |
| M3.3 | Entity linking, validation, staging, knowledge construction | Planned |
| M3.4 | End-to-end experimental evaluation | Planned |
| M3.5 | Independent audit, corrections, closure | Planned |

## Central semantic principle

An extracted assertion represents **what a source document states**. It does not automatically represent a fact accepted as true by the knowledge graph.

Do not collapse:

1. Textual mention
2. Extracted assertion
3. Grounded assertion (evidence-validated)
4. Canonically resolved assertion
5. Integration-eligible fact
6. Materialized graph relationship

## Contracts between stages

| From → To | Contract |
|---|---|
| Corpus → Extractor | `Document` only (no gold labels, no eligibility, no canonical ids) |
| Extractor → Validation | Typed `Assertion`, `EntityMention`, `ExtractedIncident`, evidence spans |
| Validation → Linking | Structurally valid assertions + mentions; failed evidence quarantined |
| Linking → Promotion | Mentions with match / ambiguous / unresolved decisions |
| Promotion → Graph build | Eligible novel/corroborating facts only; M1 `Dataset` validation |
| Evaluation | Separate gold artifacts under `annotations/` |

## Supported document families

1. **Incident reports / risk bulletins** — primarily `AFFECTS` (+ optional ownership context).
2. **Supplier announcements** — primarily `PRODUCES` and `OPERATES`.

Input: English plain text / Markdown. Full document text is the extraction unit (no chunking/OCR/PDF).

## Assertion semantics (summary)

Predicates in scope: `AFFECTS` (Incident→Facility), `PRODUCES` (Facility→Item), `OPERATES` (Supplier→Facility).

Separate dimensions: **polarity**, **modality**, **temporal scope**. See [`assertion_model.md`](assertion_model.md).

## Evidence

Zero-based, end-exclusive Unicode offsets against `Document.text` only. Exact quote validation ≠ entailment.

## Entity identity policy (planned for M3.3)

- Reuse M2 resolvers for Supplier/Facility where applicable.
- Item linking uses a visible alias catalog (codes preferred; unique exact alias; else ambiguous/unknown).
- Mentions without catalog counterparts remain unresolved; no invented canonical nodes.
- Cross-document incident coreference is **out of mandatory M3 scope**. Planned incident ids: `DOCINC-{document_id}-{local_event_id}`.

## Future promotion policy (documented only; not implemented)

Generally require: valid assertion + evidence, resolved identities, supported predicate, positive polarity, asserted modality, **`source_stance=endorsed`**, predicate-appropriate temporal applicability, required attributes, no ERP ownership overwrite, M1 validation compatibility.

ERP remains authoritative for `OPERATES`. Negative / planned / possible / rejected / historical-production claims are retained as source assertions but are not silently materialized as current graph edges.

## Experimental design (M3.2–M3.4)

### Extractors (planned)

- Rule-based baseline
- LLM single-pass structured extraction (provider selected in M3.2)
- Oracle extraction from gold document annotations

### End-to-end configurations

| Config | Extraction | Entity linking |
|---|---|---|
| X0 | Oracle | Oracle |
| X1 | Rules | M2 resolver |
| X2 | LLM | M2 resolver |
| X3 | Oracle | M2 resolver |
| X4 (diagnostic) | LLM | Oracle for identifiable extracted mentions only |

### Evaluation levels (planned metrics)

Mention/event extraction; typed relations; polarity/modality/temporal; evidence grounding; entity resolution; promotion; graph reconstruction; downstream Q4–Q7.

Downstream expected outcomes will use the existing Python reference traversal (`evaluation/reference_graph.py`), keeping Python metrics separate from live Neo4j parity checks (M2 discipline).

## Boundaries with M4

M3 focuses on extraction → conservative promotion into M1-shaped graphs. M4 adds explicit provenance graphs, multi-source assertion management, temporal maintenance, conflict/retraction policies.

## Explicitly deferred

LLM providers; rule extractors; runtime ER on mentions; graph writes from documents; entailment detectors; credibility scoring; RDF/OWL/SHACL; GraphRAG; OCR/PDF; annotation UIs.

## Implemented vs planned

**Implemented in M3.1:** models, evidence utilities, corpus partitions, gold annotations, manifests/hashes, validation/statistics CLI, unit tests, design docs.

**Not implemented:** extractors, LLM calls, promotion, Neo4j document ingestion, X0–X4 runs, M3 metric tables.
