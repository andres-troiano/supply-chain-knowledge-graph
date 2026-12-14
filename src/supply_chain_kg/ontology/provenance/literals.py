"""Literal mapping for provenance payloads that must preserve source text."""

from __future__ import annotations

from typing import Any

from rdflib import Literal
from rdflib.namespace import XSD

from supply_chain_kg.ontology.export.errors import ExportError


def map_preserved_text(value: Any, *, field: str) -> Literal:
    if not isinstance(value, str):
        raise ExportError(f"{field} must be a string, got {type(value).__name__}")
    if value == "":
        raise ExportError(f"{field} must be a non-empty string")
    return Literal(value, datatype=XSD.string)


def map_optional_preserved_text(value: Any, *, field: str) -> Literal | None:
    if value is None:
        return None
    return map_preserved_text(value, field=field)


def map_boolean(value: Any, *, field: str) -> Literal:
    if not isinstance(value, bool):
        raise ExportError(f"{field} must be a boolean, got {value!r}")
    return Literal(value, datatype=XSD.boolean)


def map_non_negative_int(value: Any, *, field: str) -> Literal:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ExportError(f"{field} must be an integer, got {value!r}")
    if value < 0:
        raise ExportError(f"{field} must be non-negative, got {value!r}")
    return Literal(value, datatype=XSD.integer)
