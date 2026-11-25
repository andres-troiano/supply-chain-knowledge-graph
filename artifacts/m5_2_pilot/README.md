# M5.2 Text-to-Cypher pilot — versioned artifacts

Sanitized snapshot of the authorized development pilot (2026-11-25).

Independent of operational caches and the live usage ledger under
`retrieval_output/text_to_cypher/`.

## Contents

| File | Purpose |
|---|---|
| `P01.json` … `P14.json` | Per-question generation/validation/execution traces |
| `expected_answers.json` | Independent expected answers (not shown to the model) |
| `pilot_results.json` / `pilot_summary.json` | Aggregate pilot record |
| `security_preflight.json` | Server-side read-only probe |
| `offline_replay.json` | No-paid replay of originally successful executions |
| `p08_post_correction_replay.json` | Separate post-fix replay of saved P08 Cypher |
| `usage_ledger_summary.json` | Token/cost counts only (no prompts or secrets) |

## Secrets

No API keys, passwords, or `.env` contents are included. Connection credentials
for replay come from the environment / defaults in `scripts/m5_2_replay_pilot.py`.

## Offline replay (no paid calls)

With the frozen M5.0 graph materialized on neo4j-test:

```bash
# Uses operational pilot_m5_2 path by default; copy this tree there if needed,
# or point the script at this directory after adjusting PILOT_DIR.
uv run --locked python scripts/m5_2_replay_pilot.py
```

Fresh model generation is not claimed to be deterministic; replay executes saved Cypher only.

## Original vs post-correction

Do not recalculate original pilot outcomes. P08 remains `rejected_schema` in
`P08.json`. The bound-variable validator fix is documented separately in
`p08_post_correction_replay.json` and `docs/m5_2_closure_report.md` (addendum).
