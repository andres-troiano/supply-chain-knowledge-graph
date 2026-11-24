# M3.4 — End-to-End Evaluation

**Status:** Phase A complete (protocol frozen). **Held-out results: pending owner authorization.**

## Research questions

| ID | Question |
|---|---|
| RQ1 | How accurately does the frozen pipeline recover and integrate document knowledge? |
| RQ2 | How much does document-derived knowledge improve Q4–Q7 vs structured-only B0? |
| RQ3 | How do extraction/linking/attribute/semantic/promotion errors propagate downstream? |
| RQ4 | What is the contribution of individual promotion/identity controls? |
| RQ5 | How much useful knowledge is excluded by mandatory descriptive attributes? |

## Frozen protocol

Manifest: `configs/m3.4_evaluation_protocol.json`

Verify:

```bash
uv run supply-chain-kg-e2e verify-protocol
```

Pinned inputs:

- Corpus `m3.1-corpus-1.1.0` / integrity `889e6832eca01516058bc3c916f757e7516f211f7068c9de361cd5e4bff407e0`
- Extraction `configs/m3.2_frozen_extraction_config.json` (L2 / `gpt-5.4-mini-2026-03-17`)
- Construction `configs/m3.3_frozen_construction_config_1.1.0.json` (E3)

## Experimental matrix

| Method | Extraction | Linking | Role |
|---|---|---|---|
| B0 | None | None | Structured-only business baseline |
| X0 | Oracle | Oracle | Evaluation-only upper bound / Reference B |
| X1 | Rules-v2 | E3 | Rule baseline |
| X2 | L2 (frozen) | E3 | Primary deployable system |
| X3 | Oracle | E3 | Linking+promotion losses under oracle extract |
| X4 | L2 | Aligned-oracle partial + E3 fallback | Identity intervention on predicted extract |

**X4 included:** predicted mentions aligned to gold under frozen mention alignment receive oracle identity decisions (including abstention). Unmatched predictions retain runtime E3. No restored mentions/relations, no gold incident ID rewrite.

## Dual references

- **Reference A (primary):** `expected_final − base` novel edges.
- **Reference B (diagnostic):** X0 accepted facts under the frozen construction policy.

## Metrics and cohorts

Headline downstream metrics use the Python `reference_graph` traversals (depth 10, pending orders). Neo4j is parity verification only.

Incident states: `incident_not_found` | `incident_found_empty_answer` | `incident_found_nonempty_answer`.

Cohorts: all reference / base incidents / novel incidents / knowledge-sensitive (B0≠reference) / unchanged.

B0 novel precision and false-promotion fraction are **undefined** when nothing is promoted.

## Diagnostics

- **Ablations V0–V5:** one-factor permissive promotion controls; analytical graphs never materialize.
- **Domain D0–D3:** optional incident status and/or PRODUCES lead time; analytical only; variant oracles `B_D*`.
- **Error propagation:** individual/grouped in-memory fact interventions.
- **Taxonomy diagnostic:** normalization distributions without extending types.
- **Semantic review export:** stratified sample for owner review (not claimed as human-validated).

## Commands

```bash
# Phase A
uv run supply-chain-kg-e2e verify-protocol
uv run supply-chain-kg-e2e refuse-paid-check
uv run supply-chain-kg-e2e estimate-heldout
uv run supply-chain-kg-e2e reproduce-development
uv run supply-chain-kg-e2e run-offline --partition fixture
uv run supply-chain-kg-e2e run-offline --partition development
uv run supply-chain-kg-e2e heldout-preflight

# Phase B (only after explicit owner authorization flips protocol flags)
uv run supply-chain-kg-extract run --partition heldout_test --method L2 \
  --mode paid --allow-paid-api --allow-heldout-eval --run-name l2_heldout_m34
uv run supply-chain-kg-e2e run-offline --partition heldout_test --allow-heldout-eval
```

Artifacts: `m3_benchmark_output/` (gitignored bulk).

## Phase A development results (Reference A novel edges)

| Method | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| B0 | 0 | 0 | 18 | 0.000 (precision undefined) |
| X0 | 17 | 0 | 1 | 0.971 |
| X1 | 0 | 2 | 18 | 0.000 |
| X2 | 8 | 0 | 10 | 0.615 |
| X3 | 15 | 0 | 3 | 0.909 |
| X4 | 10 | 0 | 8 | 0.714 |

X2 vs Reference B: TP=7, FP=1, FN=10, F1=0.560 (matches M3.3 closure).

A\B discrepancy: `PRODUCES (M3DFAC-0051, M3DITM-008)` only in Reference A.

### Downstream (development, Reference A, X2)

| Query | F1 | Availability |
|---|---:|---:|
| Q4 | 0.556 | 0.385 |
| Q5 customers | 0.556 | |
| Q6 | 0.448 | |
| Q7 | 0.889 | |

B0→X2 ΔF1 (Ref A): Q4 +0.181, Q5 +0.181, Q6 +0.181, Q7 +0.274.

### Ablations / domain (development X2)

- V1–V5: **no additional accepted facts** vs V0 on development (concurrent blockers remain).
- D1 +4 AFFECTS (missing status), D2 +2 PRODUCES (missing lead time), D3 +6.

## Neo4j parity (Phase A, development)

Isolated test DB `bolt://127.0.0.1:7688` verified for B0, X0, X1, X2, X3, X4, and Reference A (Q4–Q7). Development graph fingerprint unchanged:

`f78bd402eacc84c966bfcde0283c28eabf58bb6bab03dc619b1bf02d8a48386b`

## Held-out

**Pending.** No held-out document/annotation inspection, extraction, graph construction, or paid API calls were performed in Phase A.

## Limitations

Synthetic corpus; small novel-fact counts; known annotation issues (M3DDOC019, fixture FXDOC03/14); status gold may lack explicit evidence; no independent human semantic validation yet; cross-document incident identity out of scope.

## Architecture Retrospective evidence (inventory only)

See protocol + development diagnostics for mandatory status/lead-time, taxonomy, stance vs authority, and dual-reference design. No architecture changes in M3.4.
