# M3.4 — End-to-End Evaluation

**Status:** Phase B complete. Protocol frozen before held-out; no held-out tuning.

## Research questions

| ID | Question |
|---|---|
| RQ1 | How accurately does the frozen pipeline recover and integrate document knowledge? |
| RQ2 | How much does document-derived knowledge improve Q4–Q7 vs structured-only B0? |
| RQ3 | How do extraction/linking/attribute/semantic/promotion errors propagate downstream? |
| RQ4 | What is the contribution of individual promotion/identity controls? |
| RQ5 | How much useful knowledge is excluded by mandatory descriptive attributes? |

## Frozen protocol and authorization

Immutable experimental protocol:

- Path: `configs/m3.4_evaluation_protocol.json`
- SHA-256: `a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d`

Phase B authorization is stored separately (protocol flags remain `false`):

- Path: `configs/m3.4_phase_b_authorization.json`

Pinned inputs: corpus `m3.1-corpus-1.1.0` / `889e6832…`; extraction L2 / `gpt-5.4-mini-2026-03-17`; construction E3 1.1.0.

## Experimental matrix

| Method | Extraction | Linking | Role |
|---|---|---|---|
| B0 | None | None | Structured-only baseline |
| X0 | Oracle | Oracle | Eval-only / Reference B |
| X1 | Rules-v2 | E3 | Rule baseline |
| X2 | L2 cached/paid | E3 | Primary deployable |
| X3 | Oracle | E3 | Linking+promotion losses |
| X4 | L2 | Aligned-oracle partial + E3 | Identity intervention |

## Held-out extraction (L2)

Run: `extraction_output/runs/l2_heldout_m34` (72/72 success, 0 operational failures).

| Layer | Mention F1 (relaxed) | Event F1 | Relation F1 | Qualified F1 |
|---|---:|---:|---:|---:|
| Grounded | 0.942 | 0.868 | 0.892 | 0.527 |
| Raw | 0.942 | 0.868 | 0.856 | 0.505 |

API: +72 paid requests, +USD 0.566619 estimated; cumulative USD 1.046222 / 147 requests; remaining ≈ USD 3.954 under USD 5.00 ceiling. Per-document retries limited to 1 because unconstrained 2-per-doc worst-case exceeded the ceiling; SDK auto-retries disabled; 0 retries consumed.

## Novel canonical facts

### Reference A (primary)

| Method | TP | FP | FN | F1 |
|---|---:|---:|---:|---:|
| B0 | 0 | 0 | 37 | 0.000 (precision undefined) |
| X0 | 35 | 0 | 2 | 0.972 |
| X1 | 0 | 0 | 37 | undefined (zero promotions) |
| X2 | 16 | 0 | 21 | 0.604 |
| X3 | 32 | 0 | 5 | 0.928 |
| X4 | 19 | 0 | 18 | 0.679 |

X2 by predicate (Ref A): AFFECTS F1 0.444 (6/0/15); PRODUCES F1 0.769 (10/0/6).

### Reference B (policy-conditioned)

X2: TP=16, FP=0, FN=19, F1=0.627.

A\B only in A: `PRODUCES (M3TFAC-0011,M3TITM-021)`, `PRODUCES (M3TFAC-0031,M3TITM-001)` (reported-stance policy exclusions).

## Downstream Q4–Q7 (Reference A)

| Method | Q4 F1 | Q5 F1 | Q6 F1 | Q7 F1 | Incident availability |
|---|---:|---:|---:|---:|---:|
| B0 | 0.245 | 0.250 | 0.113 | 0.545 | 0.125 |
| X0 | 0.974 | 1.000 | 0.902 | 1.000 | 1.000 |
| X1 | 0.245 | 0.250 | 0.113 | 0.545 | 0.125 |
| X2 | 0.523 | 0.500 | 0.433 | 0.750 | 0.375 |
| X3 | 0.974 | 1.000 | 0.798 | 0.857 | 1.000 |
| X4 | 0.523 | 0.500 | 0.519 | 1.000 | 0.375 |

X2 availability detail: available 9 / missing 15 / empty_answer 2 / nonempty 7 (universe n=24).

### B0 → X2 incremental value (Ref A)

| Query | ΔF1 | Fraction F1 gap closed | TP change |
|---|---:|---:|---|
| Q4 | +0.278 | 0.368 | 41→104 TP; FN 253→190 |
| Q5 customers | +0.250 | 0.333 | 12→28 |
| Q5 evidence | +0.314 | 0.388 | 41→132 |
| Q6 | +0.320 | 0.361 | 8→37 |
| Q7 | +0.205 | 0.450 | FP 5→2 |
| Incident availability | 0.125→0.375 | | |

X1 closed no gap vs B0 on held-out.

## Validation ablations (X2 predictions)

V0 accepted 16 facts. Deltas vs V0: V1 0; **V2 +2** (stance); V3 0; V4 0; **V5 +2** (polarity). Zero-effect ablations do **not** prove controls unnecessary—concurrent blockers remain.

## Domain counterfactuals

Additional vs D0 (X2): D1 +4 AFFECTS (unknown status); D2 +2 PRODUCES (unknown lead time); D3 +6. Incomplete facts are not verified-correct; analytical only; never Neo4j-materialized. Variant oracles: B_D0=35, B_D2/B_D3=38.

## Error propagation (X2 vs Ref A)

- False promotions: 0 (no false-fact interventions).
- Missed facts: 21. Top single AFFECTS intervention recovers up to +23 Q4 TP.
- Grouped missed AFFECTS: Q4 F1 0.523→0.952 (Δ+0.429). Grouped missed PRODUCES: Δ+0.057. Effects are not additive.

First blockers (X2): constructed 16; reported_not_endorsed 6; missing_incident_status 4; missing_incident_type 3; unresolved_object 3; missing_extraction 3; other 2.

## Neo4j parity

Isolated test DB `bolt://127.0.0.1:7688`: B0, X0–X4, Reference A, and X2 idempotent re-ingest all Q4–Q7 parity **ok**. Development fingerprint unchanged:

`f78bd402eacc84c966bfcde0283c28eabf58bb6bab03dc619b1bf02d8a48386b`

## Artifacts and reproduction

```bash
uv run --locked supply-chain-kg-e2e verify-protocol
uv run --locked supply-chain-kg-extract run --partition heldout_test --extractor llm \
  --prompt L2-few-shot-v1 --mode paid --allow-paid-api --allow-heldout-eval \
  --max-retries 1 --run-name l2_heldout_m34
uv run --locked supply-chain-kg-e2e run-offline --partition heldout_test --allow-heldout-eval
uv run --locked pytest tests/unit -q
```

Bulk artifacts: `m3_benchmark_output/` (gitignored). Qualitative cases: `m3_benchmark_output/semantic_review/heldout_test/`. Owner review sample prepared; **human validation not completed**.

## Limitations

Synthetic corpus; small novel-fact counts; flat taxonomy abstentions (32 raw types abstained); status often missing from documents; reported stance vs endorsement; no independent human semantic validation; cross-document incident identity out of scope.

## Architecture Retrospective (M3.5b)

**Complete.** Owner conclusions and the reduced M4 roadmap are recorded in [`architecture_retrospective_m3.md`](architecture_retrospective_m3.md). Evidence inputs included mandatory descriptive attributes, flat incident taxonomy, stance vs authority, assertion vs materialization, dual-reference A/B design, and relational context in linking (X4 gains modest vs X2).

**M4.1 (Partial Knowledge) is implemented** — see [`m4_1_closure_report.md`](m4_1_closure_report.md). Frozen M3.4 artifacts and metrics are unchanged; M4.1 is not a re-run of this benchmark. Human semantic validation of the prepared review packs remains deferred.
