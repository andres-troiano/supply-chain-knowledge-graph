# M2 — Entity Resolution

## Linking vs clustering

M2 implements **entity linking** against the ERP master catalog for `Supplier` and `Facility` only. It does **not** cluster records into new canonical entities or auto-create master data.

Many-to-one linking is allowed (multiple external records → one canonical id). Records without a reliable counterpart remain `unresolved` or `ambiguous`.

## Matching methods

| ID | Method | Signals |
|---|---|---|
| E0 | Oracle | True mappings (evaluation infrastructure only) |
| E1 | Exact | Normalized name equality |
| E2 | Fuzzy | Name similarity only (RapidFuzz) |
| E3 | Multi-attribute | Name, city, country, address, postal code |
| E4 | Relationship-aware | E3 + soft supplier/operator context for facilities |

E4 resolves suppliers first, then facilities, using **predicted** supplier mappings. An optional diagnostic ablation may inject oracle supplier context; it is not a deployable method.

## Normalization

Conservative pipeline: Unicode NFKC, accent stripping, casefold, punctuation removal, whitespace collapse, optional abbreviation expansion, documented corporate suffix stripping. Aggressive collapse of distinct legal entities is avoided.

## Scoring and missing attributes

Attribute similarities are ranking/acceptance signals in `[0, 1]`, **not** calibrated probabilities. Missing attributes are skipped (not treated as contradictions). Present contradictory country/postal signals apply a soft penalty. Sparse evidence is down-weighted via an evidence factor.

Default weights (used when configuration weights are empty):

- Suppliers: name 0.70, country 0.30
- Facilities: name 0.45, city 0.25, country 0.15, address 0.10, postal 0.05

E4 blends facility score with supplier-context agreement (weight 0.25) without hard filtering.

## Acceptance policy

States: `accepted`, `ambiguous`, `unresolved`.

Approximate methods require minimum top-1 score, minimum margin vs second candidate, and minimum evidence features. Exact matching accepts only a unique exact hit. Equal top scores are never broken by row order.

Thresholds for E2–E4 are selected on the **development** partition only (maximize accepted-link F1 subject to precision ≥ 0.90 when feasible), then frozen before held-out evaluation. Feature **weights** used the documented defaults (not swept).

**Single-feature risk:** evidence adjustment with one feature yields score factor 0.70. With frozen `min_score=0.70` and `min_evidence_features=1`, a perfect name-only match can be accepted. This is an intentional preserved operating point (precision/coverage trade-off), not retuned after held-out inspection.

## Candidate generation

Exhaustive comparison against type-compatible master candidates. Complexity is O(|records| × |catalog_type|). Acceptable at current benchmark scale; blocking/ANN is out of scope until runtime requires it. Reported `candidate_recall_at_1` is top-rank correctness under that exhaustive comparison, not blocking recall.

## Oracle boundary

Oracle (E0) identity mappings are evaluation-only (`evaluate-oracle-fixture`, benchmark oracle path). Ordinary `integrate-fixture` defaults to E1 and rejects `--method E0`.

## Why relationship context cuts both ways

Correct supplier context can disambiguate same-name facilities. Incorrect upstream supplier matches can soft-penalize the correct facility. Separately, **independently tuned acceptance margins** can change accepts without any score change (e.g. stricter E4 margin). Always attribute policy vs context before concluding that relational features helped or hurt. Entity-match F1 and downstream query F1 are not equivalent.
