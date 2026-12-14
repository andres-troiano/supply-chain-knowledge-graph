"""Load versioned SHACL shapes for canonical, semantic, and provenance profiles."""

from __future__ import annotations

import hashlib
from enum import StrEnum
from importlib.resources import files

from rdflib import Graph

SHAPES_VERSION = "1.0.0"
SHAPES_IRI = "https://supply-chain-kg.invalid/shapes/1.0.0"

# Frozen M7.4 evaluation digest over the previously evaluated integrity files.
# This identity is historical. Later provenance-profile edits do not change it.
EVALUATED_INTEGRITY_SHAPES_DIGEST = (
    "ce7a1a4f3bc43dda86ba9ffd3d6555c7416d948bee92761c4458d584e3c67f6d"
)
EVALUATED_INTEGRITY_SHAPE_FILES = (
    "shared.ttl",
    "canonical_export.ttl",
    "semantic.ttl",
)


class ValidationProfile(StrEnum):
    CANONICAL_EXPORT = "canonical_export"
    SEMANTIC = "semantic"
    PROVENANCE = "provenance"


PROFILE_FILES = {
    ValidationProfile.CANONICAL_EXPORT: ("shared.ttl", "canonical_export.ttl"),
    ValidationProfile.SEMANTIC: ("shared.ttl", "semantic.ttl"),
    ValidationProfile.PROVENANCE: ("provenance.ttl",),
}

# Canonical and semantic profiles retain the evaluated 1.0.0 identity.
# The provenance profile is separately versioned after restoring typed qualifier
# vocabulary checks. The loader itself is unchanged.
PROFILE_VERSIONS = {
    ValidationProfile.CANONICAL_EXPORT: "1.0.0",
    ValidationProfile.SEMANTIC: "1.0.0",
    ValidationProfile.PROVENANCE: "1.0.1",
}


def shapes_path(name: str):
    return files("supply_chain_kg.ontology").joinpath(f"shapes/{name}")


def profile_version(profile: ValidationProfile | str) -> str:
    return PROFILE_VERSIONS[ValidationProfile(profile)]


def _file_digest(names: tuple[str, ...]) -> str:
    hasher = hashlib.sha256()
    for name in names:
        hasher.update(shapes_path(name).read_bytes())
    return hasher.hexdigest()


def profile_digest(profile: ValidationProfile | str) -> str:
    selected = ValidationProfile(profile)
    return _file_digest(PROFILE_FILES[selected])


def evaluated_integrity_shapes_digest() -> str:
    """Return the historical combined digest of the M7.4 integrity shape files."""
    return _file_digest(EVALUATED_INTEGRITY_SHAPE_FILES)


def load_shapes(profile: ValidationProfile | str) -> Graph:
    selected = ValidationProfile(profile)
    graph = Graph()
    for name in PROFILE_FILES[selected]:
        graph.parse(shapes_path(name), format="turtle")
    return graph
