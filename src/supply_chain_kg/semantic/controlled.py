"""Controlled / simulated vectors for offline M5.3a (no paid embedding calls)."""

from __future__ import annotations

import hashlib
import math
from typing import Iterable

import numpy as np

from supply_chain_kg.semantic.models import IndexUnit
from supply_chain_kg.semantic.vectors import VectorStore, build_collection
from supply_chain_kg.semantic.models import IndexCollection


def _stable_seed_bytes(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def controlled_vector_from_text(text: str, *, dimensions: int, salt: str = "m5.3a") -> list[float]:
    """Deterministic pseudo-embedding from text (not a real embedding model).

    Used only for offline pipeline verification. Must not be reported as
    evidence of real embedding quality.
    """
    if dimensions < 8:
        raise ValueError("dimensions must be >= 8")
    seed = int.from_bytes(_stable_seed_bytes(salt + "\0" + text)[:8], "big") % (2**32 - 1)
    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(dimensions)
    # Mix in a few text-dependent hashed bins for controllable near-duplicates
    digest = _stable_seed_bytes(text)
    for i in range(min(32, dimensions)):
        vec[i] += (digest[i % len(digest)] / 255.0) - 0.5
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        vec[0] = 1.0
        norm = 1.0
    vec = vec / norm
    return [float(x) for x in vec]


def controlled_vectors_for_units(
    units: Iterable[IndexUnit],
    *,
    dimensions: int,
    salt: str = "m5.3a",
) -> dict[str, list[float]]:
    return {
        u.unit_id: controlled_vector_from_text(u.embedding_text, dimensions=dimensions, salt=salt)
        for u in units
    }


def boost_query_toward_units(
    base_query: list[float],
    target_vectors: list[list[float]],
    *,
    weight: float = 0.85,
) -> list[float]:
    """Construct a query vector that ranks target units highly (offline demos)."""
    q = np.asarray(base_query, dtype=np.float64)
    if not target_vectors:
        return [float(x) for x in q]
    targets = np.asarray(target_vectors, dtype=np.float64)
    mean_t = targets.mean(axis=0)
    mixed = (1.0 - weight) * q + weight * mean_t
    n = float(np.linalg.norm(mixed))
    if n == 0.0:
        mixed[0] = 1.0
        n = 1.0
    mixed = mixed / n
    return [float(x) for x in mixed]


def build_controlled_store(
    entity_units: list[IndexUnit],
    assertion_units: list[IndexUnit],
    *,
    dimensions: int,
    embedding_model: str = "controlled-m5.3a",
    freeze: dict | None = None,
    salt: str = "m5.3a",
) -> tuple[VectorStore, dict[str, list[float]], dict[str, list[float]]]:
    ent_vecs = controlled_vectors_for_units(entity_units, dimensions=dimensions, salt=salt)
    asr_vecs = controlled_vectors_for_units(assertion_units, dimensions=dimensions, salt=salt)
    store = VectorStore(
        entities=build_collection(
            entity_units,
            ent_vecs,
            name=IndexCollection.ENTITIES,
            dimensions=dimensions,
            embedding_model=embedding_model,
            extra_metadata={"vector_source": "controlled"},
        ),
        assertions=build_collection(
            assertion_units,
            asr_vecs,
            name=IndexCollection.ASSERTIONS,
            dimensions=dimensions,
            embedding_model=embedding_model,
            extra_metadata={"vector_source": "controlled"},
        ),
        freeze=dict(freeze or {}),
        notes=[
            "Vectors are controlled/simulated for offline verification only.",
            "Not evidence of real embedding model quality.",
        ],
    )
    return store, ent_vecs, asr_vecs


def unit_vector(store: VectorStore, unit_id: str) -> list[float]:
    if unit_id in store.entities.units_by_id:
        idx = store.entities.unit_ids.index(unit_id)
        return [float(x) for x in store.entities.matrix[idx]]
    if unit_id in store.assertions.units_by_id:
        idx = store.assertions.unit_ids.index(unit_id)
        return [float(x) for x in store.assertions.matrix[idx]]
    raise KeyError(unit_id)
