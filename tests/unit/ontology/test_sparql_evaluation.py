from __future__ import annotations

from datetime import date

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF

from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    ItemCategory,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    OrderStatus,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.snapshot import snapshot_from_dataset
from supply_chain_kg.ontology.iri import individual_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs
from supply_chain_kg.ontology.sparql.metrics import compare_sets
from supply_chain_kg.ontology.sparql.normalize import normalize_q1, normalize_q3, normalize_q4
from supply_chain_kg.ontology.sparql.queries import (
    organizations,
    organizations_materialized,
    q1_facility_production,
    q3_transitive_dependencies,
    q4_order_exposure,
    q6_alternative_sources,
    q7_single_source_items,
    structurally_exposed_orders,
    structurally_exposed_orders_materialized,
    transitive_dependents,
    transitive_dependents_materialized,
)
from supply_chain_kg.ontology.sparql.reference_inference import expected_inferred_triples
from supply_chain_kg.ontology.sparql.reference_operational import (
    q1_reference,
    q3_reference,
    q4_reference,
    q6_reference,
    q7_reference,
)


def _chain_dataset(*, depth: int = 12) -> Dataset:
    items = [
        ItemRecord(id=f"ITM-{i:02d}", name=f"Item {i}", category=ItemCategory.COMPONENT)
        for i in range(depth + 1)
    ]
    used_in = [
        UsedInRecord(
            constituent_item_id=f"ITM-{i:02d}",
            parent_item_id=f"ITM-{i+1:02d}",
            quantity=1.0,
        )
        for i in range(depth)
    ]
    return Dataset(
        suppliers=[
            SupplierRecord(id="SUP-A", name="Alpha"),
            SupplierRecord(id="SUP-B", name="Beta"),
        ],
        facilities=[
            FacilityRecord(
                id="FAC-A",
                name="Affected",
                country="DE",
                city="Berlin",
                supplier_id="SUP-A",
            ),
            FacilityRecord(
                id="FAC-B",
                name="Sibling",
                country="DE",
                city="Hamburg",
                supplier_id="SUP-A",
            ),
            FacilityRecord(
                id="FAC-C",
                name="Alt",
                country="FR",
                city="Lyon",
                supplier_id="SUP-B",
            ),
        ],
        items=items
        + [
            ItemRecord(id="ITM-SOLO", name="Solo", category=ItemCategory.FINISHED_PRODUCT),
            ItemRecord(id="ITM-MULTI", name="Multi", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-NONE", name="None", category=ItemCategory.COMPONENT),
            ItemRecord(id="ITM-BRANCH", name="Branch", category=ItemCategory.COMPONENT),
        ],
        customers=[CustomerRecord(id="CUS-A", name="Buyer")],
        orders=[
            OrderRecord(
                id="ORD-P",
                customer_id="CUS-A",
                status=OrderStatus.PENDING,
                due_date=date(2026, 5, 1),
            ),
            OrderRecord(
                id="ORD-C",
                customer_id="CUS-A",
                status=OrderStatus.COMPLETED,
                due_date=date(2026, 1, 1),
            ),
            OrderRecord(
                id="ORD-X",
                customer_id="CUS-A",
                status=OrderStatus.CANCELLED,
                due_date=date(2026, 2, 1),
            ),
        ],
        incidents=[
            IncidentRecord(id="INC-R", status=IncidentStatus.RESOLVED),
            IncidentRecord(id="INC-U"),
            IncidentRecord(id="INC-EMPTY", status=IncidentStatus.OPEN),
        ],
        produces=[
            ProducesRecord(facility_id="FAC-A", item_id="ITM-00", lead_time_days=0),
            ProducesRecord(facility_id="FAC-B", item_id="ITM-00", lead_time_days=None),
            ProducesRecord(facility_id="FAC-C", item_id="ITM-00", lead_time_days=5),
            ProducesRecord(facility_id="FAC-B", item_id="ITM-SOLO", lead_time_days=3),
            ProducesRecord(facility_id="FAC-A", item_id="ITM-MULTI", lead_time_days=4),
            ProducesRecord(facility_id="FAC-C", item_id="ITM-MULTI", lead_time_days=6),
        ],
        used_in=used_in
        + [
            UsedInRecord(
                constituent_item_id="ITM-00",
                parent_item_id="ITM-BRANCH",
                quantity=2.0,
            ),
            UsedInRecord(
                constituent_item_id="ITM-BRANCH",
                parent_item_id="ITM-02",
                quantity=1.0,
            ),
        ],
        order_items=[
            OrderItemRecord(order_id="ORD-P", item_id="ITM-00", quantity=1.0),
            OrderItemRecord(order_id="ORD-C", item_id=f"ITM-{depth:02d}", quantity=1.0),
            OrderItemRecord(order_id="ORD-X", item_id="ITM-01", quantity=1.0),
        ],
        incident_facilities=[
            IncidentFacilityRecord(incident_id="INC-R", facility_id="FAC-A"),
            IncidentFacilityRecord(incident_id="INC-U", facility_id="FAC-A"),
        ],
    )


def _graphs(dataset: Dataset, world_id: str = "boundary"):
    snapshot = snapshot_from_dataset(
        dataset,
        world_id=world_id,
        snapshot_id="boundary-1",
        source_description="boundary fixture",
    )
    explicit = map_snapshot(snapshot).graph
    bundle = build_semantic_graphs(explicit)
    return explicit, bundle


def test_independent_expected_q1_zero_and_unknown_lead_time() -> None:
    dataset = _chain_dataset()
    explicit, bundle = _graphs(dataset)
    expected = q1_reference(dataset, "FAC-A")
    observed = q1_facility_production(explicit, "boundary", "FAC-A")
    assert normalize_q1(expected) == normalize_q1(observed)
    leads = {row["item_id"]: row["lead_time_days"] for row in observed["items"]}
    assert leads["ITM-00"] == 0
    unknown = q1_facility_production(explicit, "boundary", "FAC-B")
    unknown_leads = {row["item_id"]: row["lead_time_days"] for row in unknown["items"]}
    assert unknown_leads["ITM-00"] is None
    assert bundle.publishable


def test_bounded_versus_unbounded_and_zero_hop_exposure() -> None:
    dataset = _chain_dataset(depth=12)
    explicit, bundle = _graphs(dataset)
    operational = q3_transitive_dependencies(explicit, "boundary", "ITM-00", max_depth=10)
    expected_operational = q3_reference(dataset, "ITM-00", max_depth=10)
    assert normalize_q3(operational)["core"] == normalize_q3(expected_operational)["core"]
    assert "ITM-12" not in normalize_q3(operational)["core"]
    unbounded = transitive_dependents(explicit, "boundary", "ITM-00")
    materialized = transitive_dependents_materialized(
        bundle.query_materialized, "boundary", "ITM-00"
    )
    assert unbounded == materialized
    assert "ITM-12" in unbounded
    paths = normalize_q3(operational)["paths"]
    to_itm02 = [path for path in paths if path[0] == "ITM-02"]
    assert len(to_itm02) >= 2

    op_orders = q4_order_exposure(explicit, "boundary", "INC-R", max_depth=10)
    assert normalize_q4(op_orders)["core"] == ["ORD-P"]
    semantic = structurally_exposed_orders(explicit, "boundary", "INC-R")
    semantic_mat = structurally_exposed_orders_materialized(
        bundle.query_materialized, "boundary", "INC-R"
    )
    assert semantic == semantic_mat
    assert semantic == {"ORD-P", "ORD-C", "ORD-X"}


def test_incident_status_does_not_remove_structural_exposure() -> None:
    dataset = _chain_dataset()
    explicit, bundle = _graphs(dataset)
    resolved = structurally_exposed_orders(explicit, "boundary", "INC-R")
    unknown = structurally_exposed_orders(explicit, "boundary", "INC-U")
    assert resolved == unknown
    assert resolved
    empty = structurally_exposed_orders(explicit, "boundary", "INC-EMPTY")
    assert empty == set()


def test_q6_q7_closed_world_and_sibling_facility() -> None:
    dataset = _chain_dataset()
    explicit, _ = _graphs(dataset)
    q6 = q6_alternative_sources(explicit, "boundary", "INC-R")
    expected = q6_reference(dataset, "INC-R")
    item = next(row for row in q6["items"] if row["item_id"] == "ITM-00")
    alt_ids = {row["facility_id"] for row in item["alternatives"]}
    assert alt_ids == {"FAC-B", "FAC-C"}
    q7 = q7_single_source_items(explicit)
    expected_q7 = q7_reference(dataset)
    assert {row["item_id"] for row in q7["items"]} == {
        row["item_id"] for row in expected_q7["items"]
    }
    assert "ITM-SOLO" in {row["item_id"] for row in q7["items"]}
    assert "ITM-NONE" not in {row["item_id"] for row in q7["items"]}
    assert "ITM-MULTI" not in {row["item_id"] for row in q7["items"]}
    assert expected["found"] is True


def test_inference_reference_matches_reasoner_on_boundary_fixture() -> None:
    dataset = _chain_dataset()
    explicit, bundle = _graphs(dataset)
    expected = expected_inferred_triples(
        dataset, world_id="boundary", explicit_triples=set(explicit)
    )
    actual = set(bundle.inferred_domain)
    expected_all = set().union(*expected.values())
    comparison = compare_sets(expected_all, actual)
    assert comparison["exact_set_equality"], comparison
    assert organizations(explicit) == organizations_materialized(bundle.query_materialized)


def test_claim_isolation_and_incompatibility_fail_closed() -> None:
    dataset = _chain_dataset()
    explicit, bundle = _graphs(dataset)
    before = set(explicit)
    claim = Graph()
    facility = individual_iri("boundary", "facility", "FAC-A")
    item = individual_iri("boundary", "item", "ITM-NONE")
    claim.add((facility, SC.produces, item))
    # Claims remain outside G-explicit.
    assert (facility, SC.produces, item) not in explicit
    reasoned = build_semantic_graphs(explicit)
    assert set(explicit) == before
    assert (facility, SC.produces, item) not in reasoned.inferred_domain

    bad = Graph()
    for triple in explicit:
        bad.add(triple)
    bad.add((facility, RDF.type, SC.Organization))
    incompatible = build_semantic_graphs(bad)
    assert incompatible.incompatible
    assert incompatible.publishable is False
    org = individual_iri("boundary", "supplier", "SUP-A")
    assert (org, RDF.type, SC.Organization) not in incompatible.query_materialized


def test_missing_entities_and_empty_metrics() -> None:
    dataset = _chain_dataset()
    explicit, _ = _graphs(dataset)
    missing = q1_facility_production(explicit, "boundary", "FAC-MISSING")
    assert missing == {"facility_id": "FAC-MISSING", "found": False, "items": []}
    empty = compare_sets(set(), set())
    assert empty["precision"] is None
    assert empty["recall"] is None
    assert empty["exact_set_equality"] is True


def test_zero_hop_identity_requires_same_iri_not_only_canonical_id() -> None:
    """Zero-hop traversal must not join distinct resources that share an id string."""
    from rdflib.namespace import XSD

    dataset = _chain_dataset(depth=2)
    explicit, _ = _graphs(dataset)
    affected = individual_iri("boundary", "item", "ITM-00")
    facility_collision = individual_iri("boundary", "facility", "ITM-00")
    other_world_item = individual_iri("other-world", "item", "ITM-00")
    explicit.add((facility_collision, RDF.type, SC.Facility))
    explicit.add((facility_collision, SC.canonicalId, Literal("ITM-00", datatype=XSD.string)))
    explicit.add((other_world_item, RDF.type, SC.Item))
    explicit.add((other_world_item, SC.canonicalId, Literal("ITM-00", datatype=XSD.string)))
    # A colliding identifier on another type or world must not become a zero-hop endpoint.
    orders = q4_order_exposure(explicit, "boundary", "INC-R", max_depth=10)
    assert normalize_q4(orders)["core"] == ["ORD-P"]
    union = __import__(
        "supply_chain_kg.ontology.sparql.queries", fromlist=["_used_in_union"]
    )._used_in_union(0, 0, "?start", "?end")
    rows = list(
        explicit.query(
            f"""
            PREFIX sc: <https://supply-chain-kg.invalid/ontology#>
            SELECT ?end WHERE {{
              BIND(<{affected}> AS ?start)
              {union}
            }}
            """
        )
    )
    assert [str(row.end) for row in rows] == [str(affected)]


def test_operational_sparql_queries_are_single_world_scoped() -> None:
    dataset = _chain_dataset(depth=2)
    explicit, _ = _graphs(dataset)
    # The supported query contract binds individuals with one world_id.
    result = q4_order_exposure(explicit, "boundary", "INC-R", max_depth=0)
    assert normalize_q4(result)["core"] == ["ORD-P"]
    missing_other_world = q4_order_exposure(explicit, "other-world", "INC-R", max_depth=0)
    assert missing_other_world["found"] is False


def test_m1_reference_q3_paths_are_independently_specified(dataset) -> None:
    result = q3_reference(dataset, "ITM-004", max_depth=10)
    ids = [row["item_id"] for row in result["dependents"]]
    assert "ITM-008" in ids
    pump = next(row for row in result["dependents"] if row["item_id"] == "ITM-012")
    assert any(path["item_path"][-1] == "ITM-012" for path in pump["paths"])
