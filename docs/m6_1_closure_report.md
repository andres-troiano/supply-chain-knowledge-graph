# M6.1 Closure Report

**Status:** M6.1 closed. Benchmark frozen after owner approval of the corrected 40-question set.  
**World freeze (unchanged):** `data/m6_world/FREEZE.json` aggregate `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`  
**Benchmark freeze:** `data/m6_world/reference/benchmark/BENCHMARK_FREEZE.json`  
**Runtime bound:** `M6_BOM_DEPTH = 10`. Independent references retain complete reachability at that depth.

## What was frozen

- 40 questions and independent R-source references
- Scoring specifications
- Proposed expansion subset (10 IDs)
- Draft preselection and correction history (preserved)

The benchmark freeze is evaluation-only and separate from the constructed-world freeze. Approved question wording and reference answers were not rewritten at freeze time.

## Expansion subset

Preserved approved IDs:

`M6Q-M01`, `M6Q-M02`, `M6Q-M07`, `M6Q-S01`, `M6Q-S02`, `M6Q-S06`, `M6Q-S12`, `M6Q-E05`, `M6Q-L06`, `M6Q-M08`

Applicability vs the existing Semantic GraphRAG operation catalog is documented in `expansion_subset.json`. Questions whose information need is not a supported structural expansion remain in the primary 40; the expansion experiment must report non-applicability rather than adding new operations or oracle interpretations.

## Integrity

- Constructed-world integrity file hashes vs `integrity_manifest.json`: unchanged at freeze.
- Benchmark artifacts live under `reference/benchmark/` only.

## Remaining work

M6.2 conventional RAG baselines and later comparative execution are out of scope for this closure.
