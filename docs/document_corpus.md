# Document Corpus (M3.1 v1.1)

| Field | Value |
|---|---|
| Active corpus version | `m3.1-corpus-1.1.0` |
| Annotation version | `m3.1-annotations-1.1.0` |
| Benchmark as-of date | `2026-06-01` |
| Superseded version | `m3.1-corpus-1.0.0` (snapshot under `data/documents_snapshots/`) |
| Integrity aggregate | see `data/documents/integrity_manifest.json` |
| Freeze marker | `data/documents/FREEZE.json` |

The v1.0 corpus was **not** used for extractor development or held-out evaluation. v1.1 is the first experimental freeze for M3.2+.

## Partitions

| Partition | Documents | Identity namespace |
|---|---:|---|
| fixture | 18 | M1 `SUP-` / `FAC-` / `ITM-` |
| development | 36 | `M3D*` |
| heldout_test | 72 | `M3T*` |

## Authoring

- **Fixture:** manually revised English prose; `author_inspected`.
- **Development:** ops-memo / announcement linguistic family (25 recipes).
- **Held-out:** newswire / regulatory / investor family (26 recipes), **disjoint** from development templates.

Shared domain categories; **no shared normalized document fingerprints** across development and held-out after v1.1.

## Key v1.1 corrections

- Source stance and attribution.
- Possible vs conditional modality.
- Production cessation dual-assertion policy.
- Relationship vs attribute corroboration.
- Removed inferred geography and benchmark-aware “unknown/ambiguous catalog” wording.
- Multi-span evidence enriched in generated partitions.
- Freeze protection + integrity hashes for documents, annotations, catalogs, and graphs.

## Validation / integrity commands

```bash
uv run --locked supply-chain-kg corpus validate
uv run --locked supply-chain-kg corpus stats
uv run --locked supply-chain-kg corpus verify-hashes
uv run --locked supply-chain-kg corpus inspect --partition fixture --document-id FXDOC12 --with-annotations
```

Rebuild into a **separate** directory by default. Overwriting the frozen active corpus requires `--allow-replace-frozen` and writes a backup under `data/documents_snapshots/`.

```bash
# Safe: build elsewhere
uv run --locked supply-chain-kg-corpus-build --root /tmp/m3-corpus-rebuild --no-freeze

# Explicit replace (backup first):
uv run --locked supply-chain-kg-corpus-build --allow-replace-frozen
```

## Held-out discipline

After freeze, M3.2/M3.3 must use only fixture and development for prompt/rule/policy work. Do not inspect individual held-out texts. This is **procedural** isolation, not access-control security.

## Known limitations

- Multi-event density outside fixture remains modest.
- Generated prose is still synthetic, though no longer a single shared skeleton across partitions.
- No independent human review of the full corpus.
- `unknown` modality remains rare by design.
