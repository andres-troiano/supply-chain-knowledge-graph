from __future__ import annotations

import pytest

from supply_chain_kg.ontology.iri import (
    IriConstructionError,
    encode_iri_component,
    individual_iri,
    schema_term,
)
from supply_chain_kg.ontology.namespaces import SC


def test_deterministic_iri_construction() -> None:
    first = individual_iri("alpha", "facility", "FAC-A")
    second = individual_iri("alpha", "facility", "FAC-A")
    assert first == second
    assert str(first) == (
        "https://supply-chain-kg.invalid/world/alpha/facility/FAC-A"
    )


def test_cross_world_identity_isolation() -> None:
    alpha = individual_iri("alpha", "item", "ITM-A")
    beta = individual_iri("beta", "item", "ITM-A")
    assert alpha != beta


def test_cross_type_identifier_isolation() -> None:
    supplier = individual_iri("alpha", "supplier", "SHARED")
    customer = individual_iri("alpha", "customer", "SHARED")
    assert supplier != customer


def test_safe_iri_encoding() -> None:
    encoded = encode_iri_component("FAC 1/α")
    assert " " not in encoded
    assert "/" not in encoded
    iri = individual_iri("world 1", "item", "ITM/1")
    assert " " not in str(iri)
    assert str(iri).count("/") == 6


def test_schema_iris_are_distinct_from_instance_iris() -> None:
    schema = schema_term("Facility")
    instance = individual_iri("alpha", "facility", "FAC-A")
    assert schema == SC.Facility
    assert schema != instance
    assert "/ontology#" in str(schema)
    assert "/world/" in str(instance)


def test_rejects_blank_or_padded_components() -> None:
    with pytest.raises(IriConstructionError):
        encode_iri_component("")
    with pytest.raises(IriConstructionError):
        encode_iri_component(" FAC-A")
    with pytest.raises(IriConstructionError):
        individual_iri("alpha", "organization", "ORG-1")


def test_different_iris_are_not_documented_as_owl_inequality() -> None:
    # Construction utility returns distinct IRIs; it does not emit owl:differentFrom.
    left = individual_iri("alpha", "item", "ITM-A")
    right = individual_iri("alpha", "item", "ITM-B")
    assert left != right
