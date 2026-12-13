"""Single-collection exact-cosine index for RAG units."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from supply_chain_kg.baselines.units import RagUnit
from supply_chain_kg.semantic.models import IndexCollection, IndexUnit
from supply_chain_kg.semantic.vectors import VectorCollection, _as_matrix


def units_to_index_units(units: list[RagUnit]) -> list[IndexUnit]:
    return [
        IndexUnit(
            unit_id=u.unit_id,
            collection=IndexCollection.ENTITIES,
            embedding_text=u.embedding_text,
            source_text_hash=u.source_text_hash,
            metadata={
                **u.metadata,
                "unit_type": u.unit_type,
                "system_id": u.system_id,
                "source_ids": list(u.source_ids),
            },
        )
        for u in units
    ]


def build_collection(
    units: list[RagUnit],
    vectors: list[list[float]],
    *,
    model: str,
    dimensions: int,
    representation_version: str,
) -> VectorCollection:
    if len(units) != len(vectors):
        raise ValueError("units/vectors length mismatch")
    index_units = units_to_index_units(units)
    matrix = _as_matrix(vectors, dimensions=dimensions)
    by_id = {u.unit_id: u for u in index_units}
    return VectorCollection(
        name=IndexCollection.ENTITIES,
        unit_ids=[u.unit_id for u in index_units],
        matrix=matrix,
        units_by_id=by_id,
        dimensions=dimensions,
        embedding_model=model,
        representation_version=representation_version,
    )


def save_collection(collection: VectorCollection, out_dir: Path, *, extra: dict[str, Any] | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / "vectors.npy", collection.matrix)
    (out_dir / "unit_ids.json").write_text(
        json.dumps(collection.unit_ids, indent=2) + "\n", encoding="utf-8"
    )
    units = []
    for uid in collection.unit_ids:
        u = collection.units_by_id[uid]
        units.append(
            {
                "unit_id": u.unit_id,
                "embedding_text": u.embedding_text,
                "source_text_hash": u.source_text_hash,
                "metadata": u.metadata,
            }
        )
    (out_dir / "units.json").write_text(json.dumps(units, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "embedding_model": collection.embedding_model,
        "dimensions": collection.dimensions,
        "representation_version": collection.representation_version,
        "n_units": len(collection.unit_ids),
        "similarity": "exact_cosine",
        **(extra or {}),
    }
    (out_dir / "index_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def load_collection(index_dir: Path) -> tuple[VectorCollection, dict[str, Any]]:
    meta = json.loads((index_dir / "index_manifest.json").read_text(encoding="utf-8"))
    ids = json.loads((index_dir / "unit_ids.json").read_text(encoding="utf-8"))
    units_raw = json.loads((index_dir / "units.json").read_text(encoding="utf-8"))
    matrix = np.load(index_dir / "vectors.npy")
    by_raw = {u["unit_id"]: u for u in units_raw}
    units = [
        IndexUnit(
            unit_id=uid,
            collection=IndexCollection.ENTITIES,
            embedding_text=by_raw[uid]["embedding_text"],
            source_text_hash=by_raw[uid]["source_text_hash"],
            metadata=dict(by_raw[uid].get("metadata") or {}),
        )
        for uid in ids
    ]
    coll = VectorCollection(
        name=IndexCollection.ENTITIES,
        unit_ids=list(ids),
        matrix=_as_matrix(matrix, dimensions=int(meta["dimensions"])),
        units_by_id={u.unit_id: u for u in units},
        dimensions=int(meta["dimensions"]),
        embedding_model=meta["embedding_model"],
        representation_version=meta.get("representation_version", ""),
    )
    return coll, meta
