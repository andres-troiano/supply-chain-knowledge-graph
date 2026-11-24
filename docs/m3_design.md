# M3 Design — Knowledge Extraction from Documents

**Status:** M3.1 v1.1 frozen. **M3.2 implemented** (offline contracts + rules/oracle evaluation; live LLM experiments pending owner authorization). M3.3–M3.5 remain planned.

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
Isolated Neo4j graph construction             ← not in M3.2
       |
       v
Downstream competency questions               ← M3.4 evaluation (planned)
```

## Stage scope

| Stage | Objective | Status |
|---|---|---|
| **M3.1** | Document corpus, assertion model, evaluation ground truth | **Frozen** |
| **M3.2** | Rule-based and LLM-based extraction + extraction metrics | **Implemented (live LLM pending)** |
| M3.3 | Entity linking, validation, staging, knowledge construction | Planned |
| M3.4 | End-to-end experimental evaluation (incl. held-out) | Planned |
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

Canonical linking of mentions; promotion; Neo4j document ingestion; Q4–Q7 document-derived eval; entailment judges; credibility scoring; RDF/OWL/SHACL; GraphRAG; OCR/PDF; multi-provider comparisons.
