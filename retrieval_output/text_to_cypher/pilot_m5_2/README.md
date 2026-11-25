# M5.2 Text-to-Cypher pilot artifacts (operational)

Working copy of the authorized real-model pilot. Prefer the versioned snapshot:

`artifacts/m5_2_pilot/`

Operational cache/ledger live beside this directory and are gitignored.

## Contents

- `security_preflight.json` — DB read-only probe
- `expected_answers.json` — independent expected answers (not shown to the model)
- `P01.json` … `P14.json` — per-question traces (original pilot outcomes preserved)
- `pilot_results.json` / `pilot_summary.json` — aggregate
- `offline_replay.json` — no-paid replay of originally successful Cypher
- `p08_post_correction_replay.json` — separate post-validator-fix P08 replay

## Replay (no paid calls)

With M5.0 materialized on neo4j-test:

```bash
uv run --locked python scripts/m5_2_replay_pilot.py
```

Fresh model generation is not claimed to be deterministic; replay executes saved Cypher only.
