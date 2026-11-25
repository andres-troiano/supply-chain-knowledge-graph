# M5.0 Frozen L2 Extraction Archive

## Contents

- `documents/GDOC*.json` — per-document extraction outcomes (raw, grounded, status, metadata)
- `cache/*.json` — cache payloads keyed by content-addressed cache key (replay identity)
- `ARCHIVE_MANIFEST.json` — configuration identity, document content hashes, cache key map

## Offline replay (no API key, no live cache)

```bash
# Uses archive cache only (isolated temp or direct path)
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --verify-archive-replay
```

Construction and materialization:

```bash
uv run --locked python -m supply_chain_kg.evaluation.m5_world.closure --materialize-offline
```

Do not store credentials or operational ledgers here.
