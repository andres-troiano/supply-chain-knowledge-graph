# M3.2 — Knowledge Extraction

**Status:** Implemented offline (contracts, rules, oracle, evaluator, LLM integration). Live L1/L2 development runs require explicit owner authorization.

## Research question

How much does LLM-based structured extraction improve recovery of semantically qualified supply chain assertions compared with a deterministic rule-based baseline?

## Architecture

```text
Document
    → KnowledgeExtractor (rules | LLM)
    → RawExtraction (quotes, no required offsets)
    → Deterministic grounding / validation
    → Grounded mentions / events / assertions (+ rejected components)
    → Extraction evaluation (vs gold annotations)
```

An extracted assertion is a **document proposition**, not a graph fact. Extractors do not decide canonical IDs, promotion, or authority.

| Component | Role |
|---|---|
| `raw_models.py` | Quote-based raw extraction contract |
| `provider_schema.py` | OpenAI structured-output DTOs → raw |
| `grounding.py` | Evidence alignment, reference checks, partial failure |
| `extractors/rules.py` | X1 deterministic baseline (`m3.2-rules-1.0.0`) |
| `extractors/llm.py` | X2 OpenAI Responses API + cache/budget |
| `evaluation/extraction/oracle.py` | X0 evaluation-only gold replay |
| `evaluation/extraction/alignment.py` | Mention/event/assertion bipartite alignment |
| `evaluation/extraction/metrics.py` | Raw vs grounded metrics |
| `evaluation/extraction/benchmark.py` | CLI `supply-chain-kg-extract` |

## Raw vs grounded

- **Raw:** local IDs, mentions/events/assertions, exact evidence quotations (optional context for disambiguation). Offsets not required.
- **Grounded:** quotations aligned to `Document.text` via exact Unicode match. Ambiguous repeats are **not** silently resolved. Invalid components are rejected but preserved for inspection; valid siblings are kept.

## Prompt configurations

| ID | Kind | Hypothesis |
|---|---|---|
| `L1-zero-shot-v1` | Zero-shot | Guidelines + schema suffice |
| `L2-few-shot-v1` | Few-shot | Fixture demos improve qualified assertion F1 |

L2 demonstrations (fixture only): `FXDOC01`, `FXDOC04`, `FXDOC09`, `FXDOC11`, `FXDOC12`, `FXDOC18`.

## LLM provider

- SDK: official `openai` Python package
- API: Responses `responses.parse` with Pydantic `ProviderExtraction`
- Snapshot: `gpt-5.4-mini-2026-03-17`
- Inference: `reasoning.effort = none`, configurable `max_output_tokens`
- Paid execution requires `--allow-paid-api`
- Cumulative estimated spend ledger: `extraction_output/usage_ledger.json` (default cap USD 5.00)
- Local estimates ≠ provider billing guarantee

## Evaluation methodology (summary)

- **Mentions:** strict = type + exact primary span; relaxed = type + IoU≥0.5 + surface compatibility; one-to-one max-cardinality then max-weight matching
- **Local entities:** same-type contextual references as coreference; cross-type refs are not coreference
- **Events:** textual evidence/description anchors (not attribute equality)
- **Relations:** aligned `(subject, predicate, object)` under local identities
- **Qualified assertions:** relation + polarity/modality/temporal/stance + typed attributes
- **Evidence:** quote validity ≠ semantic support; semantic support remains unverified unless human-reviewed
- **Raw vs grounded:** rejected assertions remain in raw FP accounting
- **Failures:** operational failures keep gold in the recall denominator
- **Empty sets:** tp=fp=fn=0 → precision=recall=F1=1.0

Held-out partition is refused unless `--allow-heldout-eval` (reserved for M3.4).

## Development results (executed offline)

| Method | Partition | Mention F1 strict | Mention F1 relaxed | Event F1 | Relation F1 | Qualified F1 | Quote validity | Doc availability |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Oracle | Fixture | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| Oracle | Development | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| Rules | Fixture | 0.56 | 0.64 | 0.52 | 0.50 | 0.19 | 1.00 | 1.00 |
| Rules | Development | 0.12 | 0.24 | 0.00 | 0.04 | 0.04 | 1.00 | 1.00 |
| LLM L1 | Development | — | — | — | — | — | — | — |
| LLM L2 | Development | — | — | — | — | — | — | — |

LLM rows are **unexecuted** pending owner authorization. Mocked provider unit tests are not live performance.

Artifacts: `extraction_output/runs/{oracle_fixture,oracle_development,rules_fixture,rules_development}/`.

## Commands

```bash
# Setup
cp .env.example .env   # set OPENAI_API_KEY only for authorized paid runs
uv sync --locked

# Unit tests (no API calls)
uv run --locked pytest tests/unit -q

# Corpus integrity
uv run --locked supply-chain-kg-extract verify-integrity

# Oracle / rules offline benchmarks
uv run --locked supply-chain-kg-extract run --extractor oracle --partition fixture --run-name oracle_fixture
uv run --locked supply-chain-kg-extract run --extractor rules --partition development --run-name rules_development

# Single-document inspection
uv run --locked supply-chain-kg-extract inspect --extractor rules --partition fixture --document-id FXDOC09 --with-gold

# Paid-run estimate (no API calls)
uv run --locked supply-chain-kg-extract estimate --extractor llm --prompt L1-zero-shot-v1 --partition development

# Authorized paid execution (owner approval required)
uv run --locked supply-chain-kg-extract run --extractor llm --prompt L1-zero-shot-v1 --partition development --allow-paid-api --mode paid
uv run --locked supply-chain-kg-extract run --extractor llm --prompt L2-few-shot-v1 --partition development --allow-paid-api --mode paid

# Cache replay afterward
uv run --locked supply-chain-kg-extract run --extractor llm --prompt L1-zero-shot-v1 --partition development --mode cached_only

# Provisional / frozen config
uv run --locked supply-chain-kg-extract freeze-config --provisional
```

## Out of scope (M3.3+)

Canonical entity linking, promotion, Neo4j document ingestion, Q4–Q7 downstream eval, held-out extraction, GraphRAG.

## Known baseline limitations

Rule extractor uses general regex/lexical patterns. Weaknesses include coreference, multi-incident disambiguation, nuanced stance/modality, entity boundary detection on generated prose, and lead-time binding across sentences. It is a meaningful baseline, not an optimized corpus reverse-engineer.
