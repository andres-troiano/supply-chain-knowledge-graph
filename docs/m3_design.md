# M3 Design — Knowledge Extraction from Documents

**Status:** M3.1 v1.1 frozen. **M3.2 frozen** (L2 few-shot; held-out paid extraction archived). **M3.3 frozen** (E3 construction 1.1.0; post-hoc item-link 1.2.0 is remediation-only). **M3.4 complete** (protocol SHA unchanged). **M3.5a complete** (PASS WITH DOCUMENTED LIMITATIONS; human semantic review deferred). **M3.5b complete** (architecture retrospective). **M4.1 complete** (partial knowledge; see [`m4_1_closure_report.md`](m4_1_closure_report.md)). **M4.2 complete** (provenance; see [`provenance.md`](provenance.md), [`m4_2_closure_report.md`](m4_2_closure_report.md)). **M4.3 complete** (authorized incident-status update; see [`m4_3_closure_report.md`](m4_3_closure_report.md)).

## Pipeline

```text
Source documents
       |
       v
Rule-based / LLM / Oracle extraction          ← M3.2
       |
       v
Structured events and typed assertions
       |
       v
Schema and evidence validation / grounding    ← M3.2
       |
       v
Entity resolution and event identity          ← M3.3
       |
       v
Semantic validation and integration policy    ← M3.3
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
Isolated Neo4j graph construction             ← M3.3 (test DB opt-in)
       |
       v
Downstream competency questions               ← M3.4 evaluation (Phase A ready)
```

## Stage scope

| Stage | Objective | Status |
|---|---|---|
| **M3.1** | Document corpus, assertion model, evaluation ground truth | **Frozen** |
| **M3.2** | Rule-based and LLM-based extraction + extraction metrics | **Frozen** (held-out L2 archived) |
| **M3.3** | Entity linking, validation, staging, knowledge construction | **Frozen** (1.1.0 primary; 1.2.0 post-hoc F7) |
| **M3.4** | End-to-end experimental evaluation (incl. held-out) | **Complete** |
| **M3.5a** | Independent audit + bounded remediation | **Complete** (documented limitations; human review deferred) |
| **M3.5b** | Architecture retrospective; reduced M4 scope | **Complete** ([`architecture_retrospective_m3.md`](architecture_retrospective_m3.md)) |
| **M4.1** | Partial knowledge | **Complete** ([`m4_1_closure_report.md`](m4_1_closure_report.md); pending owner review) |
| **M4.2** | Persistent assertions & provenance | **Complete** ([`provenance.md`](provenance.md), [`m4_2_closure_report.md`](m4_2_closure_report.md); pending owner review) |
| **M4.3** | Basic update & verification | **Complete** ([`m4_3_closure_report.md`](m4_3_closure_report.md); pending owner review) |
| **M5–M7** | GraphRAG; comparative eval; bounded semantic ontologies | Later |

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
| Extractor → Grounding | Raw quotes + local references (`RawExtraction`) |
| Grounding → Evaluation / M3.3 | Grounded mentions/events/assertions + rejected components |
| Linking → Promotion | Mentions with match / ambiguous / unresolved decisions (M3.3) |
| Promotion → Graph build | Eligible novel/corroborating facts only; M1 `Dataset` validation |
| Evaluation | Separate gold artifacts under `annotations/` |

## M3.2 extractors

| ID | Implementation | Notes |
|---|---|---|
| X0 | Oracle from gold extraction annotations | Evaluation-only |
| X1 | Deterministic regex/lexical rules | Offline baseline |
| X2 | OpenAI `gpt-5.4-mini-2026-03-17` structured output | Requires `--allow-paid-api` |

Prompt configs: `L1-zero-shot-v1`, `L2-few-shot-v1` (fixture demos).

Details: [`knowledge_extraction.md`](knowledge_extraction.md), [`assertion_model.md`](assertion_model.md), [`document_corpus.md`](document_corpus.md).

## Experimental isolation

- Develop/evaluate on **fixture + development** only.
- Ordinary CLI refuses **held-out** unless `--allow-heldout-eval` (M3.4).
- Do not modify the frozen corpus to accommodate extractor errors.
- Suspected annotation issues → `extraction_output/annotation_issues.json`.

## Explicitly deferred (still)

Owner human semantic review of frozen M3 packs; entailment judges; general credibility/authority engines; OCR/PDF; multi-provider comparisons; cross-document incident identity; full event-sourced reconstruction. GraphRAG → **M5**. Comparative baselines → **M6**. Bounded RDF/OWL/SHACL/SPARQL/PROV-O exploration → **M7** (not wholesale migration). See [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md) §6.

**Current-status note.** The deferred list above is the M3 design record. GraphRAG, comparative evaluation, and a complementary offline RDF/OWL/SPARQL/SHACL/PROV-O layer were implemented later. Ontology-guided construction remains unimplemented. The extraction and construction findings in this document are unchanged.
