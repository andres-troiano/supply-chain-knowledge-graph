#!/usr/bin/env python3
"""Build M5.3a controlled vector index artifacts from frozen M5.0 runtime data (no paid calls)."""

from __future__ import annotations

import json
from pathlib import Path

from supply_chain_kg.retrieval.serialize import to_jsonable
from supply_chain_kg.semantic.config import (
    DEFAULT_INDEX_DIR,
    ensure_semantic_dirs,
    load_freeze_identity,
)
from supply_chain_kg.semantic.controlled import build_controlled_store
from supply_chain_kg.semantic.index import build_index_collections, units_to_jsonable
from supply_chain_kg.semantic.vectors import save_vector_artifacts

# Offline-friendly dimensions (full 1536 reserved for M5.3b real embeddings)
CONTROLLED_DIMENSIONS = 64


def main() -> int:
    ensure_semantic_dirs()
    entities, assertions, report = build_index_collections()
    freeze = load_freeze_identity()
    store, _, _ = build_controlled_store(
        entities,
        assertions,
        dimensions=CONTROLLED_DIMENSIONS,
        freeze={
            "world_version": freeze.get("world_version"),
            "aggregate_sha256": freeze.get("aggregate_sha256"),
            "stage": freeze.get("stage"),
        },
    )
    out = DEFAULT_INDEX_DIR / "controlled_v1"
    paths = save_vector_artifacts(
        store, out, entity_units=entities, assertion_units=assertions
    )
    report_path = out / "build_report.json"
    report_path.write_text(
        json.dumps(to_jsonable(report), indent=2) + "\n", encoding="utf-8"
    )
    samples = {
        "entity_samples": units_to_jsonable(entities[:3] + [u for u in entities if u.metadata.get("entity_type") == "Item"][:2] + [u for u in entities if u.metadata.get("entity_type") == "Incident"][:2]),
        "assertion_samples": units_to_jsonable(
            [u for u in assertions if "GDOC013" in u.unit_id]
            + [u for u in assertions if "GDOC016" in u.unit_id]
            + [u for u in assertions if "GDOC071" in u.unit_id]
        )[:6],
    }
    (out / "representation_samples.json").write_text(
        json.dumps(samples, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "entity_counts": report.entity_counts,
                "assertion_count": report.assertion_count,
                "total_units": report.total_units,
                "dimensions": CONTROLLED_DIMENSIONS,
                "out": str(out),
                "paths": {k: str(v) for k, v in paths.items()},
            },
            indent=2,
        )
    )
    expected_entities = 40 + 62 + 200 + 39
    assert report.total_units == expected_entities + report.assertion_count
    assert sum(report.entity_counts.values()) == expected_entities
    assert report.assertion_count == 139
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
