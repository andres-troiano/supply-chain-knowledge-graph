"""Deterministic mapping from a canonical snapshot to accepted RDF."""

from __future__ import annotations

from dataclasses import dataclass

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.literals import (
    map_date,
    map_integer,
    map_quantity,
    map_string,
)
from supply_chain_kg.ontology.export.snapshot import (
    ENTITY_LABELS,
    ENTITY_TYPE_TOKENS,
    NODE_PROPERTIES,
    RELATION_ENDPOINTS,
    RELATION_TYPES,
    CanonicalRelationship,
    CanonicalSnapshot,
)
from supply_chain_kg.ontology.graphs import bind_common_prefixes
from supply_chain_kg.ontology.iri import individual_iri, relationship_iri
from supply_chain_kg.ontology.namespaces import SC

LABEL_TO_CLASS = {
    "Supplier": SC.Supplier,
    "Facility": SC.Facility,
    "Item": SC.Item,
    "Customer": SC.Customer,
    "Order": SC.Order,
    "Incident": SC.Incident,
}

PREDICATE_TO_RDF = {
    "OPERATES": SC.operates,
    "PRODUCES": SC.produces,
    "USED_IN": SC.usedIn,
    "REQUIRED_BY": SC.requiredBy,
    "PLACES": SC.places,
    "AFFECTS": SC.affects,
}

PREDICATE_TO_IRI_TOKEN = {
    "OPERATES": "operates",
    "PRODUCES": "produces",
    "USED_IN": "used_in",
    "REQUIRED_BY": "required_by",
    "PLACES": "places",
    "AFFECTS": "affects",
}

PREDICATE_TO_RELATION_CLASS = {
    "OPERATES": SC.OperatesRelation,
    "PRODUCES": SC.ProductionRelation,
    "USED_IN": SC.BOMRelation,
    "REQUIRED_BY": SC.OrderLineRelation,
    "PLACES": SC.PlacesRelation,
    "AFFECTS": SC.AffectsRelation,
}

PREDICATE_TO_ENDPOINT_PROPERTIES = {
    "OPERATES": (SC.operatesSupplier, SC.operatedFacility),
    "PRODUCES": (SC.productionFacility, SC.producedItem),
    "USED_IN": (SC.constituent, SC.parentItem),
    "REQUIRED_BY": (SC.orderedItem, SC.orderingOrder),
    "PLACES": (SC.placingCustomer, SC.placedOrder),
    "AFFECTS": (SC.affectingIncident, SC.affectedFacility),
}

DERIVED_PREDICATES = frozenset(
    {
        SC.producedBy,
        SC.hasConstituent,
        SC.placedBy,
        SC.usedInTransitively,
        SC.hasProductionAssociation,
        SC.structurallyExposesOrder,
        SC.structurallyExposesCustomer,
        SC.Organization,
    }
)


@dataclass(frozen=True)
class MappingResult:
    graph: Graph
    entity_iris: dict[tuple[str, str], URIRef]
    relationship_iris: dict[tuple[str, str, str, str, str], URIRef]


def _entity_key(label: str, canonical_id: str) -> tuple[str, str]:
    return (label, canonical_id)


def _rel_key(rel: CanonicalRelationship) -> tuple[str, str, str, str, str]:
    return (
        rel.predicate,
        rel.subject_label,
        rel.subject_id,
        rel.object_label,
        rel.object_id,
    )


def map_snapshot(snapshot: CanonicalSnapshot) -> MappingResult:
    """Map a canonical snapshot to accepted RDF.

    Direct domain triples and qualified relationship resources are generated
    from the same snapshot records. Derived ontology predicates are not
    exported as explicit accepted facts.
    """
    issues: list[str] = []
    graph = bind_common_prefixes(Graph())
    entity_iris: dict[tuple[str, str], URIRef] = {}
    seen_ids: dict[str, set[str]] = {label: set() for label in ENTITY_LABELS}

    for entity in snapshot.entities:
        if entity.label not in LABEL_TO_CLASS:
            issues.append(f"unsupported entity label {entity.label!r}")
            continue
        if entity.canonical_id in seen_ids[entity.label]:
            issues.append(
                f"duplicate {entity.label} identity {entity.canonical_id!r}"
            )
            continue
        seen_ids[entity.label].add(entity.canonical_id)
        try:
            iri = individual_iri(
                snapshot.world_id,
                ENTITY_TYPE_TOKENS[entity.label],
                entity.canonical_id,
            )
        except Exception as exc:  # noqa: BLE001
            issues.append(f"malformed {entity.label} identity {entity.canonical_id!r}: {exc}")
            continue
        if iri in entity_iris.values():
            issues.append(f"IRI collision for {entity.label} {entity.canonical_id}")
            continue
        entity_iris[_entity_key(entity.label, entity.canonical_id)] = iri
        graph.add((iri, RDF.type, LABEL_TO_CLASS[entity.label]))
        unexpected = set(entity.attributes) - NODE_PROPERTIES[entity.label]
        if unexpected:
            issues.append(
                f"{entity.label} {entity.canonical_id} unexpected attributes {sorted(unexpected)}"
            )
            continue
        try:
            _add_entity_attributes(graph, iri, entity.label, entity.attributes)
        except ExportError as exc:
            issues.extend(exc.issues)

    relationship_iris: dict[tuple[str, str, str, str, str], URIRef] = {}
    seen_rels: set[tuple[str, str, str, str, str]] = set()
    seen_rel_iris: set[URIRef] = set()

    for rel in snapshot.relationships:
        key = _rel_key(rel)
        if rel.predicate not in RELATION_TYPES:
            issues.append(f"unsupported relationship predicate {rel.predicate!r}")
            continue
        expected = RELATION_ENDPOINTS[rel.predicate]
        if (rel.subject_label, rel.object_label) != expected:
            issues.append(
                f"invalid endpoints for {rel.predicate}: "
                f"{rel.subject_label}->{rel.object_label}"
            )
            continue
        if key in seen_rels:
            issues.append(
                f"duplicate {rel.predicate} relationship "
                f"{rel.subject_id}->{rel.object_id}"
            )
            continue
        seen_rels.add(key)
        subj = entity_iris.get(_entity_key(rel.subject_label, rel.subject_id))
        obj = entity_iris.get(_entity_key(rel.object_label, rel.object_id))
        if subj is None or obj is None:
            issues.append(
                f"{rel.predicate} endpoints missing from snapshot: "
                f"{rel.subject_id}->{rel.object_id}"
            )
            continue
        try:
            rel_iri = relationship_iri(
                snapshot.world_id,
                PREDICATE_TO_IRI_TOKEN[rel.predicate],
                ENTITY_TYPE_TOKENS[rel.subject_label],
                rel.subject_id,
                ENTITY_TYPE_TOKENS[rel.object_label],
                rel.object_id,
            )
        except Exception as exc:  # noqa: BLE001
            issues.append(f"malformed relationship identity {key}: {exc}")
            continue
        if rel_iri in seen_rel_iris:
            issues.append(f"relationship IRI collision for {key}")
            continue
        seen_rel_iris.add(rel_iri)
        relationship_iris[key] = rel_iri
        graph.add((subj, PREDICATE_TO_RDF[rel.predicate], obj))
        graph.add((rel_iri, RDF.type, PREDICATE_TO_RELATION_CLASS[rel.predicate]))
        graph.add((rel_iri, RDF.type, SC.AcceptedRelation))
        subj_prop, obj_prop = PREDICATE_TO_ENDPOINT_PROPERTIES[rel.predicate]
        graph.add((rel_iri, subj_prop, subj))
        graph.add((rel_iri, obj_prop, obj))
        if rel.fact_id:
            try:
                graph.add((rel_iri, SC.canonicalFactId, map_string(rel.fact_id, field="fact_id")))
            except ExportError as exc:
                issues.extend(exc.issues)
        try:
            _add_relationship_attributes(graph, rel_iri, rel)
        except ExportError as exc:
            issues.extend(exc.issues)

    for predicate in DERIVED_PREDICATES:
        if predicate == SC.Organization:
            if any(obj == SC.Organization for obj in graph.objects(None, RDF.type)):
                issues.append("explicit Organization membership was exported")
        elif (None, predicate, None) in graph:
            issues.append(f"derived predicate exported: {predicate}")

    if issues:
        raise ExportError(
            "RDF mapping failed with unresolved fidelity errors",
            issues=issues,
        )
    return MappingResult(
        graph=graph,
        entity_iris=entity_iris,
        relationship_iris=relationship_iris,
    )


def _add_entity_attributes(graph: Graph, iri: URIRef, label: str, attrs: dict) -> None:
    graph.add((iri, SC.canonicalId, map_string(attrs["id"], field=f"{label}.id")))
    if label in {"Supplier", "Facility", "Item", "Customer"}:
        graph.add((iri, SC.name, map_string(attrs["name"], field=f"{label}.name")))
    if label == "Facility":
        graph.add((iri, SC.country, map_string(attrs["country"], field="Facility.country")))
        graph.add((iri, SC.city, map_string(attrs["city"], field="Facility.city")))
    if label == "Item":
        graph.add((iri, SC.category, map_string(attrs["category"], field="Item.category")))
    if label == "Order":
        graph.add(
            (iri, SC.orderStatus, map_string(attrs["status"], field="Order.status"))
        )
        graph.add((iri, SC.dueDate, map_date(attrs["due_date"], field="Order.due_date")))
    if label == "Incident":
        if "type" in attrs and attrs["type"] is not None:
            graph.add(
                (
                    iri,
                    SC.incidentType,
                    map_string(attrs["type"], field="Incident.type"),
                )
            )
        if "status" in attrs and attrs["status"] is not None:
            graph.add(
                (
                    iri,
                    SC.incidentStatus,
                    map_string(attrs["status"], field="Incident.status"),
                )
            )
        if "start_date" in attrs and attrs["start_date"] is not None:
            graph.add(
                (
                    iri,
                    SC.startDate,
                    map_date(attrs["start_date"], field="Incident.start_date"),
                )
            )
        if "description" in attrs and attrs["description"] is not None:
            graph.add(
                (
                    iri,
                    SC.description,
                    map_string(attrs["description"], field="Incident.description"),
                )
            )


def _add_relationship_attributes(
    graph: Graph, rel_iri: URIRef, rel: CanonicalRelationship
) -> None:
    if rel.predicate == "PRODUCES":
        if "lead_time_days" in rel.attributes and rel.attributes["lead_time_days"] is not None:
            graph.add(
                (
                    rel_iri,
                    SC.leadTimeDays,
                    map_integer(
                        rel.attributes["lead_time_days"], field="PRODUCES.lead_time_days"
                    ),
                )
            )
        unexpected = set(rel.attributes) - {"lead_time_days"}
        if unexpected:
            raise ExportError(
                f"unexpected PRODUCES attributes: {sorted(unexpected)}"
            )
        return
    if rel.predicate in {"USED_IN", "REQUIRED_BY"}:
        if "quantity" not in rel.attributes or rel.attributes["quantity"] is None:
            raise ExportError(f"{rel.predicate} is missing required quantity")
        graph.add(
            (
                rel_iri,
                SC.quantity,
                map_quantity(rel.attributes["quantity"], field=f"{rel.predicate}.quantity"),
            )
        )
        unexpected = set(rel.attributes) - {"quantity"}
        if unexpected:
            raise ExportError(
                f"unexpected {rel.predicate} attributes: {sorted(unexpected)}"
            )
        return
    if rel.attributes:
        raise ExportError(
            f"unexpected {rel.predicate} attributes: {sorted(rel.attributes)}"
        )
