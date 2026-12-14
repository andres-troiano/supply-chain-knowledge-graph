"""Independent reference for approved domain inferences.

This module uses canonical records and graph traversal. It does not call
owlrl, SPARQL, or the reasoner domain projection.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from rdflib import RDF, URIRef

from supply_chain_kg.models import Dataset
from supply_chain_kg.ontology.export.snapshot import CanonicalSnapshot
from supply_chain_kg.ontology.iri import individual_iri
from supply_chain_kg.ontology.namespaces import SC

REFERENCE_VERSION = "1.0.0"

COVERED_AXIOMS = (
    "Supplier and Customer are subclasses of Organization",
    "producedBy is the inverse of produces",
    "hasConstituent is the inverse of usedIn",
    "placedBy is the inverse of places",
    "usedIn is a subproperty of usedInTransitively",
    "usedInTransitively is transitive and not declared reflexive",
    "operates o produces implies hasProductionAssociation",
    "affects o produces o requiredBy implies structurallyExposesOrder",
    "affects o produces o usedInTransitively o requiredBy implies structurallyExposesOrder",
    "structurallyExposesOrder o placedBy implies structurallyExposesCustomer",
)


def _parents(dataset: Dataset) -> dict[str, set[str]]:
    parents: dict[str, set[str]] = defaultdict(set)
    for row in dataset.used_in:
        parents[row.constituent_item_id].add(row.parent_item_id)
    return parents


def transitive_parents(dataset: Dataset) -> dict[str, set[str]]:
    """Unbounded USED_IN reachability, excluding the start item unless a cycle returns."""
    parents = _parents(dataset)
    result: dict[str, set[str]] = {}
    items = {row.id for row in dataset.items}
    for item_id in items:
        seen: set[str] = set()
        queue = deque(parents.get(item_id, ()))
        while queue:
            current = queue.popleft()
            if current in seen:
                continue
            seen.add(current)
            queue.extend(parents.get(current, ()))
        result[item_id] = seen
    return result


def expected_relations(dataset: Dataset) -> dict[str, set[tuple[str, str]]]:
    produces = {(row.facility_id, row.item_id) for row in dataset.produces}
    used_in = {(row.constituent_item_id, row.parent_item_id) for row in dataset.used_in}
    places = {(row.customer_id, row.id) for row in dataset.orders}
    operates = {(row.supplier_id, row.id) for row in dataset.facilities}
    affects = {(row.incident_id, row.facility_id) for row in dataset.incident_facilities}
    required_by = {(row.item_id, row.order_id) for row in dataset.order_items}
    reach = transitive_parents(dataset)

    produced_by = {(item, facility) for facility, item in produces}
    has_constituent = {(parent, child) for child, parent in used_in}
    placed_by = {(order, customer) for customer, order in places}
    used_in_trans = set(used_in)
    for start, ends in reach.items():
        for end in ends:
            used_in_trans.add((start, end))

    production_assoc: set[tuple[str, str]] = set()
    facility_supplier = {facility: supplier for supplier, facility in operates}
    for facility, item in produces:
        supplier = facility_supplier.get(facility)
        if supplier is not None:
            production_assoc.add((supplier, item))

    order_exposure: set[tuple[str, str]] = set()
    produced_by_facility: dict[str, set[str]] = defaultdict(set)
    for facility, item in produces:
        produced_by_facility[facility].add(item)
    orders_for_item: dict[str, set[str]] = defaultdict(set)
    for item, order in required_by:
        orders_for_item[item].add(order)

    for incident, facility in affects:
        exposed_items: set[str] = set()
        for item in produced_by_facility.get(facility, ()):
            exposed_items.add(item)
            exposed_items.update(reach.get(item, ()))
        for item in exposed_items:
            for order in orders_for_item.get(item, ()):
                order_exposure.add((incident, order))

    order_customer = {row.id: row.customer_id for row in dataset.orders}
    customer_exposure = {
        (incident, order_customer[order])
        for incident, order in order_exposure
        if order in order_customer
    }

    organizations = {("supplier", row.id) for row in dataset.suppliers} | {
        ("customer", row.id) for row in dataset.customers
    }

    return {
        "Organization": organizations,  # type: ignore[dict-item]
        "producedBy": produced_by,
        "hasConstituent": has_constituent,
        "placedBy": placed_by,
        "usedInTransitively": used_in_trans,
        "hasProductionAssociation": production_assoc,
        "structurallyExposesOrder": order_exposure,
        "structurallyExposesCustomer": customer_exposure,
    }


def expected_inferred_triples(
    dataset: Dataset,
    *,
    world_id: str,
    explicit_triples: set[tuple] | None = None,
) -> dict[str, set[tuple]]:
    relations = expected_relations(dataset)
    explicit = explicit_triples or set()
    families: dict[str, set[tuple]] = {name: set() for name in relations}

    for kind, canonical_id in relations["Organization"]:
        iri = individual_iri(world_id, kind, canonical_id)
        triple = (iri, RDF.type, SC.Organization)
        if triple not in explicit:
            families["Organization"].add(triple)

    mapping = {
        "producedBy": (SC.producedBy, "item", "facility"),
        "hasConstituent": (SC.hasConstituent, "item", "item"),
        "placedBy": (SC.placedBy, "order", "customer"),
        "usedInTransitively": (SC.usedInTransitively, "item", "item"),
        "hasProductionAssociation": (SC.hasProductionAssociation, "supplier", "item"),
        "structurallyExposesOrder": (SC.structurallyExposesOrder, "incident", "order"),
        "structurallyExposesCustomer": (
            SC.structurallyExposesCustomer,
            "incident",
            "customer",
        ),
    }
    for family, (predicate, subj_type, obj_type) in mapping.items():
        for subj_id, obj_id in relations[family]:
            triple = (
                individual_iri(world_id, subj_type, subj_id),
                predicate,
                individual_iri(world_id, obj_type, obj_id),
            )
            if triple not in explicit:
                families[family].add(triple)
    return families


def classify_projected_triple(triple: tuple) -> str:
    subject, predicate, obj = triple
    if predicate == RDF.type and obj == SC.Organization:
        return "Organization"
    mapping = {
        SC.producedBy: "producedBy",
        SC.hasConstituent: "hasConstituent",
        SC.placedBy: "placedBy",
        SC.usedInTransitively: "usedInTransitively",
        SC.hasProductionAssociation: "hasProductionAssociation",
        SC.structurallyExposesOrder: "structurallyExposesOrder",
        SC.structurallyExposesCustomer: "structurallyExposesCustomer",
    }
    if predicate in mapping:
        return mapping[predicate]
    if predicate == RDF.type:
        return f"unexpected_type:{obj}"
    return f"unexpected_predicate:{predicate}"


def snapshot_to_dataset_like(snapshot: CanonicalSnapshot) -> dict[str, Any]:
    return {
        "world_id": snapshot.world_id,
        "entities": len(snapshot.entities),
        "relationships": len(snapshot.relationships),
    }
