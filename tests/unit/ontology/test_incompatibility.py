from __future__ import annotations

from rdflib.namespace import RDF

from supply_chain_kg.ontology.namespaces import SC
from tests.unit.ontology.conftest import inferred, iri, reason_fixture, typed


def test_organization_and_facility_are_incompatible() -> None:
    result = reason_fixture("incompat_org_facility.ttl")
    individual = iri("facility", "BAD-ORG-FAC")
    assert typed(result, individual, SC.Organization)
    assert typed(result, individual, SC.Facility)
    assert result.incompatible
    assert any("Disjoint classes" in message for message in result.diagnostic_messages)
    assert result.diagnostic_triples


def test_supplier_classified_as_facility_by_domain_inference_is_incompatible() -> None:
    result = reason_fixture("incompat_supplier_produces.ttl")
    supplier = iri("supplier", "SUP-NORTH")
    assert typed(result, supplier, SC.Supplier)
    assert inferred(result, supplier, RDF.type, SC.Facility)
    assert inferred(result, supplier, RDF.type, SC.Organization)
    assert result.incompatible
    assert any("Disjoint classes" in message for message in result.diagnostic_messages)


def test_supplier_and_customer_dual_typing_remains_compatible() -> None:
    result = reason_fixture("compat_supplier_customer.ttl")
    org = iri("supplier", "ORG-BOTH")
    assert typed(result, org, SC.Supplier)
    assert typed(result, org, SC.Customer)
    assert not result.incompatible
    assert result.diagnostic_messages == ()
