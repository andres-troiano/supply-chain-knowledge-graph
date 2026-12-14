"""Deterministic SHACL validation evaluation."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import statistics
import time
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, XSD

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.database import neo4j_session
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg.models import (
    Dataset,
    IncidentRecord,
    ItemRecord,
    OrderRecord,
    ProducesRecord,
    UsedInRecord,
)
from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.snapshot import snapshot_from_dataset
from supply_chain_kg.ontology.iri import individual_iri, relationship_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.validation import (
    SHAPES_VERSION,
    ValidationProfile,
    load_shapes,
    validate_graph,
    validate_shapes_syntax,
)
from supply_chain_kg.ontology.validation.shapes import shapes_path
from supply_chain_kg.safety import (
    assert_approved_test_settings,
    assert_docker_test_identity,
    clear_test_graph,
)
from supply_chain_kg.validation import validate_dataset

OUT_DIR = REPO_ROOT / "artifacts" / "m7_4"
APPROVED_DIGESTS = {
    "m1": "1d9ff245b8170216cbc9666259a0701e69036666312780f39b74e106e62ddc81",
    "m5-development": "7b25f01a97d8120be8c1c2ce60410d02c7c15a23f7ce59fc6b4b20ee8231cfb4",
}
WORLD_DATA = {
    "m1": REPO_ROOT / "data" / "synthetic",
    "m5-development": REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph",
}
TEST_SETTINGS = Settings(
    neo4j_uri="bolt://127.0.0.1:7688",
    neo4j_user="neo4j",
    neo4j_password="changeme-test-password",
    neo4j_database="neo4j",
)
TIMEOUT_S = 180.0


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def shapes_digest() -> str:
    hasher = hashlib.sha256()
    for name in ("shared.ttl", "canonical_export.ttl", "semantic.ttl"):
        hasher.update(shapes_path(name).read_bytes())
    return hasher.hexdigest()


def tiny_graph() -> Graph:
    graph = Graph()
    graph.parse(REPO_ROOT / "tests" / "fixtures" / "ontology" / "export" / "tiny_accepted.ttl", format="turtle")
    return graph


def iri(entity_type: str, canonical_id: str, world: str = "fixture-tiny") -> URIRef:
    return individual_iri(world, entity_type, canonical_id)


def clone(graph: Graph) -> Graph:
    copied = Graph()
    for triple in graph:
        copied.add(triple)
    return copied


def case_manifest() -> list[dict[str, Any]]:
    """Independently specified cases. Expected outcomes are not produced by validators."""
    return [
        {"case_id": "POS-COMPLETE", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Complete valid canonical export."},
        {"case_id": "POS-INCIDENT-NO-TYPE", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Missing optional incident type is valid."},
        {"case_id": "POS-INCIDENT-NO-STATUS", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Missing optional incident status is valid."},
        {"case_id": "POS-INCIDENT-NO-START", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Missing optional incident start date is valid."},
        {"case_id": "POS-LEAD-UNKNOWN", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Unknown lead time remains valid."},
        {"case_id": "POS-LEAD-ZERO", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Known zero lead time remains valid."},
        {"case_id": "POS-FRACTIONAL-QTY", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Positive fractional quantity is valid."},
        {"case_id": "POS-MULTI-PRODUCER", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Multiple producers are valid."},
        {"case_id": "POS-NO-PRODUCER", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "An item with no known producer is valid."},
        {"case_id": "POS-BRANCHING-BOM", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "A branching DAG is valid."},
        {"case_id": "POS-CROSS-TYPE-ID", "family": "positive", "expected_conforms": True, "procedural": "applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "The same identifier string may occur on different canonical types."},
        {"case_id": "POS-SUPPLIER-CUSTOMER", "family": "positive", "profile": "semantic", "expected_conforms": True, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": [], "rationale": "Semantic validation may accept co-membership in Supplier and Customer. The canonical Dataset model does not represent that dual typing."},
        {"case_id": "NEG-MIXED-WORLD", "family": "identity", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["ID-SINGLE-WORLD"], "rationale": "Accepted validation graphs are single-world scoped. The same identifier in another world is not itself a uniqueness violation."},
        {"case_id": "NEG-ORG-FACILITY", "family": "logical", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["LOGIC-ORG-FACILITY-DISJOINT"], "rationale": "Facility and Organization co-membership is incompatible with the represented disjointness constraint."},
        {"case_id": "NEG-ORDER-STATUS-MISSING", "family": "required_attributes", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["ENT-ORDER-STATUS"], "rationale": "Order status is required."},
        {"case_id": "NEG-ORDER-STATUS-CONFLICT", "family": "cardinality", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["ENT-ORDER-STATUS"], "rationale": "Two status values are not representable as one Pydantic scalar."},
        {"case_id": "NEG-CATEGORY-VOCAB", "family": "vocabulary", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["VOCAB-ITEM-CATEGORY"], "rationale": "Unsupported item category."},
        {"case_id": "NEG-QUANTITY-DATATYPE", "family": "datatype", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["NUM-BOM-QUANTITY"], "rationale": "Quantity datatype is an RDF representation constraint."},
        {"case_id": "NEG-QUANTITY-ZERO", "family": "numeric", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["NUM-BOM-QUANTITY"], "rationale": "BOM quantity must be positive."},
        {"case_id": "NEG-QUANTITY-NEGATIVE", "family": "numeric", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["NUM-BOM-QUANTITY"], "rationale": "Negative quantity is invalid."},
        {"case_id": "NEG-LEAD-NEGATIVE", "family": "numeric", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["NUM-LEAD-TIME"], "rationale": "Negative lead time is invalid."},
        {"case_id": "NEG-QUANTITY-NONFINITE", "family": "numeric", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["NUM-QUANTITY-FINITE"], "rationale": "Non-finite quantity is invalid. Procedural finite enforcement is audited separately."},
        {"case_id": "NEG-QUANTITY-MALFORMED", "family": "numeric", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["NUM-BOM-QUANTITY"], "rationale": "Malformed numeric lexical form is RDF-specific."},
        {"case_id": "NEG-DATE-INVALID", "family": "date", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["ENT-ORDER-DUE-DATE"], "rationale": "Invalid calendar date."},
        {"case_id": "NEG-PRODUCES-SUBJECT-TYPE", "family": "endpoint", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["TYPE-PRODUCES-SUBJECT"], "rationale": "Item used as produces subject."},
        {"case_id": "NEG-MISSING-ENDPOINT-TYPE", "family": "endpoint", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["TYPE-PRODUCES-SUBJECT"], "rationale": "Untyped produces subject."},
        {"case_id": "NEG-DANGLING-ENDPOINT", "family": "referential", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["TYPE-PRODUCES-OBJECT"], "rationale": "Relationship object is not a represented Item."},
        {"case_id": "NEG-DUPLICATE-ID", "family": "identity", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["ID-SCOPED-UNIQUENESS"], "rationale": "Duplicate Item identifier in one world."},
        {"case_id": "NEG-SECOND-OPERATOR", "family": "ownership", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["CARD-FACILITY-OPERATOR"], "rationale": "Dataset model stores one supplier_id; a second OPERATES edge is a graph-level mutation."},
        {"case_id": "NEG-SECOND-CUSTOMER", "family": "ownership", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["CARD-ORDER-CUSTOMER"], "rationale": "A second places edge is a graph-level mutation."},
        {"case_id": "NEG-ORDER-NO-ITEMS", "family": "completeness", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["CARD-ORDER-ITEMS"], "rationale": "Order must have at least one required item."},
        {"case_id": "NEG-INCIDENT-NO-FACILITY", "family": "completeness", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["CARD-INCIDENT-FACILITIES"], "rationale": "Incident must affect at least one facility."},
        {"case_id": "NEG-BOM-SELF-LOOP", "family": "bom", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["BOM-ACYCLIC"], "rationale": "Self-referential BOM edge."},
        {"case_id": "NEG-BOM-CYCLE", "family": "bom", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["BOM-ACYCLIC"], "rationale": "Two-node BOM cycle."},
        {"case_id": "NEG-QUAL-MISSING-RESOURCE", "family": "qualified", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["QUAL-CORRESPONDENCE"], "rationale": "Direct triple without qualified resource."},
        {"case_id": "NEG-QUAL-MISSING-DIRECT", "family": "qualified", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["QUAL-CORRESPONDENCE"], "rationale": "Qualified resource without direct triple."},
        {"case_id": "NEG-QUAL-ENDPOINT", "family": "qualified", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["QUAL-CORRESPONDENCE"], "rationale": "Qualified endpoint disagrees with direct triple."},
        {"case_id": "NEG-QUAL-QUANTITY-MISSING", "family": "qualified", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["NUM-BOM-QUANTITY"], "rationale": "BOM quantity is required on the qualified resource."},
        {"case_id": "NEG-QUAL-DUPLICATE", "family": "qualified", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["QUAL-CORRESPONDENCE"], "rationale": "Duplicate qualified resources for one relationship."},
        {"case_id": "NEG-LEAD-ON-FACILITY", "family": "attribute_placement", "expected_conforms": False, "procedural": "not_applicable", "shacl": "applicable", "expected_constraints": ["QUAL-ATTRIBUTE-PLACEMENT"], "rationale": "Lead time is not a Facility attribute."},
        {"case_id": "NEG-LONGER-CYCLE", "family": "bom", "expected_conforms": False, "procedural": "applicable", "shacl": "applicable", "expected_constraints": ["BOM-ACYCLIC"], "rationale": "Longer cycle including a disconnected cyclic component check uses the same constraint."},
    ]


def build_case_graph(case_id: str) -> Graph:
    graph = tiny_graph()
    order = iri("order", "ORD-A")
    item_a = iri("item", "ITM-A")
    item_b = iri("item", "ITM-B")
    facility = iri("facility", "FAC-A")
    incident = iri("incident", "INC-A")
    bom = relationship_iri("fixture-tiny", "used_in", "item", "ITM-A", "item", "ITM-B")
    production = relationship_iri("fixture-tiny", "produces", "facility", "FAC-A", "item", "ITM-A")

    if case_id == "POS-COMPLETE":
        return graph
    if case_id == "POS-INCIDENT-NO-TYPE":
        graph.remove((incident, SC.incidentType, None))
        return graph
    if case_id == "POS-INCIDENT-NO-STATUS":
        graph.remove((incident, SC.incidentStatus, None))
        return graph
    if case_id == "POS-INCIDENT-NO-START":
        graph.remove((incident, SC.startDate, None))
        return graph
    if case_id == "POS-LEAD-UNKNOWN":
        graph.remove((production, SC.leadTimeDays, None))
        return graph
    if case_id == "POS-LEAD-ZERO":
        return graph
    if case_id == "POS-FRACTIONAL-QTY":
        graph.set((bom, SC.quantity, Literal(1.5, datatype=XSD.double)))
        return graph
    if case_id == "POS-MULTI-PRODUCER":
        other = iri("facility", "FAC-B")
        supplier = iri("supplier", "SUP-A")
        graph.add((other, RDF.type, SC.Facility))
        graph.add((other, SC.canonicalId, Literal("FAC-B", datatype=XSD.string)))
        graph.add((other, SC.name, Literal("Plant B", datatype=XSD.string)))
        graph.add((other, SC.country, Literal("DE", datatype=XSD.string)))
        graph.add((other, SC.city, Literal("Hamburg", datatype=XSD.string)))
        graph.add((supplier, SC.operates, other))
        graph.add((other, SC.produces, item_a))
        operates = relationship_iri("fixture-tiny", "operates", "supplier", "SUP-A", "facility", "FAC-B")
        graph.add((operates, RDF.type, SC.AcceptedRelation))
        graph.add((operates, RDF.type, SC.OperatesRelation))
        graph.add((operates, SC.operatesSupplier, supplier))
        graph.add((operates, SC.operatedFacility, other))
        produces = relationship_iri("fixture-tiny", "produces", "facility", "FAC-B", "item", "ITM-A")
        graph.add((produces, RDF.type, SC.AcceptedRelation))
        graph.add((produces, RDF.type, SC.ProductionRelation))
        graph.add((produces, SC.productionFacility, other))
        graph.add((produces, SC.producedItem, item_a))
        return graph
    if case_id == "POS-NO-PRODUCER":
        extra = iri("item", "ITM-NONE")
        graph.add((extra, RDF.type, SC.Item))
        graph.add((extra, SC.canonicalId, Literal("ITM-NONE", datatype=XSD.string)))
        graph.add((extra, SC.name, Literal("Unused", datatype=XSD.string)))
        graph.add((extra, SC.category, Literal("component", datatype=XSD.string)))
        return graph
    if case_id == "POS-BRANCHING-BOM":
        extra = iri("item", "ITM-C")
        graph.add((extra, RDF.type, SC.Item))
        graph.add((extra, SC.canonicalId, Literal("ITM-C", datatype=XSD.string)))
        graph.add((extra, SC.name, Literal("Branch", datatype=XSD.string)))
        graph.add((extra, SC.category, Literal("component", datatype=XSD.string)))
        graph.add((item_a, SC.usedIn, extra))
        rel = relationship_iri("fixture-tiny", "used_in", "item", "ITM-A", "item", "ITM-C")
        graph.add((rel, RDF.type, SC.BOMRelation))
        graph.add((rel, RDF.type, SC.AcceptedRelation))
        graph.add((rel, SC.constituent, item_a))
        graph.add((rel, SC.parentItem, extra))
        graph.add((rel, SC.quantity, Literal(2.0, datatype=XSD.double)))
        return graph
    if case_id == "POS-CROSS-TYPE-ID":
        collision = iri("facility", "ITM-A")
        supplier = iri("supplier", "SUP-A")
        graph.add((collision, RDF.type, SC.Facility))
        graph.add((collision, SC.canonicalId, Literal("ITM-A", datatype=XSD.string)))
        graph.add((collision, SC.name, Literal("Shared identifier facility", datatype=XSD.string)))
        graph.add((collision, SC.country, Literal("DE", datatype=XSD.string)))
        graph.add((collision, SC.city, Literal("Bonn", datatype=XSD.string)))
        graph.add((supplier, SC.operates, collision))
        operates = relationship_iri("fixture-tiny", "operates", "supplier", "SUP-A", "facility", "ITM-A")
        graph.add((operates, RDF.type, SC.AcceptedRelation))
        graph.add((operates, RDF.type, SC.OperatesRelation))
        graph.add((operates, SC.operatesSupplier, supplier))
        graph.add((operates, SC.operatedFacility, collision))
        return graph
    if case_id == "POS-SUPPLIER-CUSTOMER":
        graph.add((iri("supplier", "SUP-A"), RDF.type, SC.Customer))
        return graph
    if case_id == "NEG-MIXED-WORLD":
        foreign = individual_iri("other-world", "item", "ITM-A")
        graph.add((foreign, RDF.type, SC.Item))
        graph.add((foreign, SC.canonicalId, Literal("ITM-A", datatype=XSD.string)))
        graph.add((foreign, SC.name, Literal("Other world", datatype=XSD.string)))
        graph.add((foreign, SC.category, Literal("component", datatype=XSD.string)))
        return graph
    if case_id == "NEG-ORG-FACILITY":
        graph.add((facility, RDF.type, SC.Organization))
        return graph
    if case_id == "NEG-ORDER-STATUS-MISSING":
        graph.remove((order, SC.orderStatus, None))
        return graph
    if case_id == "NEG-ORDER-STATUS-CONFLICT":
        graph.add((order, SC.orderStatus, Literal("completed", datatype=XSD.string)))
        return graph
    if case_id == "NEG-CATEGORY-VOCAB":
        graph.set((item_a, SC.category, Literal("widget", datatype=XSD.string)))
        return graph
    if case_id == "NEG-QUANTITY-DATATYPE":
        graph.set((bom, SC.quantity, Literal("4", datatype=XSD.string)))
        return graph
    if case_id == "NEG-QUANTITY-ZERO":
        graph.set((bom, SC.quantity, Literal(0.0, datatype=XSD.double)))
        return graph
    if case_id == "NEG-QUANTITY-NEGATIVE":
        graph.set((bom, SC.quantity, Literal(-1.0, datatype=XSD.double)))
        return graph
    if case_id == "NEG-LEAD-NEGATIVE":
        graph.set((production, SC.leadTimeDays, Literal(-1, datatype=XSD.integer)))
        return graph
    if case_id == "NEG-QUANTITY-NONFINITE":
        graph.set((bom, SC.quantity, Literal(float("inf"), datatype=XSD.double)))
        return graph
    if case_id == "NEG-QUANTITY-MALFORMED":
        graph.set((bom, SC.quantity, Literal("abc", datatype=XSD.double)))
        return graph
    if case_id == "NEG-DATE-INVALID":
        graph.set((order, SC.dueDate, Literal("2026-13-40", datatype=XSD.date)))
        return graph
    if case_id == "NEG-PRODUCES-SUBJECT-TYPE":
        graph.remove((facility, SC.produces, item_a))
        graph.add((item_b, SC.produces, item_a))
        return graph
    if case_id == "NEG-MISSING-ENDPOINT-TYPE":
        graph.remove((facility, RDF.type, SC.Facility))
        return graph
    if case_id == "NEG-DANGLING-ENDPOINT":
        dangling = iri("item", "ITM-MISSING")
        graph.add((facility, SC.produces, dangling))
        return graph
    if case_id == "NEG-DUPLICATE-ID":
        duplicate = URIRef("https://supply-chain-kg.invalid/world/fixture-tiny/item/ITM-A-DUP")
        graph.add((duplicate, RDF.type, SC.Item))
        graph.add((duplicate, SC.canonicalId, Literal("ITM-A", datatype=XSD.string)))
        graph.add((duplicate, SC.name, Literal("Duplicate", datatype=XSD.string)))
        graph.add((duplicate, SC.category, Literal("component", datatype=XSD.string)))
        return graph
    if case_id == "NEG-SECOND-OPERATOR":
        supplier = iri("supplier", "SUP-B")
        graph.add((supplier, RDF.type, SC.Supplier))
        graph.add((supplier, SC.canonicalId, Literal("SUP-B", datatype=XSD.string)))
        graph.add((supplier, SC.name, Literal("Other", datatype=XSD.string)))
        graph.add((supplier, SC.operates, facility))
        return graph
    if case_id == "NEG-SECOND-CUSTOMER":
        customer = iri("customer", "CUS-B")
        graph.add((customer, RDF.type, SC.Customer))
        graph.add((customer, SC.canonicalId, Literal("CUS-B", datatype=XSD.string)))
        graph.add((customer, SC.name, Literal("Other buyer", datatype=XSD.string)))
        graph.add((customer, SC.places, order))
        return graph
    if case_id == "NEG-ORDER-NO-ITEMS":
        graph.remove((item_b, SC.requiredBy, order))
        return graph
    if case_id == "NEG-INCIDENT-NO-FACILITY":
        graph.remove((incident, SC.affects, facility))
        return graph
    if case_id == "NEG-BOM-SELF-LOOP":
        graph.add((item_a, SC.usedIn, item_a))
        return graph
    if case_id == "NEG-BOM-CYCLE":
        graph.add((item_b, SC.usedIn, item_a))
        return graph
    if case_id == "NEG-QUAL-MISSING-RESOURCE":
        for triple in list(graph.triples((production, None, None))):
            graph.remove(triple)
        return graph
    if case_id == "NEG-QUAL-MISSING-DIRECT":
        graph.remove((facility, SC.produces, item_a))
        return graph
    if case_id == "NEG-QUAL-ENDPOINT":
        graph.set((production, SC.producedItem, item_b))
        return graph
    if case_id == "NEG-QUAL-QUANTITY-MISSING":
        graph.remove((bom, SC.quantity, None))
        return graph
    if case_id == "NEG-QUAL-DUPLICATE":
        duplicate = URIRef(str(production) + "/dup")
        for triple in graph.triples((production, None, None)):
            graph.add((duplicate, triple[1], triple[2]))
        return graph
    if case_id == "NEG-LEAD-ON-FACILITY":
        graph.add((facility, SC.leadTimeDays, Literal(3, datatype=XSD.integer)))
        return graph
    if case_id == "NEG-LONGER-CYCLE":
        extra = iri("item", "ITM-C")
        graph.add((extra, RDF.type, SC.Item))
        graph.add((extra, SC.canonicalId, Literal("ITM-C", datatype=XSD.string)))
        graph.add((extra, SC.name, Literal("Cycle", datatype=XSD.string)))
        graph.add((extra, SC.category, Literal("component", datatype=XSD.string)))
        graph.add((item_b, SC.usedIn, extra))
        graph.add((extra, SC.usedIn, item_a))
        return graph
    raise KeyError(case_id)


def procedural_outcome(case_id: str) -> dict[str, Any]:
    """Run existing procedural validation only when a Dataset counterpart exists."""
    try:
        if case_id.startswith("POS-") or case_id in {
            "NEG-ORDER-STATUS-MISSING",
            "NEG-CATEGORY-VOCAB",
            "NEG-QUANTITY-ZERO",
            "NEG-QUANTITY-NEGATIVE",
            "NEG-LEAD-NEGATIVE",
            "NEG-QUANTITY-NONFINITE",
            "NEG-DATE-INVALID",
            "NEG-DANGLING-ENDPOINT",
            "NEG-DUPLICATE-ID",
            "NEG-ORDER-NO-ITEMS",
            "NEG-INCIDENT-NO-FACILITY",
            "NEG-BOM-SELF-LOOP",
            "NEG-BOM-CYCLE",
            "NEG-LONGER-CYCLE",
            "NEG-QUAL-QUANTITY-MISSING",
        }:
            dataset = _procedural_dataset(case_id)
            result = validate_dataset(dataset)
            return {
                "applicable": True,
                "stage": "dataset_validation" if result.ok else "dataset_validation",
                "conforms": result.ok,
                "codes": sorted({issue.code for issue in result.errors}),
            }
    except ValidationError as exc:
        return {
            "applicable": True,
            "stage": "model_construction",
            "conforms": False,
            "codes": ["model_validation"],
            "error": str(exc),
        }
    return {"applicable": False, "stage": None, "conforms": None, "codes": []}


def _base_dataset() -> Dataset:
    from supply_chain_kg.models import (
        CustomerRecord,
        FacilityRecord,
        IncidentFacilityRecord,
        OrderItemRecord,
        SupplierRecord,
    )
    from supply_chain_kg.models import ItemCategory, OrderStatus

    return Dataset(
        suppliers=[SupplierRecord(id="SUP-A", name="Northwind")],
        facilities=[
            FacilityRecord(id="FAC-A", name="Plant A", country="DE", city="Berlin", supplier_id="SUP-A")
        ],
        items=[
            ItemRecord(id="ITM-A", name="Sensor", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-B", name="Pump", category=ItemCategory.FINISHED_PRODUCT),
        ],
        customers=[CustomerRecord(id="CUS-A", name="Buyer")],
        orders=[
            OrderRecord(id="ORD-A", customer_id="CUS-A", status=OrderStatus.PENDING, due_date=date(2026, 4, 15))
        ],
        incidents=[IncidentRecord(id="INC-A", description="Line stoppage")],
        produces=[
            ProducesRecord(facility_id="FAC-A", item_id="ITM-A", lead_time_days=0),
            ProducesRecord(facility_id="FAC-A", item_id="ITM-B", lead_time_days=None),
        ],
        used_in=[UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=4.0)],
        order_items=[OrderItemRecord(order_id="ORD-A", item_id="ITM-B", quantity=2.0)],
        incident_facilities=[IncidentFacilityRecord(incident_id="INC-A", facility_id="FAC-A")],
    )


def _procedural_dataset(case_id: str) -> Dataset:
    dataset = _base_dataset()
    if case_id.startswith("POS-"):
        if case_id == "POS-NO-PRODUCER":
            dataset.items.append(ItemRecord(id="ITM-NONE", name="Unused", category=dataset.items[0].category))
        if case_id == "POS-BRANCHING-BOM":
            dataset.items.append(ItemRecord(id="ITM-C", name="Branch", category=dataset.items[0].category))
            dataset.used_in.append(UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-C", quantity=2.0))
        if case_id == "POS-MULTI-PRODUCER":
            from supply_chain_kg.models import FacilityRecord

            dataset.facilities.append(
                FacilityRecord(id="FAC-B", name="Plant B", country="DE", city="Hamburg", supplier_id="SUP-A")
            )
            dataset.produces.append(ProducesRecord(facility_id="FAC-B", item_id="ITM-A", lead_time_days=None))
        if case_id == "POS-CROSS-TYPE-ID":
            from supply_chain_kg.models import FacilityRecord

            dataset.facilities.append(
                FacilityRecord(id="ITM-A", name="Shared identifier facility", country="DE", city="Bonn", supplier_id="SUP-A")
            )
        return dataset
    if case_id == "NEG-ORDER-STATUS-MISSING":
        OrderRecord(id="ORD-A", customer_id="CUS-A", status=None, due_date=date(2026, 4, 15))  # type: ignore[arg-type]
    if case_id == "NEG-CATEGORY-VOCAB":
        ItemRecord(id="ITM-A", name="Sensor", category="widget")  # type: ignore[arg-type]
    if case_id == "NEG-QUANTITY-ZERO":
        UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=0)
    if case_id == "NEG-QUANTITY-NEGATIVE":
        UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=-1)
    if case_id == "NEG-LEAD-NEGATIVE":
        ProducesRecord(facility_id="FAC-A", item_id="ITM-A", lead_time_days=-1)
    if case_id == "NEG-QUANTITY-NONFINITE":
        UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=float("inf"))
    if case_id == "NEG-DATE-INVALID":
        OrderRecord(id="ORD-A", customer_id="CUS-A", status=dataset.orders[0].status, due_date="2026-13-40")  # type: ignore[arg-type]
    if case_id == "NEG-DANGLING-ENDPOINT":
        dataset.produces.append(ProducesRecord(facility_id="FAC-A", item_id="ITM-MISSING", lead_time_days=1))
    if case_id == "NEG-DUPLICATE-ID":
        dataset.items.append(ItemRecord(id="ITM-A", name="Duplicate", category=dataset.items[0].category))
    if case_id == "NEG-ORDER-NO-ITEMS":
        dataset.order_items = []
    if case_id == "NEG-INCIDENT-NO-FACILITY":
        dataset.incident_facilities = []
    if case_id == "NEG-BOM-SELF-LOOP":
        UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-A", quantity=1)
    if case_id == "NEG-BOM-CYCLE":
        dataset.used_in.append(UsedInRecord(constituent_item_id="ITM-B", parent_item_id="ITM-A", quantity=1))
    if case_id == "NEG-LONGER-CYCLE":
        dataset.items.append(ItemRecord(id="ITM-C", name="Cycle", category=dataset.items[0].category))
        dataset.used_in.append(UsedInRecord(constituent_item_id="ITM-B", parent_item_id="ITM-C", quantity=1))
        dataset.used_in.append(UsedInRecord(constituent_item_id="ITM-C", parent_item_id="ITM-A", quantity=1))
    if case_id == "NEG-QUAL-QUANTITY-MISSING":
        UsedInRecord(constituent_item_id="ITM-A", parent_item_id="ITM-B", quantity=None)  # type: ignore[arg-type]
    return dataset


def classification_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    applicable = [row for row in rows if row["shacl_applicable"]]
    tp = fp = tn = fn = errors = 0
    for row in applicable:
        if row["shacl_status"] not in {"conforming", "nonconforming"}:
            errors += 1
            continue
        expected_invalid = not row["expected_conforms"]
        observed_invalid = row["shacl_conforms"] is False
        if expected_invalid and observed_invalid:
            tp += 1
        elif expected_invalid and not observed_invalid:
            fn += 1
        elif not expected_invalid and observed_invalid:
            fp += 1
        else:
            tn += 1
    precision = None if tp + fp == 0 else tp / (tp + fp)
    recall = None if tp + fn == 0 else tp / (tp + fn)
    f1 = None if precision is None or recall is None or precision + recall == 0 else 2 * precision * recall / (precision + recall)
    specificity = None if tn + fp == 0 else tn / (tn + fp)
    return {
        "applicable": len(applicable),
        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,
        "execution_errors": errors,
        "not_applicable": len(rows) - len(applicable),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "specificity": specificity,
        "exact_case_agreement": fp == 0 and fn == 0 and errors == 0,
    }


def evaluate_benchmark() -> dict[str, Any]:
    manifest = case_manifest()
    _dump(OUT_DIR / "case_manifest.json", {"version": "1.0.0", "cases": manifest})
    rows = []
    discrepancies = []
    reports = {}
    for case in manifest:
        graph = build_case_graph(case["case_id"])
        before = set(graph)
        profile = ValidationProfile(case.get("profile", ValidationProfile.CANONICAL_EXPORT))
        outcome = validate_graph(graph, profile=profile)
        procedural = (
            procedural_outcome(case["case_id"])
            if case["procedural"] == "applicable"
            else {"applicable": False, "conforms": None, "codes": []}
        )
        observed_constraints = sorted(outcome.constraint_ids())
        expected = set(case["expected_constraints"])
        constraint_ok = expected.issubset(set(observed_constraints)) if not case["expected_conforms"] else outcome.conforms is True
        row = {
            "case_id": case["case_id"],
            "profile": profile.value,
            "expected_conforms": case["expected_conforms"],
            "shacl_applicable": case["shacl"] == "applicable",
            "shacl_status": outcome.status,
            "shacl_conforms": outcome.conforms,
            "observed_constraints": observed_constraints,
            "expected_constraints": case["expected_constraints"],
            "constraint_subset_match": constraint_ok,
            "procedural": procedural,
            "graph_unchanged": set(graph) == before,
        }
        rows.append(row)
        if outcome.conforms != case["expected_conforms"] or not constraint_ok:
            discrepancies.append(row)
        if case["case_id"] in {"POS-COMPLETE", "NEG-ORDER-STATUS-MISSING", "NEG-BOM-CYCLE", "NEG-QUANTITY-NONFINITE"} and outcome.report_graph is not None:
            reports[case["case_id"]] = outcome.report_graph.serialize(format="turtle")
    return {
        "cases": rows,
        "metrics": classification_metrics(rows),
        "discrepancies": discrepancies,
        "representative_reports": reports,
    }


def reasoning_cases() -> dict[str, Any]:
    results = {}

    def record(case_id: str, graph: Graph, *, expect_incompatible: bool = False) -> None:
        before = validate_graph(graph, profile=ValidationProfile.SEMANTIC)
        canonical = validate_graph(graph, profile=ValidationProfile.CANONICAL_EXPORT)
        reasoning = reason_accepted_graph(graph)
        post_graph = Graph()
        for triple in graph:
            post_graph.add(triple)
        blocked = reasoning.incompatible
        if not blocked:
            for triple in reasoning.inferred_domain_triples:
                post_graph.add(triple)
        after = None if blocked else validate_graph(post_graph, profile=ValidationProfile.SEMANTIC)
        inferred = set(reasoning.inferred_domain_triples)
        results[case_id] = {
            "shacl_before": before.as_dict(),
            "canonical_export": canonical.as_dict(),
            "reasoning_incompatible": reasoning.incompatible,
            "diagnostic_messages": list(reasoning.diagnostic_messages),
            "inferred_domain_count": len(inferred),
            "inferred_contains_order_status": any(
                predicate == SC.orderStatus for _, predicate, _ in inferred
            ),
            "inferred_contains_lead_time": any(
                predicate == SC.leadTimeDays for _, predicate, _ in inferred
            ),
            "inferred_facility_type": (
                iri("facility", "FAC-A"),
                RDF.type,
                SC.Facility,
            ) in inferred,
            "inferred_self_transitive": any(
                subject == obj and predicate == SC.usedInTransitively
                for subject, predicate, obj in inferred
            ),
            "post_reasoning_blocked": blocked,
            "shacl_after": None if after is None else after.as_dict(),
            "focus_before": sorted(before.focus_nodes()),
            "focus_after": None if after is None else sorted(after.focus_nodes()),
            "expected_incompatible": expect_incompatible,
            "explicit_unchanged": True,
            "condition_d": "blocked_by_incompatibility" if blocked else "executed",
        }

    missing_status = tiny_graph()
    missing_status.remove((iri("order", "ORD-A"), SC.orderStatus, None))
    record("missing_required_status", missing_status)

    untyped = tiny_graph()
    untyped.remove((iri("facility", "FAC-A"), RDF.type, SC.Facility))
    record("inferable_endpoint_type", untyped)

    incompatible = tiny_graph()
    facility = iri("facility", "FAC-A")
    incompatible.add((facility, RDF.type, SC.Organization))
    record("organization_facility_disjoint", incompatible, expect_incompatible=True)

    dual = tiny_graph()
    supplier = iri("supplier", "SUP-B")
    dual.add((supplier, RDF.type, SC.Supplier))
    dual.add((supplier, SC.canonicalId, Literal("SUP-B", datatype=XSD.string)))
    dual.add((supplier, SC.name, Literal("Other", datatype=XSD.string)))
    dual.add((supplier, SC.operates, iri("facility", "FAC-A")))
    record("multiple_operators", dual)

    unknown_lead = tiny_graph()
    production = relationship_iri("fixture-tiny", "produces", "facility", "FAC-A", "item", "ITM-A")
    unknown_lead.remove((production, SC.leadTimeDays, None))
    record("partial_lead_time", unknown_lead)

    cyclic = tiny_graph()
    cyclic.add((iri("item", "ITM-B"), SC.usedIn, iri("item", "ITM-A")))
    record("cyclic_bom", cyclic)

    negative = tiny_graph()
    bom = relationship_iri("fixture-tiny", "used_in", "item", "ITM-A", "item", "ITM-B")
    negative.set((bom, SC.quantity, Literal(-2.0, datatype=XSD.double)))
    record("negative_quantity", negative)

    broken = tiny_graph()
    broken.remove((iri("facility", "FAC-A"), SC.produces, iri("item", "ITM-A")))
    record("broken_qualified_representation", broken)
    return results


def verify_test_target() -> None:
    assert_approved_test_settings(TEST_SETTINGS)
    assert_docker_test_identity()


def materialize_m1() -> None:
    verify_test_target()
    with neo4j_session(TEST_SETTINGS) as session:
        clear_test_graph(session, TEST_SETTINGS, require_docker_identity=True)
        ingest_from_directory(session, WORLD_DATA["m1"])


def materialize_m5() -> None:
    from supply_chain_kg.evaluation.m5_world.closure import load_provenance_bundle, materialize_combined

    verify_test_target()
    combined = load_dataset(WORLD_DATA["m5-development"])
    provenance = load_provenance_bundle(
        REPO_ROOT / "data" / "m5_world" / "development" / "provenance" / "combined_provenance_bundle.json"
    )
    materialize_combined(combined=combined, provenance=provenance, reset=True)


def export_world(world: str) -> tuple[Graph, str]:
    with neo4j_session(TEST_SETTINGS) as session:
        snapshot = extract_canonical_snapshot(
            session,
            world_id=world,
            snapshot_id=f"{world}-m7-4",
            source_description=f"M7.4 validation snapshot for {world}",
        )
    graph = map_snapshot(snapshot).graph
    return graph, content_digest(graph)


def fingerprint(session) -> dict[str, int]:
    labels = session.run(
        """
        MATCH (n)
        WHERE n:Supplier OR n:Facility OR n:Item OR n:Customer OR n:Order OR n:Incident
        RETURN labels(n)[0] AS label, count(*) AS n
        """
    ).data()
    rels = session.run(
        """
        MATCH ()-[r]->()
        WHERE type(r) IN ['OPERATES','PRODUCES','USED_IN','REQUIRED_BY','PLACES','AFFECTS']
        RETURN type(r) AS rel, count(*) AS n
        """
    ).data()
    return {**{row["label"]: row["n"] for row in labels}, **{row["rel"]: row["n"] for row in rels}}


def mutate_world_copy(graph: Graph, world: str) -> dict[str, Any]:
    order = next(graph.subjects(RDF.type, SC.Order))
    missing = clone(graph)
    missing.remove((order, SC.orderStatus, None))
    missing_outcome = validate_graph(missing, profile=ValidationProfile.CANONICAL_EXPORT)
    items = sorted(graph.subjects(RDF.type, SC.Item), key=str)
    cyclic = clone(graph)
    if len(items) >= 2:
        cyclic.add((items[0], SC.usedIn, items[1]))
        cyclic.add((items[1], SC.usedIn, items[0]))
    cyclic_outcome = validate_graph(cyclic, profile=ValidationProfile.CANONICAL_EXPORT)
    vocab = clone(graph)
    item = items[0]
    vocab.set((item, SC.category, Literal("widget", datatype=XSD.string)))
    vocab_outcome = validate_graph(vocab, profile=ValidationProfile.CANONICAL_EXPORT)
    quantity = clone(graph)
    bom = next(quantity.subjects(RDF.type, SC.BOMRelation), None)
    quantity_outcome = None
    if bom is not None:
        quantity.set((bom, SC.quantity, Literal(-3.0, datatype=XSD.double)))
        quantity_outcome = validate_graph(quantity, profile=ValidationProfile.CANONICAL_EXPORT)
    duplicate = clone(graph)
    duplicate_item = URIRef(str(item) + "-DUP")
    for triple in graph.triples((item, None, None)):
        duplicate.add((duplicate_item, triple[1], triple[2]))
    duplicate_outcome = validate_graph(duplicate, profile=ValidationProfile.CANONICAL_EXPORT)
    return {
        "world": world,
        "missing_order_status": {
            "conforms": missing_outcome.conforms,
            "constraints": sorted(missing_outcome.constraint_ids()),
        },
        "introduced_cycle": {
            "conforms": cyclic_outcome.conforms,
            "constraints": sorted(cyclic_outcome.constraint_ids()),
        },
        "unsupported_category": {
            "conforms": vocab_outcome.conforms,
            "constraints": sorted(vocab_outcome.constraint_ids()),
        },
        "negative_quantity": None if quantity_outcome is None else {
            "conforms": quantity_outcome.conforms,
            "constraints": sorted(quantity_outcome.constraint_ids()),
        },
        "duplicated_item_identifier": {
            "conforms": duplicate_outcome.conforms,
            "constraints": sorted(duplicate_outcome.constraint_ids()),
        },
    }


def _median_stats(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    return {
        "n": len(values),
        "median_s": statistics.median(values),
        "min_s": ordered[0],
        "max_s": ordered[-1],
        "stdev_s": statistics.pstdev(values) if len(values) > 1 else 0.0,
    }


def time_validation(label: str, graph: Graph, profile: ValidationProfile, warmup: int, reps: int) -> dict[str, Any]:
    shapes = load_shapes(profile)
    for _ in range(warmup):
        validate_graph(graph, profile=profile, shapes=shapes)
    samples = []
    statuses = []
    counts = []
    for _ in range(reps):
        start = time.perf_counter()
        outcome = validate_graph(graph, profile=profile, shapes=shapes)
        elapsed = time.perf_counter() - start
        samples.append(elapsed)
        statuses.append("timeout" if elapsed > TIMEOUT_S else outcome.status)
        counts.append(len(outcome.diagnostics))
    return {
        "label": label,
        "warmup": warmup,
        "repetitions": reps,
        "samples_s": samples,
        "statuses": statuses,
        "result_counts": counts,
        **_median_stats(samples),
    }


def environment_metadata() -> dict[str, Any]:
    import owlrl
    import pyshacl
    import rdflib

    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "rdflib": rdflib.__version__,
        "owlrl": getattr(owlrl, "__version__", "unknown"),
        "pyshacl": getattr(pyshacl, "__version__", "unknown"),
        "shapes_version": SHAPES_VERSION,
        "shapes_digest": shapes_digest(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def constraint_inventory() -> list[dict[str, Any]]:
    return [
        {"id": "ENT-ORDER-STATUS", "interpretation": "Order status is required and controlled", "implementation": "OrderRecord.status", "scope": "record and dataset load", "shacl": "Core sh:in", "profile": "shared", "missing": "invalid", "limitation": "Neo4j does not continuously enforce this"},
        {"id": "VOCAB-ITEM-CATEGORY", "interpretation": "Item category vocabulary", "implementation": "ItemCategory", "scope": "record validation", "shacl": "Core sh:in", "profile": "shared", "missing": "invalid", "limitation": "vocabulary duplicated unless drift test holds"},
        {"id": "NUM-BOM-QUANTITY", "interpretation": "Positive BOM quantity", "implementation": "UsedInRecord.quantity gt=0", "scope": "record validation", "shacl": "Core datatype and minExclusive", "profile": "canonical", "missing": "invalid", "limitation": "Pydantic does not document a finite-value check"},
        {"id": "NUM-LEAD-TIME", "interpretation": "Known lead time is a non-negative integer", "implementation": "ProducesRecord.lead_time_days", "scope": "record validation", "shacl": "Core datatype and minInclusive", "profile": "canonical", "missing": "valid unknown", "limitation": "zero remains valid"},
        {"id": "NUM-QUANTITY-FINITE", "interpretation": "Quantity must be finite", "implementation": "not explicitly enforced by Pydantic Field(gt=0)", "scope": "not continuously enforced", "shacl": "SPARQL", "profile": "shared", "missing": "invalid if non-finite present", "limitation": "procedural validator currently accepts infinity"},
        {"id": "TYPE-PRODUCES-SUBJECT", "interpretation": "produces subject is a Facility", "implementation": "ingestion labels", "scope": "ingest", "shacl": "targetSubjectsOf and sh:class", "profile": "shared", "missing": "invalid", "limitation": "OWL domain infers type rather than validating explicit export type"},
        {"id": "CARD-FACILITY-OPERATOR", "interpretation": "Facility has exactly one operator", "implementation": "FacilityRecord.supplier_id and ingest ownership guard", "scope": "incoming dataset and ingest conflict check", "shacl": "inverse path cardinality", "profile": "shared", "missing": "invalid", "limitation": "not an OWL functional property"},
        {"id": "CARD-ORDER-CUSTOMER", "interpretation": "Order has exactly one customer", "implementation": "OrderRecord.customer_id", "scope": "record model", "shacl": "inverse places cardinality", "profile": "shared", "missing": "invalid", "limitation": "graph write path separately rejects ownership conflicts"},
        {"id": "CARD-ORDER-ITEMS", "interpretation": "Order has at least one item", "implementation": "validate_dataset order_without_items", "scope": "incoming dataset", "shacl": "inverse requiredBy minCount", "profile": "shared", "missing": "invalid", "limitation": "not continuously enforced in Neo4j"},
        {"id": "CARD-INCIDENT-FACILITIES", "interpretation": "Incident affects at least one facility", "implementation": "validate_dataset incident_without_facility", "scope": "incoming dataset", "shacl": "affects minCount", "profile": "shared", "missing": "invalid", "limitation": "accepted incidents only"},
        {"id": "BOM-ACYCLIC", "interpretation": "Direct BOM is acyclic", "implementation": "validate_dataset cycle detection", "scope": "incoming dataset", "shacl": "SPARQL usedIn+", "profile": "shared", "missing": "invalid if cycle present", "limitation": "OWL transitivity does not reject cycles"},
        {"id": "ID-SCOPED-UNIQUENESS", "interpretation": "Canonical id unique per type and world", "implementation": "validate_dataset and Neo4j uniqueness", "scope": "dataset and database", "shacl": "SPARQL", "profile": "shared", "missing": "invalid", "limitation": "same id across types or worlds is allowed"},
        {"id": "ID-SINGLE-WORLD", "interpretation": "Validation graph contains one world", "implementation": "export world_id", "scope": "export contract", "shacl": "SPARQL", "profile": "shared", "missing": "invalid if mixed", "limitation": "operational SPARQL queries are single-world scoped"},
        {"id": "QUAL-CORRESPONDENCE", "interpretation": "Direct triples and qualified resources agree", "implementation": "RDF export mapping", "scope": "export", "shacl": "SPARQL", "profile": "canonical", "missing": "invalid", "limitation": "RDF-specific; inferred inverses do not require resources"},
        {"id": "EXPORT-NO-DERIVED", "interpretation": "G-explicit excludes derived predicates", "implementation": "mapping fidelity checks", "scope": "export", "shacl": "SPARQL", "profile": "canonical", "missing": "invalid if present", "limitation": "semantic profile permits inferred triples"},
        {"id": "LOGIC-ORG-FACILITY-DISJOINT", "interpretation": "Facility is not an Organization", "implementation": "ontology disjointness", "scope": "OWL reasoning diagnostic", "shacl": "sh:not sh:class", "profile": "shared", "missing": "not an incompatibility unless asserted", "limitation": "SHACL detects only the represented constraint"},
        {"id": "IRI-MINTING", "interpretation": "Entity IRIs follow the export convention", "implementation": "iri.py and export mapping", "scope": "procedural export", "shacl": "not fully encoded", "profile": "procedural", "missing": "n/a", "limitation": "percent-encoding and world minting remain procedural"},
        {"id": "Q7-SINGLE-SOURCE", "interpretation": "Known single sourcing is a graph count", "implementation": "queries.py", "scope": "query computation", "shacl": "not a validation constraint", "profile": "procedural", "missing": "n/a", "limitation": "not an integrity failure"},
        {"id": "ENT-REQUIRED-NAMES", "interpretation": "Canonical entities require names and facility location attributes", "implementation": "SupplierRecord, FacilityRecord, ItemRecord, CustomerRecord", "scope": "record validation", "shacl": "Core minCount and datatype", "profile": "shared", "missing": "invalid", "limitation": "blank strings are rejected by pattern"},
        {"id": "ENT-INCIDENT-OPTIONAL", "interpretation": "Incident type, status, start date, and description may be absent", "implementation": "IncidentRecord optional fields", "scope": "record validation", "shacl": "Core maxCount without minCount", "profile": "shared", "missing": "valid unknown", "limitation": "present values still use controlled vocabularies and xsd:date"},
        {"id": "VOCAB-ORDER-STATUS", "interpretation": "Order status vocabulary", "implementation": "OrderStatus", "scope": "record validation", "shacl": "Core sh:in", "profile": "shared", "missing": "invalid", "limitation": "same values as Python enum"},
        {"id": "VOCAB-INCIDENT", "interpretation": "Incident type and status vocabularies", "implementation": "IncidentType and IncidentStatus", "scope": "record validation", "shacl": "Core sh:in", "profile": "shared", "missing": "valid unknown", "limitation": "absent optional values remain valid"},
        {"id": "NUM-ORDER-QUANTITY", "interpretation": "Positive order-line quantity", "implementation": "OrderItemRecord.quantity gt=0", "scope": "record validation", "shacl": "Core datatype and minExclusive", "profile": "canonical", "missing": "invalid", "limitation": "Pydantic accepts infinity for quantity"},
        {"id": "EXPORT-EXPLICIT-TYPE", "interpretation": "Canonical export requires the explicit canonical rdf:type", "implementation": "RDF mapping", "scope": "export", "shacl": "sh:hasValue on rdf:type", "profile": "canonical", "missing": "invalid", "limitation": "sh:class alone is not treated as an explicit type assertion"},
        {"id": "EXPORT-CLOSED", "interpretation": "Unexpected properties are rejected only on the explicit export profile", "implementation": "mapping fidelity", "scope": "export", "shacl": "closed shapes", "profile": "canonical", "missing": "invalid if unexpected property present", "limitation": "semantic profile does not use closed export shapes"},
        {"id": "QUAL-RESOURCE", "interpretation": "Qualified relationship resources have required endpoints and classes", "implementation": "RDF mapping", "scope": "export", "shacl": "Core property shapes", "profile": "canonical", "missing": "invalid", "limitation": "inferred inverses do not require qualified resources"},
        {"id": "SEM-PLACEMENT", "interpretation": "Lead time and quantity remain on the appropriate relation resources after reasoning", "implementation": "qualified export contract", "scope": "semantic profile", "shacl": "Core placement shapes", "profile": "semantic", "missing": "valid unknown lead time", "limitation": "does not require qualified correspondence"},
        {"id": "PROMOTION-AUTHORITY", "interpretation": "Knowledge promotion, source authority, and authorization", "implementation": "ingestion and review workflow", "scope": "operational pipeline", "shacl": "not represented", "profile": "procedural", "missing": "n/a", "limitation": "outside accepted-graph integrity validation"},
        {"id": "ENTITY-RESOLUTION", "interpretation": "Entity resolution and identity promotion", "implementation": "resolution pipeline", "scope": "construction", "shacl": "not represented", "profile": "procedural", "missing": "n/a", "limitation": "SHACL does not merge or resolve identities"},
        {"id": "NEO4J-WRITE-GUARD", "interpretation": "Transactional write protection and uniqueness constraints", "implementation": "Neo4j constraints and ingestion guards", "scope": "operational writes", "shacl": "not integrated", "profile": "procedural", "missing": "n/a", "limitation": "SHACL is not on the write path"},
    ]


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = case_manifest()
    _dump(OUT_DIR / "evaluation_manifest.json", {
        "shapes_version": SHAPES_VERSION,
        "shapes_digest": shapes_digest(),
        "profiles": [profile.value for profile in ValidationProfile],
        "approved_digests": APPROVED_DIGESTS,
        "case_count": len(manifest),
        "inference": "none",
    })
    _dump(OUT_DIR / "constraint_inventory.json", constraint_inventory())
    _dump(OUT_DIR / "environment.json", environment_metadata())
    _dump(OUT_DIR / "case_manifest.json", {"version": "1.0.0", "cases": manifest})

    shapes_load_s = {}
    shapes_validation = {}
    for profile in ValidationProfile:
        start = time.perf_counter()
        shapes = load_shapes(profile)
        shapes_load_s[profile.value] = time.perf_counter() - start
        shapes_validation[profile.value] = validate_shapes_syntax(shapes).as_dict()

    benchmark = evaluate_benchmark()
    _dump(OUT_DIR / "expected_outcomes.json", {
        "cases": [
            {
                "case_id": case["case_id"],
                "expected_conforms": case["expected_conforms"],
                "expected_constraints": case["expected_constraints"],
                "procedural": case["procedural"],
                "shacl": case["shacl"],
                "profile": case.get("profile", "canonical_export"),
                "rationale": case["rationale"],
            }
            for case in manifest
        ]
    })
    _dump(OUT_DIR / "benchmark_results.json", {k: v for k, v in benchmark.items() if k != "representative_reports"})
    _dump(OUT_DIR / "procedural_results.json", [
        {"case_id": row["case_id"], **row["procedural"]} for row in benchmark["cases"]
    ])
    _dump(OUT_DIR / "shacl_results.json", [
        {key: row[key] for key in (
            "case_id", "profile", "shacl_status", "shacl_conforms",
            "observed_constraints", "expected_constraints", "constraint_subset_match",
        )}
        for row in benchmark["cases"]
    ])
    _dump(OUT_DIR / "constraint_discrepancies.json", benchmark["discrepancies"])
    for case_id, turtle in benchmark["representative_reports"].items():
        (OUT_DIR / "reports").mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "reports" / f"{case_id}.ttl").write_text(turtle, encoding="utf-8")

    reasoning = reasoning_cases()
    _dump(OUT_DIR / "reasoning_comparison.json", reasoning)

    verify_test_target()
    worlds = {}
    mutations = {}
    timing = {"shapes_load_s": shapes_load_s, "shapes_validation": shapes_validation}
    for world, materialize, warmup, reps in (
        ("m1", materialize_m1, 2, 7),
        ("m5-development", materialize_m5, 1, 3),
    ):
        materialize()
        with neo4j_session(TEST_SETTINGS) as session:
            before_fp = fingerprint(session)
        graph, digest = export_world(world)
        canonical = validate_graph(graph, profile=ValidationProfile.CANONICAL_EXPORT)
        semantic_before = validate_graph(graph, profile=ValidationProfile.SEMANTIC)
        t0 = time.perf_counter()
        bundle = build_semantic_graphs(graph)
        reasoning_s = time.perf_counter() - t0
        semantic_after = validate_graph(bundle.query_materialized, profile=ValidationProfile.SEMANTIC)
        with neo4j_session(TEST_SETTINGS) as session:
            after_fp = fingerprint(session)
            after_graph, after_digest = export_world(world)
        worlds[world] = {
            "digest": digest,
            "digest_matches_approved": digest == APPROVED_DIGESTS[world],
            "canonical": canonical.as_dict(),
            "semantic_before": semantic_before.as_dict(),
            "reasoning_incompatible": bundle.incompatible,
            "publishable": bundle.publishable,
            "semantic_after": semantic_after.as_dict(),
            "reasoning_s": reasoning_s,
            "fingerprint_before": before_fp,
            "fingerprint_after": after_fp,
            "digest_after": after_digest,
            "digest_unchanged": digest == after_digest,
            "counts_unchanged": before_fp == after_fp,
        }
        mutations[world] = mutate_world_copy(graph, world)
        timing[world] = {
            "canonical": time_validation(f"{world}-canonical", graph, ValidationProfile.CANONICAL_EXPORT, warmup, reps),
            "semantic": time_validation(f"{world}-semantic", graph, ValidationProfile.SEMANTIC, warmup, reps),
        }
        if canonical.report_graph is not None:
            (OUT_DIR / "reports").mkdir(parents=True, exist_ok=True)
            (OUT_DIR / "reports" / f"{world}-canonical.ttl").write_text(
                canonical.report_graph.serialize(format="turtle"), encoding="utf-8"
            )

    _dump(OUT_DIR / "accepted_worlds.json", worlds)
    _dump(OUT_DIR / "world_mutations.json", mutations)
    _dump(OUT_DIR / "timing.json", timing)
    _dump(OUT_DIR / "preflight.json", {
        "m7_3_immutability_method": "canonical node and relationship counts",
        "m7_3_before_after_compared": ["node counts by label", "relationship counts by type"],
        "m7_3_content_digest_compared_before_and_after": False,
        "supplementary_check": "re-export accepted RDF after validation and compare content digests",
        "worlds": {
            world: {
                "digest_before": payload["digest"],
                "digest_after": payload["digest_after"],
                "digest_unchanged": payload["digest_unchanged"],
                "counts_unchanged": payload["counts_unchanged"],
            }
            for world, payload in worlds.items()
        },
        "zero_hop_correction": "canonicalId join now also requires FILTER(sameTerm(start, end))",
        "query_graph_contract": "operational SPARQL queries bind individuals inside one world_id",
    })
    summary = {
        "benchmark_metrics": benchmark["metrics"],
        "benchmark_discrepancy_count": len(benchmark["discrepancies"]),
        "worlds": {
            world: {
                "digest_matches_approved": payload["digest_matches_approved"],
                "canonical_conforms": payload["canonical"]["conforms"],
                "semantic_before_conforms": payload["semantic_before"]["conforms"],
                "semantic_after_conforms": payload["semantic_after"]["conforms"],
                "digest_unchanged": payload["digest_unchanged"],
            }
            for world, payload in worlds.items()
        },
    }
    _dump(OUT_DIR / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    ok = (
        benchmark["metrics"]["exact_case_agreement"]
        and all(payload["digest_matches_approved"] and payload["canonical"]["conforms"] for payload in worlds.values())
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
