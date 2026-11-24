# Corrected empty-prediction F1 convention (F1)

**Status:** documentation of corrected reporting convention  
**Does not overwrite:** `m3_benchmark_output/metrics/**` historical artifacts

## Rule

Count-based F1:

\[
F1 = \frac{2\,\mathrm{TP}}{2\,\mathrm{TP} + \mathrm{FP} + \mathrm{FN}}
\]

- When the denominator is positive, compute F1 directly.
- When the denominator is zero (`TP=FP=FN=0`), report F1 as **undefined** (`null`).
- Precision is undefined when `TP+FP=0`.
- Recall is undefined when `TP+FN=0`.
- False-promotion fraction is undefined when `TP+FP=0`.

## Consequence for B0 / X1

With `TP=0`, `FP=0`, `FN=37`:

| Method | Precision | Recall | F1 |
|--------|-----------|--------|----|
| B0 | undefined | 0 | **0** |
| X1 (empty promotions) | undefined | 0 | **0** |

Both methods share the same `_prf` implementation. The prior special-case asymmetry (B0 forced to 0 while X1 reported `null`) is removed in code.

## Historical artifacts

Published held-out `summary.json` still shows X1 `f1: null` for empty predictions. That byte-frozen artifact is preserved. Recomputations and new runs use the unified convention above.

## Code

- `src/supply_chain_kg/evaluation/e2e/fact_metrics.py` (`_prf`, `b0_novel_metrics`)
- `src/supply_chain_kg/evaluation/construction/dual_reference.py` (`_prf`)
- `src/supply_chain_kg/evaluation/e2e/downstream.py` (`_prf`, `_prf_counts`)
- Regression: `tests/unit/m3/e2e/test_count_based_f1.py`
