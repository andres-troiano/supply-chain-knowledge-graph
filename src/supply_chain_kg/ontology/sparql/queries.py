"""Deterministic SPARQL competency queries over accepted RDF graphs."""

from __future__ import annotations

from typing import Any

from rdflib import Graph, URIRef

from supply_chain_kg.ontology.iri import individual_iri
from supply_chain_kg.ontology.namespaces import SC

PREFIX = """
PREFIX sc: <https://supply-chain-kg.invalid/ontology#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""


def _iri(world_id: str, entity_type: str, canonical_id: str) -> URIRef:
    return individual_iri(world_id, entity_type, canonical_id)


def _query(graph: Graph, sparql: str, **bindings: URIRef):
    return graph.query(PREFIX + sparql, initBindings=bindings)


def _literal(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "toPython"):
        python = value.toPython()
        return python
    return value


def entity_found(graph: Graph, world_id: str, entity_type: str, canonical_id: str, rdf_class) -> bool:
    iri = _iri(world_id, entity_type, canonical_id)
    return (iri, URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), rdf_class) in graph


def _used_in_union(min_hops: int, max_hops: int, start: str, end: str, path_vars: bool = False) -> str:
    clauses = []
    if min_hops == 0:
        # RDFLib 7.6 does not reliably constrain an unbound endpoint with
        # BIND or FILTER equality once later patterns bind that variable.
        # Bind both sides through canonicalId, then require IRI identity.
        # Canonical identifier strings are unique per type within one world,
        # not globally across resources or worlds.
        identity = (
            f"{start} sc:canonicalId ?zeroHopId . "
            f"{end} sc:canonicalId ?zeroHopId . "
            f"FILTER(sameTerm({start}, {end}))"
        )
        if path_vars:
            clauses.append(
                f"{{ {identity} BIND({start} AS ?p0) BIND(0 AS ?depth) }}"
            )
        else:
            clauses.append(f"{{ {identity} }}")
    for hops in range(max(min_hops, 1), max_hops + 1):
        nodes = [start] + [f"?h{hops}_{i}" for i in range(1, hops)] + [end]
        triples = " ".join(
            f"{nodes[i]} sc:usedIn {nodes[i + 1]} ." for i in range(hops)
        )
        if path_vars:
            binds = " ".join(f"BIND({nodes[i]} AS ?p{i})" for i in range(hops + 1))
            clauses.append(f"{{ {triples} {binds} BIND({hops} AS ?depth) }}")
        else:
            clauses.append(f"{{ {triples} }}")
    return " UNION ".join(clauses)


def q1_facility_production(graph: Graph, world_id: str, facility_id: str) -> dict[str, Any]:
    if not entity_found(graph, world_id, "facility", facility_id, SC.Facility):
        return {"facility_id": facility_id, "found": False, "items": []}
    facility = _iri(world_id, "facility", facility_id)
    rows = []
    for row in _query(
        graph,
        """
        SELECT ?item ?item_id ?item_name ?category ?lead WHERE {
          ?facility sc:produces ?item .
          ?item sc:canonicalId ?item_id ;
                sc:name ?item_name ;
                sc:category ?category .
          OPTIONAL {
            ?rel a sc:ProductionRelation ;
                 sc:productionFacility ?facility ;
                 sc:producedItem ?item ;
                 sc:leadTimeDays ?lead .
          }
        }
        """,
        facility=facility,
    ):
        rows.append(
            {
                "item_id": str(row.item_id),
                "item_name": str(row.item_name),
                "category": str(row.category),
                "lead_time_days": None if row.lead is None else int(row.lead),
            }
        )
    rows.sort(key=lambda item: item["item_id"])
    return {"facility_id": facility_id, "found": True, "items": rows}


def q2_direct_dependencies(graph: Graph, world_id: str, item_id: str) -> dict[str, Any]:
    if not entity_found(graph, world_id, "item", item_id, SC.Item):
        return {"item_id": item_id, "found": False, "parents": []}
    item = _iri(world_id, "item", item_id)
    rows = []
    for row in _query(
        graph,
        """
        SELECT ?parent_id ?parent_name ?category ?quantity WHERE {
          ?item sc:usedIn ?parent .
          ?parent sc:canonicalId ?parent_id ;
                  sc:name ?parent_name ;
                  sc:category ?category .
          ?rel a sc:BOMRelation ;
               sc:constituent ?item ;
               sc:parentItem ?parent ;
               sc:quantity ?quantity .
        }
        """,
        item=item,
    ):
        rows.append(
            {
                "item_id": str(row.parent_id),
                "item_name": str(row.parent_name),
                "category": str(row.category),
                "quantity": float(row.quantity),
            }
        )
    rows.sort(key=lambda item: item["item_id"])
    return {"item_id": item_id, "found": True, "parents": rows}


def q3_transitive_dependencies(
    graph: Graph, world_id: str, item_id: str, max_depth: int = 10
) -> dict[str, Any]:
    if not isinstance(max_depth, int) or max_depth < 1:
        raise ValueError("max_depth must be an integer >= 1")
    if not entity_found(graph, world_id, "item", item_id, SC.Item):
        return {
            "item_id": item_id,
            "found": False,
            "max_depth": max_depth,
            "dependents": [],
        }
    item = _iri(world_id, "item", item_id)
    union = _used_in_union(1, max_depth, "?item", "?dependent", path_vars=True)
    grouped: dict[str, dict[str, Any]] = {}
    for row in _query(
        graph,
        f"""
        SELECT ?dependent ?dep_id ?dep_name ?category ?depth ?p0 ?p1 ?p2 ?p3 ?p4 ?p5 ?p6 ?p7 ?p8 ?p9 ?p10
        WHERE {{
          {union}
          ?dependent sc:canonicalId ?dep_id ;
                     sc:name ?dep_name ;
                     sc:category ?category .
        }}
        """,
        item=item,
    ):
        dep_id = str(row.dep_id)
        depth = int(row.depth)
        path = []
        for index in range(depth + 1):
            node = getattr(row, f"p{index}")
            path.append(str(next(graph.objects(node, SC.canonicalId))))
        entry = grouped.setdefault(
            dep_id,
            {
                "item_id": dep_id,
                "item_name": str(row.dep_name),
                "category": str(row.category),
                "paths": [],
            },
        )
        entry["paths"].append({"item_path": path, "depth": depth})
    dependents = []
    for dep_id in sorted(grouped):
        grouped[dep_id]["paths"].sort(key=lambda item: (item["depth"], item["item_path"]))
        dependents.append(grouped[dep_id])
    return {
        "item_id": item_id,
        "found": True,
        "max_depth": max_depth,
        "dependents": dependents,
    }


def _pending_exposure_rows(
    graph: Graph, world_id: str, incident_id: str, max_depth: int
) -> list[dict[str, Any]]:
    incident = _iri(world_id, "incident", incident_id)
    union = _used_in_union(0, max_depth, "?affected", "?ordered", path_vars=True)
    rows = []
    for row in _query(
        graph,
        f"""
        SELECT ?facility ?affected ?ordered ?order ?customer ?depth
               ?p0 ?p1 ?p2 ?p3 ?p4 ?p5 ?p6 ?p7 ?p8 ?p9 ?p10
        WHERE {{
          ?incident sc:affects ?facility .
          ?facility sc:produces ?affected .
          {union}
          ?ordered sc:requiredBy ?order .
          ?order sc:orderStatus ?status .
          FILTER(str(?status) = "pending")
          ?customer sc:places ?order .
        }}
        """,
        incident=incident,
    ):
        depth = 0 if row.depth is None else int(row.depth)
        bom_path = []
        for index in range(depth + 1):
            node = getattr(row, f"p{index}")
            bom_path.append(str(next(graph.objects(node, SC.canonicalId))))
        order_id = str(next(graph.objects(row.order, SC.canonicalId)))
        due = next(graph.objects(row.order, SC.dueDate))
        rows.append(
            {
                "incident_id": incident_id,
                "facility_id": str(next(graph.objects(row.facility, SC.canonicalId))),
                "facility_name": str(next(graph.objects(row.facility, SC.name))),
                "directly_affected_item_id": str(
                    next(graph.objects(row.affected, SC.canonicalId))
                ),
                "directly_affected_item_name": str(next(graph.objects(row.affected, SC.name))),
                "bom_path_item_ids": bom_path,
                "ordered_item_id": str(next(graph.objects(row.ordered, SC.canonicalId))),
                "ordered_item_name": str(next(graph.objects(row.ordered, SC.name))),
                "order_id": order_id,
                "customer_id": str(next(graph.objects(row.customer, SC.canonicalId))),
                "customer_name": str(next(graph.objects(row.customer, SC.name))),
                "bom_relationship_types": ["USED_IN"] * depth,
                "status": str(next(graph.objects(row.order, SC.orderStatus))),
                "due_date": str(due),
            }
        )
    rows.sort(
        key=lambda item: (
            item["customer_id"],
            item["order_id"],
            item["ordered_item_id"],
            item["facility_id"],
            item["directly_affected_item_id"],
            item["bom_path_item_ids"],
        )
    )
    return rows


def q4_order_exposure(
    graph: Graph, world_id: str, incident_id: str, max_depth: int = 10
) -> dict[str, Any]:
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be an integer >= 0")
    if not entity_found(graph, world_id, "incident", incident_id, SC.Incident):
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "orders": [],
        }
    orders = {}
    for row in _pending_exposure_rows(graph, world_id, incident_id, max_depth):
        orders[row["order_id"]] = {
            "order_id": row["order_id"],
            "status": row["status"],
            "due_date": row["due_date"],
        }
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "orders": [orders[key] for key in sorted(orders)],
    }


def q5_customer_exposure(
    graph: Graph, world_id: str, incident_id: str, max_depth: int = 10
) -> dict[str, Any]:
    if not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be an integer >= 0")
    if not entity_found(graph, world_id, "incident", incident_id, SC.Incident):
        return {
            "incident_id": incident_id,
            "found": False,
            "max_depth": max_depth,
            "unique_customer_ids": [],
            "unique_order_ids": [],
            "path_count": 0,
            "evidence_paths": [],
        }
    rows = _pending_exposure_rows(graph, world_id, incident_id, max_depth)
    evidence = [
        {
            key: row[key]
            for key in (
                "incident_id",
                "facility_id",
                "facility_name",
                "directly_affected_item_id",
                "directly_affected_item_name",
                "bom_path_item_ids",
                "ordered_item_id",
                "ordered_item_name",
                "order_id",
                "customer_id",
                "customer_name",
                "bom_relationship_types",
            )
        }
        for row in rows
    ]
    return {
        "incident_id": incident_id,
        "found": True,
        "max_depth": max_depth,
        "unique_customer_ids": sorted({row["customer_id"] for row in rows}),
        "unique_order_ids": sorted({row["order_id"] for row in rows}),
        "path_count": len(evidence),
        "evidence_paths": evidence,
    }


def q6_alternative_sources(graph: Graph, world_id: str, incident_id: str) -> dict[str, Any]:
    if not entity_found(graph, world_id, "incident", incident_id, SC.Incident):
        return {"incident_id": incident_id, "found": False, "items": []}
    incident = _iri(world_id, "incident", incident_id)
    items: dict[str, dict[str, Any]] = {}
    for row in _query(
        graph,
        """
        SELECT DISTINCT ?item ?item_id ?item_name ?category WHERE {
          ?incident sc:affects ?affected .
          ?affected sc:produces ?item .
          ?item sc:canonicalId ?item_id ;
                sc:name ?item_name ;
                sc:category ?category .
        }
        """,
        incident=incident,
    ):
        items[str(row.item_id)] = {
            "item_id": str(row.item_id),
            "item_name": str(row.item_name),
            "category": str(row.category),
            "item": row.item,
            "alternatives": [],
        }
    for item_id, payload in items.items():
        for row in _query(
            graph,
            """
            SELECT ?alt ?alt_id ?alt_name ?country ?city ?supplier_id ?supplier_name ?lead WHERE {
              ?alt sc:produces ?item .
              FILTER NOT EXISTS { ?incident sc:affects ?alt }
              ?alt sc:canonicalId ?alt_id ;
                   sc:name ?alt_name ;
                   sc:country ?country ;
                   sc:city ?city .
              OPTIONAL { ?supplier sc:operates ?alt .
                         ?supplier sc:canonicalId ?supplier_id ;
                                   sc:name ?supplier_name . }
              OPTIONAL {
                ?rel a sc:ProductionRelation ;
                     sc:productionFacility ?alt ;
                     sc:producedItem ?item ;
                     sc:leadTimeDays ?lead .
              }
            }
            """,
            incident=incident,
            item=payload["item"],
        ):
            payload["alternatives"].append(
                {
                    "facility_id": str(row.alt_id),
                    "facility_name": str(row.alt_name),
                    "country": str(row.country),
                    "city": str(row.city),
                    "supplier_id": None if row.supplier_id is None else str(row.supplier_id),
                    "supplier_name": None
                    if row.supplier_name is None
                    else str(row.supplier_name),
                    "lead_time_days": None if row.lead is None else int(row.lead),
                }
            )
        payload["alternatives"].sort(key=lambda item: item["facility_id"])
        payload["no_known_unaffected_alternative"] = len(payload["alternatives"]) == 0
        del payload["item"]
    return {
        "incident_id": incident_id,
        "found": True,
        "items": [items[key] for key in sorted(items)],
    }


def q7_single_source_items(graph: Graph) -> dict[str, Any]:
    rows = []
    for row in _query(
        graph,
        """
        SELECT ?item ?item_id ?item_name ?category ?facility ?facility_id ?facility_name
               ?supplier_id ?supplier_name ?lead
        WHERE {
          ?facility sc:produces ?item .
          ?item sc:canonicalId ?item_id ;
                sc:name ?item_name ;
                sc:category ?category .
          ?facility sc:canonicalId ?facility_id ;
                    sc:name ?facility_name .
          OPTIONAL { ?supplier sc:operates ?facility .
                     ?supplier sc:canonicalId ?supplier_id ;
                               sc:name ?supplier_name . }
          OPTIONAL {
            ?rel a sc:ProductionRelation ;
                 sc:productionFacility ?facility ;
                 sc:producedItem ?item ;
                 sc:leadTimeDays ?lead .
          }
        }
        """,
    ):
        rows.append(row)
    counts: dict[str, set[str]] = {}
    payload: dict[str, dict[str, Any]] = {}
    for row in rows:
        item_id = str(row.item_id)
        counts.setdefault(item_id, set()).add(str(row.facility_id))
        payload[item_id] = {
            "item_id": item_id,
            "item_name": str(row.item_name),
            "category": str(row.category),
            "facility_id": str(row.facility_id),
            "facility_name": str(row.facility_name),
            "supplier_id": None if row.supplier_id is None else str(row.supplier_id),
            "supplier_name": None if row.supplier_name is None else str(row.supplier_name),
            "lead_time_days": None if row.lead is None else int(row.lead),
        }
    items = [payload[item_id] for item_id in sorted(payload) if len(counts[item_id]) == 1]
    return {"items": items}


def organizations(graph: Graph) -> set[str]:
    return {
        str(row.id)
        for row in _query(
            graph,
            """
            SELECT ?id WHERE {
              { ?org a sc:Supplier } UNION { ?org a sc:Customer }
              ?org sc:canonicalId ?id .
            }
            """,
        )
    }


def organizations_materialized(graph: Graph) -> set[str]:
    return {
        str(row.id)
        for row in _query(
            graph,
            """
            SELECT ?id WHERE {
              ?org a sc:Organization .
              ?org sc:canonicalId ?id .
            }
            """,
        )
    }


def facilities_producing_item(graph: Graph, world_id: str, item_id: str) -> set[str]:
    item = _iri(world_id, "item", item_id)
    return {
        str(row.fid)
        for row in _query(
            graph,
            """
            SELECT ?fid WHERE {
              ?facility sc:produces ?item .
              ?facility sc:canonicalId ?fid .
            }
            """,
            item=item,
        )
    }


def facilities_producing_item_materialized(
    graph: Graph, world_id: str, item_id: str
) -> set[str]:
    item = _iri(world_id, "item", item_id)
    return {
        str(row.fid)
        for row in _query(
            graph,
            """
            SELECT ?fid WHERE {
              ?item sc:producedBy ?facility .
              ?facility sc:canonicalId ?fid .
            }
            """,
            item=item,
        )
    }


def transitive_dependents(graph: Graph, world_id: str, item_id: str) -> set[str]:
    item = _iri(world_id, "item", item_id)
    return {
        str(row.dep)
        for row in _query(
            graph,
            """
            SELECT ?dep WHERE {
              ?item sc:usedIn+ ?dependent .
              ?dependent sc:canonicalId ?dep .
            }
            """,
            item=item,
        )
    }


def transitive_dependents_materialized(
    graph: Graph, world_id: str, item_id: str
) -> set[str]:
    item = _iri(world_id, "item", item_id)
    return {
        str(row.dep)
        for row in _query(
            graph,
            """
            SELECT ?dep WHERE {
              ?item sc:usedInTransitively ?dependent .
              ?dependent sc:canonicalId ?dep .
            }
            """,
            item=item,
        )
    }


def supplier_production_items(graph: Graph, world_id: str, supplier_id: str) -> set[str]:
    supplier = _iri(world_id, "supplier", supplier_id)
    return {
        str(row.iid)
        for row in _query(
            graph,
            """
            SELECT ?iid WHERE {
              ?supplier sc:operates ?facility .
              ?facility sc:produces ?item .
              ?item sc:canonicalId ?iid .
            }
            """,
            supplier=supplier,
        )
    }


def supplier_production_items_materialized(
    graph: Graph, world_id: str, supplier_id: str
) -> set[str]:
    supplier = _iri(world_id, "supplier", supplier_id)
    return {
        str(row.iid)
        for row in _query(
            graph,
            """
            SELECT ?iid WHERE {
              ?supplier sc:hasProductionAssociation ?item .
              ?item sc:canonicalId ?iid .
            }
            """,
            supplier=supplier,
        )
    }


def structurally_exposed_orders(graph: Graph, world_id: str, incident_id: str) -> set[str]:
    incident = _iri(world_id, "incident", incident_id)
    return {
        str(row.oid)
        for row in _query(
            graph,
            """
            SELECT DISTINCT ?oid WHERE {
              ?incident sc:affects ?facility .
              ?facility sc:produces ?item .
              ?item sc:usedIn* ?ordered .
              ?ordered sc:requiredBy ?order .
              ?order sc:canonicalId ?oid .
            }
            """,
            incident=incident,
        )
    }


def structurally_exposed_orders_materialized(
    graph: Graph, world_id: str, incident_id: str
) -> set[str]:
    incident = _iri(world_id, "incident", incident_id)
    return {
        str(row.oid)
        for row in _query(
            graph,
            """
            SELECT DISTINCT ?oid WHERE {
              ?incident sc:structurallyExposesOrder ?order .
              ?order sc:canonicalId ?oid .
            }
            """,
            incident=incident,
        )
    }


def structurally_exposed_customers(
    graph: Graph, world_id: str, incident_id: str
) -> set[str]:
    incident = _iri(world_id, "incident", incident_id)
    return {
        str(row.cid)
        for row in _query(
            graph,
            """
            SELECT DISTINCT ?cid WHERE {
              ?incident sc:affects ?facility .
              ?facility sc:produces ?item .
              ?item sc:usedIn* ?ordered .
              ?ordered sc:requiredBy ?order .
              ?customer sc:places ?order .
              ?customer sc:canonicalId ?cid .
            }
            """,
            incident=incident,
        )
    }


def structurally_exposed_customers_materialized(
    graph: Graph, world_id: str, incident_id: str
) -> set[str]:
    incident = _iri(world_id, "incident", incident_id)
    return {
        str(row.cid)
        for row in _query(
            graph,
            """
            SELECT DISTINCT ?cid WHERE {
              ?incident sc:structurallyExposesCustomer ?customer .
              ?customer sc:canonicalId ?cid .
            }
            """,
            incident=incident,
        )
    }
