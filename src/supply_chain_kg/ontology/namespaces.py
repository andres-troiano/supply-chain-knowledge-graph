"""Project-specific experimental namespaces for the complementary ontology.

The `.invalid` host is reserved by RFC 2606. These IRIs are local experimental
identifiers. They do not claim ownership of a public namespace.
"""

from __future__ import annotations

from rdflib import Namespace, URIRef

ONTOLOGY_IRI = URIRef("https://supply-chain-kg.invalid/ontology")
ONTOLOGY_VERSION_IRI = URIRef("https://supply-chain-kg.invalid/ontology/1.1.0")
ONTOLOGY_VERSION = "1.1.0"

SC = Namespace("https://supply-chain-kg.invalid/ontology#")
INSTANCE_BASE = "https://supply-chain-kg.invalid/"
CLAIM_NS = Namespace("https://supply-chain-kg.invalid/claim#")

AP_ONTOLOGY_IRI = URIRef("https://supply-chain-kg.invalid/assertion-provenance")
AP_ONTOLOGY_VERSION_IRI = URIRef(
    "https://supply-chain-kg.invalid/assertion-provenance/1.0.0"
)
AP_ONTOLOGY_VERSION = "1.0.0"
AP = Namespace("https://supply-chain-kg.invalid/assertion-provenance#")
PROV = Namespace("http://www.w3.org/ns/prov#")
PROVENANCE_MAPPING_VERSION = "1.0.0"

DOMAIN_CLASS_NAMES: tuple[str, ...] = (
    "Organization",
    "Supplier",
    "Facility",
    "Item",
    "Customer",
    "Order",
    "Incident",
    "AcceptedRelation",
    "OperatesRelation",
    "ProductionRelation",
    "BOMRelation",
    "OrderLineRelation",
    "PlacesRelation",
    "AffectsRelation",
)

DOMAIN_OBJECT_PROPERTY_NAMES: tuple[str, ...] = (
    "operates",
    "produces",
    "producedBy",
    "usedIn",
    "hasConstituent",
    "usedInTransitively",
    "requiredBy",
    "places",
    "placedBy",
    "affects",
    "hasProductionAssociation",
    "structurallyExposesOrder",
    "structurallyExposesCustomer",
    "operatesSupplier",
    "operatedFacility",
    "productionFacility",
    "producedItem",
    "constituent",
    "parentItem",
    "orderedItem",
    "orderingOrder",
    "placingCustomer",
    "placedOrder",
    "affectingIncident",
    "affectedFacility",
)

DOMAIN_DATATYPE_PROPERTY_NAMES: tuple[str, ...] = (
    "canonicalId",
    "name",
    "country",
    "city",
    "category",
    "orderStatus",
    "dueDate",
    "incidentType",
    "incidentStatus",
    "startDate",
    "description",
    "leadTimeDays",
    "quantity",
    "canonicalFactId",
)

EXPORT_MAPPING_VERSION = "1.0.0"

INSTANCE_ENTITY_TYPES: frozenset[str] = frozenset(
    {"supplier", "facility", "item", "customer", "order", "incident"}
)
