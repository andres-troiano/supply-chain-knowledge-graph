"""Local exact cosine-similarity vector store (no external ANN / Neo4j vector index)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from supply_chain_kg.semantic.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_EMBEDDING_MODEL,
    INDEX_SCHEMA_VERSION,
    REPRESENTATION_VERSION,
)
from supply_chain_kg.semantic.models import IndexCollection, IndexUnit, ScoredCandidate


class VectorValidationError(ValueError):
    pass


def _as_matrix(vectors: list[list[float]] | np.ndarray, *, dimensions: int) -> np.ndarray:
    arr = np.asarray(vectors, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.ndim != 2:
        raise VectorValidationError(f"expected 2D vectors, got shape {arr.shape}")
    if arr.shape[1] != dimensions:
        raise VectorValidationError(
            f"dimension mismatch: expected {dimensions}, got {arr.shape[1]}"
        )
    if not np.isfinite(arr).all():
        raise VectorValidationError("non-finite values in vectors")
    norms = np.linalg.norm(arr, axis=1)
    if np.any(norms == 0.0):
        raise VectorValidationError("zero-norm vector rejected")
    return arr


def cosine_similarity_matrix(matrix: np.ndarray, query: np.ndarray) -> np.ndarray:
    """Exact cosine similarity; query shape (D,) or (1, D)."""
    q = np.asarray(query, dtype=np.float64).reshape(-1)
    if q.ndim != 1:
        raise VectorValidationError("query must be 1D")
    if matrix.shape[1] != q.shape[0]:
        raise VectorValidationError("query dimension mismatch")
    if not np.isfinite(q).all():
        raise VectorValidationError("non-finite query values")
    qn = np.linalg.norm(q)
    if qn == 0.0:
        raise VectorValidationError("zero-norm query rejected")
    mn = np.linalg.norm(matrix, axis=1)
    # Safe: matrix rows already validated non-zero at ingest
    return (matrix @ q) / (mn * qn)


@dataclass
class VectorCollection:
    name: IndexCollection
    unit_ids: list[str]
    matrix: np.ndarray
    units_by_id: dict[str, IndexUnit]
    dimensions: int
    embedding_model: str
    representation_version: str = REPRESENTATION_VERSION
    metadata: dict[str, Any] = field(default_factory=dict)

    def search(
        self,
        query: list[float] | np.ndarray,
        *,
        top_k: int = 8,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[ScoredCandidate]:
        q = np.asarray(query, dtype=np.float64).reshape(-1)
        if q.shape[0] != self.dimensions:
            raise VectorValidationError(
                f"query dim {q.shape[0]} != collection dim {self.dimensions}"
            )
        if not np.isfinite(q).all():
            raise VectorValidationError("non-finite query")
        if float(np.linalg.norm(q)) == 0.0:
            raise VectorValidationError("zero-norm query")

        eligible_idx = list(range(len(self.unit_ids)))
        if metadata_filter:
            eligible_idx = []
            for i, uid in enumerate(self.unit_ids):
                meta = self.units_by_id[uid].metadata
                if all(meta.get(k) == v for k, v in metadata_filter.items()):
                    eligible_idx.append(i)
        if not eligible_idx:
            return []

        sub = self.matrix[eligible_idx]
        scores = cosine_similarity_matrix(sub, q)
        # Deterministic tie-break: (-score, unit_id)
        order = sorted(
            range(len(eligible_idx)),
            key=lambda j: (-float(scores[j]), self.unit_ids[eligible_idx[j]]),
        )
        out: list[ScoredCandidate] = []
        for rank, j in enumerate(order[: max(0, top_k)], start=1):
            i = eligible_idx[j]
            uid = self.unit_ids[i]
            unit = self.units_by_id[uid]
            out.append(
                ScoredCandidate(
                    unit_id=uid,
                    collection=self.name,
                    score=float(scores[j]),
                    rank=rank,
                    embedding_text=unit.embedding_text,
                    metadata=dict(unit.metadata),
                )
            )
        return out


@dataclass
class VectorStore:
    entities: VectorCollection
    assertions: VectorCollection
    freeze: dict[str, Any] = field(default_factory=dict)
    index_schema_version: str = INDEX_SCHEMA_VERSION
    notes: list[str] = field(default_factory=list)

    def search_entities(
        self,
        query: list[float] | np.ndarray,
        *,
        top_k: int = 8,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[ScoredCandidate]:
        return self.entities.search(query, top_k=top_k, metadata_filter=metadata_filter)

    def search_assertions(
        self,
        query: list[float] | np.ndarray,
        *,
        top_k: int = 8,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[ScoredCandidate]:
        return self.assertions.search(query, top_k=top_k, metadata_filter=metadata_filter)


def build_collection(
    units: Iterable[IndexUnit],
    vectors_by_id: dict[str, list[float]],
    *,
    name: IndexCollection,
    dimensions: int,
    embedding_model: str,
    extra_metadata: dict[str, Any] | None = None,
) -> VectorCollection:
    units_list = list(units)
    unit_ids = [u.unit_id for u in units_list]
    missing = [uid for uid in unit_ids if uid not in vectors_by_id]
    if missing:
        raise VectorValidationError(f"missing vectors for {len(missing)} units (e.g. {missing[:3]})")
    matrix = _as_matrix([vectors_by_id[uid] for uid in unit_ids], dimensions=dimensions)
    return VectorCollection(
        name=name,
        unit_ids=unit_ids,
        matrix=matrix,
        units_by_id={u.unit_id: u for u in units_list},
        dimensions=dimensions,
        embedding_model=embedding_model,
        metadata=dict(extra_metadata or {}),
    )


def save_vector_artifacts(
    store: VectorStore,
    out_dir: Path,
    *,
    entity_units: list[IndexUnit],
    assertion_units: list[IndexUnit],
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    def _dump_collection(coll: VectorCollection, stem: str) -> None:
        meta_path = out_dir / f"{stem}_meta.json"
        vec_path = out_dir / f"{stem}_vectors.npy"
        units_path = out_dir / f"{stem}_units.json"
        np.save(vec_path, coll.matrix)
        meta = {
            "collection": coll.name.value,
            "unit_ids": coll.unit_ids,
            "dimensions": coll.dimensions,
            "embedding_model": coll.embedding_model,
            "representation_version": coll.representation_version,
            "n_units": len(coll.unit_ids),
            "source_text_hashes": {
                uid: coll.units_by_id[uid].source_text_hash for uid in coll.unit_ids
            },
            "metadata": coll.metadata,
        }
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        units_path.write_text(
            json.dumps(
                [
                    {
                        **asdict(u),
                        "collection": u.collection.value,
                    }
                    for u in (entity_units if stem == "entities" else assertion_units)
                ],
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        paths[f"{stem}_meta"] = meta_path
        paths[f"{stem}_vectors"] = vec_path
        paths[f"{stem}_units"] = units_path

    _dump_collection(store.entities, "entities")
    _dump_collection(store.assertions, "assertions")
    manifest = {
        "index_schema_version": store.index_schema_version,
        "representation_version": REPRESENTATION_VERSION,
        "embedding_model": store.entities.embedding_model,
        "dimensions": store.entities.dimensions,
        "freeze": store.freeze,
        "entity_count": len(store.entities.unit_ids),
        "assertion_count": len(store.assertions.unit_ids),
        "notes": store.notes
        + [
            "Exact cosine similarity only; scores are not calibrated probabilities.",
            "Do not merge raw scores across heterogeneous collections as if calibrated.",
            "Offline replay of saved query vectors ≠ embedding previously unseen questions.",
        ],
        "default_embedding_model_target": DEFAULT_EMBEDDING_MODEL,
        "default_dimensions_target": DEFAULT_EMBEDDING_DIMENSIONS,
    }
    man_path = out_dir / "index_manifest.json"
    man_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    paths["manifest"] = man_path
    return paths


def load_vector_store(index_dir: Path) -> VectorStore:
    def _load(stem: str, collection: IndexCollection) -> VectorCollection:
        meta = json.loads((index_dir / f"{stem}_meta.json").read_text(encoding="utf-8"))
        units_raw = json.loads((index_dir / f"{stem}_units.json").read_text(encoding="utf-8"))
        matrix = np.load(index_dir / f"{stem}_vectors.npy")
        units = [
            IndexUnit(
                unit_id=u["unit_id"],
                collection=IndexCollection(u["collection"]),
                embedding_text=u["embedding_text"],
                source_text_hash=u["source_text_hash"],
                metadata=dict(u.get("metadata") or {}),
            )
            for u in units_raw
        ]
        by_id = {u.unit_id: u for u in units}
        if list(meta["unit_ids"]) != [u.unit_id for u in units]:
            # Allow meta order to define matrix row order
            ordered = [by_id[uid] for uid in meta["unit_ids"]]
            by_id = {u.unit_id: u for u in ordered}
        dims = int(meta["dimensions"])
        matrix = _as_matrix(matrix, dimensions=dims)
        if matrix.shape[0] != len(meta["unit_ids"]):
            raise VectorValidationError("vector rows != unit_ids")
        return VectorCollection(
            name=collection,
            unit_ids=list(meta["unit_ids"]),
            matrix=matrix,
            units_by_id=by_id,
            dimensions=dims,
            embedding_model=meta["embedding_model"],
            representation_version=meta.get("representation_version", REPRESENTATION_VERSION),
            metadata=dict(meta.get("metadata") or {}),
        )

    manifest = json.loads((index_dir / "index_manifest.json").read_text(encoding="utf-8"))
    return VectorStore(
        entities=_load("entities", IndexCollection.ENTITIES),
        assertions=_load("assertions", IndexCollection.ASSERTIONS),
        freeze=dict(manifest.get("freeze") or {}),
        index_schema_version=manifest.get("index_schema_version", INDEX_SCHEMA_VERSION),
        notes=list(manifest.get("notes") or []),
    )


def validate_freeze_match(store: VectorStore, expected: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in ("world_version", "aggregate_sha256"):
        if store.freeze.get(key) != expected.get(key):
            errors.append(
                f"freeze mismatch {key}: store={store.freeze.get(key)!r} expected={expected.get(key)!r}"
            )
    return errors
