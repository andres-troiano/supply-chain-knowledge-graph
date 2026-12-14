"""Load versioned SHACL shapes for canonical and semantic validation profiles."""

from __future__ import annotations

from enum import StrEnum
from importlib.resources import files

from rdflib import Graph

SHAPES_VERSION = "1.0.0"
SHAPES_IRI = "https://supply-chain-kg.invalid/shapes/1.0.0"


class ValidationProfile(StrEnum):
    CANONICAL_EXPORT = "canonical_export"
    SEMANTIC = "semantic"
    PROVENANCE = "provenance"


PROFILE_FILES = {
    ValidationProfile.CANONICAL_EXPORT: ("shared.ttl", "canonical_export.ttl"),
    ValidationProfile.SEMANTIC: ("shared.ttl", "semantic.ttl"),
    ValidationProfile.PROVENANCE: ("provenance.ttl",),
}


def shapes_path(name: str):
    return files("supply_chain_kg.ontology").joinpath(f"shapes/{name}")


def load_shapes(profile: ValidationProfile | str) -> Graph:
    selected = ValidationProfile(profile)
    graph = Graph()
    for name in PROFILE_FILES[selected]:
        graph.parse(shapes_path(name), format="turtle")
    return graph
