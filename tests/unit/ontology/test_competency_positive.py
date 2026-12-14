from __future__ import annotations

from rdflib.namespace import RDF

from supply_chain_kg.ontology.namespaces import SC
from tests.unit.ontology.conftest import (
    explicit,
    has_triple,
    inferred,
    iri,
    reason_fixture,
    typed,
)


def test_p01_supplier_classified_as_organization() -> None:
    result = reason_fixture("p01_p02_subclass.ttl")
    supplier = iri("supplier", "SUP-NORTH")
    assert explicit(result, supplier, RDF.type, SC.Supplier)
    assert not explicit(result, supplier, RDF.type, SC.Organization)
    assert inferred(result, supplier, RDF.type, SC.Organization)


def test_p02_customer_classified_as_organization() -> None:
    result = reason_fixture("p01_p02_subclass.ttl")
    customer = iri("customer", "CUS-EAST")
    assert explicit(result, customer, RDF.type, SC.Customer)
    assert not explicit(result, customer, RDF.type, SC.Organization)
    assert inferred(result, customer, RDF.type, SC.Organization)


def test_p03_produces_domain_infers_facility() -> None:
    result = reason_fixture("p03_p04_domain_range.ttl")
    facility = iri("facility", "FAC-UNTYPED")
    assert not explicit(result, facility, RDF.type, SC.Facility)
    assert inferred(result, facility, RDF.type, SC.Facility)


def test_p04_produces_range_infers_item() -> None:
    result = reason_fixture("p03_p04_domain_range.ttl")
    item = iri("item", "ITM-UNTYPED")
    assert not explicit(result, item, RDF.type, SC.Item)
    assert inferred(result, item, RDF.type, SC.Item)


def test_p05_inverse_production_both_directions() -> None:
    forward = reason_fixture("p05_inverse_produces.ttl")
    facility = iri("facility", "FAC-A")
    item = iri("item", "ITM-A")
    assert explicit(forward, facility, SC.produces, item)
    assert not explicit(forward, item, SC.producedBy, facility)
    assert inferred(forward, item, SC.producedBy, facility)

    reverse = reason_fixture("p05_inverse_produced_by.ttl")
    facility_b = iri("facility", "FAC-B")
    item_b = iri("item", "ITM-B")
    assert explicit(reverse, item_b, SC.producedBy, facility_b)
    assert not explicit(reverse, facility_b, SC.produces, item_b)
    assert inferred(reverse, facility_b, SC.produces, item_b)


def test_p05_inverse_used_in_and_places() -> None:
    bom = reason_fixture("p06_p07_bom.ttl")
    sensor = iri("item", "ITM-SENSOR")
    board = iri("item", "ITM-BOARD")
    assert inferred(bom, board, SC.hasConstituent, sensor)

    exposure = reason_fixture("p11_customer_exposure.ttl")
    order = iri("order", "ORD-DIRECT")
    customer = iri("customer", "CUS-EAST")
    assert explicit(exposure, order, SC.placedBy, customer)
    assert inferred(exposure, customer, SC.places, order)


def test_p06_direct_used_in_implies_transitive_property() -> None:
    result = reason_fixture("p06_p07_bom.ttl")
    sensor = iri("item", "ITM-SENSOR")
    board = iri("item", "ITM-BOARD")
    assert explicit(result, sensor, SC.usedIn, board)
    assert not explicit(result, sensor, SC.usedInTransitively, board)
    assert inferred(result, sensor, SC.usedInTransitively, board)


def test_p07_multi_level_bom_transitivity() -> None:
    result = reason_fixture("p06_p07_bom.ttl")
    sensor = iri("item", "ITM-SENSOR")
    pump = iri("item", "ITM-PUMP")
    assert not explicit(result, sensor, SC.usedIn, pump)
    assert not explicit(result, sensor, SC.usedInTransitively, pump)
    assert inferred(result, sensor, SC.usedInTransitively, pump)


def test_p08_supplier_production_association_chain() -> None:
    result = reason_fixture("p08_production_association.ttl")
    supplier = iri("supplier", "SUP-NORTH")
    item = iri("item", "ITM-A")
    assert not explicit(result, supplier, SC.hasProductionAssociation, item)
    assert inferred(result, supplier, SC.hasProductionAssociation, item)


def test_p09_direct_structural_order_exposure() -> None:
    result = reason_fixture("p09_direct_exposure.ttl")
    incident = iri("incident", "INC-FIRE")
    order = iri("order", "ORD-DIRECT")
    assert not explicit(result, incident, SC.structurallyExposesOrder, order)
    assert inferred(result, incident, SC.structurallyExposesOrder, order)


def test_p10_indirect_structural_order_exposure() -> None:
    result = reason_fixture("p10_indirect_exposure.ttl")
    incident = iri("incident", "INC-FIRE")
    order = iri("order", "ORD-INDIRECT")
    sensor = iri("item", "ITM-SENSOR")
    pump = iri("item", "ITM-PUMP")
    assert inferred(result, sensor, SC.usedInTransitively, pump)
    assert not explicit(result, incident, SC.structurallyExposesOrder, order)
    assert inferred(result, incident, SC.structurallyExposesOrder, order)


def test_p11_customer_exposure_requires_prior_order_exposure() -> None:
    result = reason_fixture("p11_customer_exposure.ttl")
    incident = iri("incident", "INC-FIRE")
    order = iri("order", "ORD-DIRECT")
    customer = iri("customer", "CUS-EAST")
    assert inferred(result, incident, SC.structurallyExposesOrder, order)
    assert not explicit(result, incident, SC.structurallyExposesCustomer, customer)
    assert inferred(result, incident, SC.structurallyExposesCustomer, customer)


def test_p12_supplier_and_customer_roles_are_compatible() -> None:
    result = reason_fixture("p12_dual_role.ttl")
    org = iri("supplier", "ORG-BOTH")
    assert typed(result, org, SC.Supplier)
    assert typed(result, org, SC.Customer)
    assert inferred(result, org, RDF.type, SC.Organization)
    assert not result.incompatible
    assert result.diagnostic_messages == ()
    assert has_triple(result, org, RDF.type, SC.Organization)
