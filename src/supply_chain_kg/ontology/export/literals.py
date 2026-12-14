"""Deterministic RDF literal mapping for canonical values."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from rdflib import Literal
from rdflib.namespace import XSD

from supply_chain_kg.ontology.export.errors import ExportError


def map_string(value: Any, *, field: str) -> Literal:
    if not isinstance(value, str):
        raise ExportError(f"{field} must be a string, got {type(value).__name__}")
    if value == "" or value.strip() != value:
        raise ExportError(
            f"{field} must be a non-empty string without leading or trailing whitespace"
        )
    return Literal(value, datatype=XSD.string)


def map_integer(value: Any, *, field: str) -> Literal:
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and value.is_integer() and not isinstance(value, bool):
            value = int(value)
        else:
            raise ExportError(f"{field} must be an integer, got {value!r}")
    return Literal(int(value), datatype=XSD.integer)


def map_quantity(value: Any, *, field: str) -> Literal:
    """Map a canonical quantity to xsd:double without rounding.

    Equality later uses exact Python float identity of the source numeric
    value after conversion through the same mapping, not a tolerance.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ExportError(f"{field} must be numeric, got {value!r}")
    quantity = float(value)
    if quantity <= 0:
        raise ExportError(f"{field} must be strictly positive, got {value!r}")
    return Literal(quantity, datatype=XSD.double)


def map_date(value: Any, *, field: str) -> Literal:
    if isinstance(value, datetime):
        raise ExportError(f"{field} must be a calendar date, not a datetime")
    if isinstance(value, date):
        iso = value.isoformat()
    elif isinstance(value, str):
        try:
            iso = date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ExportError(f"{field} is not an ISO calendar date: {value!r}") from exc
    elif hasattr(value, "to_native"):
        native = value.to_native()
        if isinstance(native, datetime) or not isinstance(native, date):
            raise ExportError(f"{field} Neo4j value is not a calendar date")
        iso = native.isoformat()
    else:
        raise ExportError(f"{field} has unsupported date type {type(value).__name__}")
    return Literal(iso, datatype=XSD.date)


def quantity_as_float(literal: Literal) -> float:
    return float(literal.toPython())
