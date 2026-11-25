"""Bounded path selection for exposure and dependency explanations (M5.1).

Approach
--------
Load a compact BOM adjacency for the request scope and run multi-source BFS.
Reachability / distinct answer sets come from existing Q3–Q5 Cypher (or BFS
counts). Explanatory paths are reconstructed from BFS predecessors and optional
additional searches — not by enumerating all Cypher paths then LIMITing.

A single-predecessor BFS yields one shortest path per target. Additional
distinct paths (when ``max_paths_per_entity`` > 1) are collected by continuing
a second BFS that records alternate parents at equal-or-greater depth without
claiming globally top-k completeness.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from neo4j import Session

from supply_chain_kg.provenance.identity import relational_fact_id
from supply_chain_kg.retrieval.evidence import ensure_fact_ref
from supply_chain_kg.retrieval.models import PathHop, RetrievedContext, RetrievedPath


@dataclass
class BomEdge:
    parent_id: str
    quantity: Any
    fact_id: str | None


def load_bom_adjacency(session: Session) -> dict[str, list[BomEdge]]:
    """constituent_item_id -> list of parent USED_IN edges."""
    rows = session.run(
        """
        MATCH (c:Item)-[r:USED_IN]->(p:Item)
        RETURN c.id AS constituent_id, p.id AS parent_id, r.quantity AS quantity, r.fact_id AS fact_id
        """
    )
    adj: dict[str, list[BomEdge]] = defaultdict(list)
    for row in rows:
        adj[row["constituent_id"]].append(
            BomEdge(parent_id=row["parent_id"], quantity=row["quantity"], fact_id=row["fact_id"])
        )
    return adj


def load_order_required_items(session: Session, order_ids: list[str]) -> dict[str, set[str]]:
    """order_id -> set of ordered item ids (REQUIRED_BY inverse)."""
    if not order_ids:
        return {}
    rows = session.run(
        """
        MATCH (i:Item)-[:REQUIRED_BY]->(o:Order)
        WHERE o.id IN $order_ids
        RETURN o.id AS order_id, i.id AS item_id
        """,
        order_ids=order_ids,
    )
    out: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        out[row["order_id"]].add(row["item_id"])
    return out


def load_incident_starts(
    session: Session, incident_id: str
) -> list[tuple[str, str, str | None, str | None]]:
    """Return (facility_id, produced_item_id, affects_fact_id, produces_fact_id)."""
    rows = session.run(
        """
        MATCH (inc:Incident {id: $incident_id})-[ra:AFFECTS]->(f:Facility)
              -[rp:PRODUCES]->(item:Item)
        RETURN f.id AS facility_id, item.id AS item_id,
               ra.fact_id AS affects_fact_id, rp.fact_id AS produces_fact_id
        ORDER BY facility_id, item_id
        """,
        incident_id=incident_id,
    )
    return [
        (r["facility_id"], r["item_id"], r["affects_fact_id"], r["produces_fact_id"])
        for r in rows
    ]


def _edge_map(adj: dict[str, list[BomEdge]]) -> dict[tuple[str, str], BomEdge]:
    m: dict[tuple[str, str], BomEdge] = {}
    for src, edges in adj.items():
        for e in edges:
            m[(src, e.parent_id)] = e
    return m


def shortest_bom_paths_to_items(
    *,
    starts: list[str],
    targets: set[str],
    adj: dict[str, list[BomEdge]],
    max_depth: int,
    max_paths_per_target: int = 1,
) -> dict[str, list[list[str]]]:
    """Multi-source BFS over USED_IN (component → parent).

    Returns target_item_id -> list of item-id paths (including start), shortest-first.
    Depth 0: start item is itself a target.
    """
    if max_depth < 0:
        raise ValueError("max_depth must be >= 0")
    results: dict[str, list[list[str]]] = defaultdict(list)
    # state: (node, path_nodes)
    q: deque[tuple[str, list[str]]] = deque()
    # Visit key (node, frozenset optional) — for first path use node-only visited from each start
    # Collect up to k paths per target with simple path uniqueness
    seen_paths: dict[str, set[tuple[str, ...]]] = defaultdict(set)

    for start in sorted(starts):
        q.append((start, [start]))
    # Global visited for first-hop exploration efficiency: allow revisiting for k>1 via second pass
    visited_depth: dict[str, int] = {}

    while q:
        node, path = q.popleft()
        depth = len(path) - 1
        if node in targets:
            key = tuple(path)
            if key not in seen_paths[node] and len(results[node]) < max_paths_per_target:
                seen_paths[node].add(key)
                results[node].append(path)
        if depth >= max_depth:
            continue
        for edge in adj.get(node, []):
            nxt = edge.parent_id
            if nxt in path:  # avoid cycles
                continue
            prev = visited_depth.get(nxt)
            # Allow equal-depth alternatives when collecting multiple paths
            if prev is not None and prev < depth + 1 and max_paths_per_target <= 1:
                continue
            if prev is not None and prev < depth + 1 and len(results.get(nxt, [])) >= max_paths_per_target:
                # still may need nxt as intermediate — only skip if strictly deeper revisit
                if prev < depth + 1:
                    continue
            visited_depth[nxt] = depth + 1 if prev is None else min(prev, depth + 1)
            q.append((nxt, path + [nxt]))

    # Ensure depth-0 targets that are starts
    for start in starts:
        if start in targets and not results[start]:
            results[start].append([start])
    return results


def build_exposure_path(
    *,
    incident_id: str,
    facility_id: str,
    produced_item_id: str,
    bom_item_path: list[str],
    order_id: str,
    customer_id: str | None,
    affects_fact_id: str | None,
    produces_fact_id: str | None,
    edge_lookup: dict[tuple[str, str], BomEdge],
    required_by_fact_id: str | None = None,
    places_fact_id: str | None = None,
    path_index: int = 0,
) -> RetrievedPath:
    """Assemble Incident→…→Order(→Customer) path hops."""
    node_ids = [incident_id, facility_id] + list(bom_item_path) + [order_id]
    node_types = ["Incident", "Facility"] + ["Item"] * len(bom_item_path) + ["Order"]
    hops: list[PathHop] = [
        PathHop(
            from_id=incident_id,
            from_type="Incident",
            to_id=facility_id,
            to_type="Facility",
            relationship_type="AFFECTS",
            fact_id=affects_fact_id or relational_fact_id("AFFECTS", incident_id, facility_id),
        ),
        PathHop(
            from_id=facility_id,
            from_type="Facility",
            to_id=produced_item_id,
            to_type="Item",
            relationship_type="PRODUCES",
            fact_id=produces_fact_id
            or relational_fact_id("PRODUCES", facility_id, produced_item_id),
        ),
    ]
    for a, b in zip(bom_item_path, bom_item_path[1:]):
        edge = edge_lookup.get((a, b))
        hops.append(
            PathHop(
                from_id=a,
                from_type="Item",
                to_id=b,
                to_type="Item",
                relationship_type="USED_IN",
                relationship_attributes={"quantity": edge.quantity} if edge else {},
                fact_id=(edge.fact_id if edge else None)
                or relational_fact_id("USED_IN", a, b),
            )
        )
    ordered_item = bom_item_path[-1]
    hops.append(
        PathHop(
            from_id=ordered_item,
            from_type="Item",
            to_id=order_id,
            to_type="Order",
            relationship_type="REQUIRED_BY",
            fact_id=required_by_fact_id
            or relational_fact_id("REQUIRED_BY", ordered_item, order_id),
        )
    )
    if customer_id:
        node_ids.append(customer_id)
        node_types.append("Customer")
        hops.append(
            PathHop(
                from_id=customer_id,
                from_type="Customer",
                to_id=order_id,
                to_type="Order",
                relationship_type="PLACES",
                traversal_direction="forward",
                fact_id=places_fact_id or relational_fact_id("PLACES", customer_id, order_id),
            )
        )
    bom_hops = max(0, len(bom_item_path) - 1)
    return RetrievedPath(
        path_id=f"path:{incident_id}:{order_id}:{facility_id}:{produced_item_id}:{path_index}",
        node_ids=node_ids,
        node_types=node_types,
        hops=hops,
        path_length=len(hops),
        bom_hops=bom_hops,
        explained_entity_id=order_id,
        start_facility_id=facility_id,
        start_produced_item_id=produced_item_id,
    )


def select_exposure_paths_for_orders(
    session: Session,
    *,
    incident_id: str,
    order_ids: list[str],
    max_bom_depth: int,
    max_paths_per_order: int,
    include_customers: bool = False,
    context: RetrievedContext | None = None,
) -> list[RetrievedPath]:
    """Deterministic explanatory paths for a subset of exposed orders."""
    starts = load_incident_starts(session, incident_id)
    if not starts or not order_ids:
        return []
    adj = load_bom_adjacency(session)
    edges = _edge_map(adj)
    order_items = load_order_required_items(session, order_ids)
    start_items = sorted({s[1] for s in starts})
    start_meta = {(s[0], s[1]): (s[2], s[3]) for s in starts}

    # Map each order to ordered items reachable from starts
    target_items = set()
    for oid in order_ids:
        target_items |= order_items.get(oid, set())

    paths_by_item = shortest_bom_paths_to_items(
        starts=start_items,
        targets=target_items,
        adj=adj,
        max_depth=max_bom_depth,
        max_paths_per_target=max(1, max_paths_per_order),
    )

    customer_by_order: dict[str, str] = {}
    if include_customers:
        rows = session.run(
            """
            MATCH (c:Customer)-[:PLACES]->(o:Order)
            WHERE o.id IN $order_ids
            RETURN o.id AS order_id, c.id AS customer_id
            ORDER BY order_id, customer_id
            """,
            order_ids=order_ids,
        )
        for r in rows:
            customer_by_order.setdefault(r["order_id"], r["customer_id"])

    selected: list[RetrievedPath] = []
    for order_id in sorted(order_ids):
        count = 0
        # Prefer shorter bom paths; stable order by start facility/item
        candidates: list[tuple[int, str, str, list[str]]] = []
        for item_id in sorted(order_items.get(order_id, ())):
            for bom_path in paths_by_item.get(item_id, []):
                start_item = bom_path[0]
                # Find a facility that produces this start item for the incident
                fac_options = sorted(
                    fid for (fid, iid), _ in start_meta.items() if iid == start_item
                )
                if not fac_options:
                    continue
                facility_id = fac_options[0]
                candidates.append((len(bom_path) - 1, facility_id, start_item, bom_path))
        candidates.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
        for bom_hops, facility_id, start_item, bom_path in candidates:
            if count >= max_paths_per_order:
                break
            af, pf = start_meta[(facility_id, start_item)]
            path = build_exposure_path(
                incident_id=incident_id,
                facility_id=facility_id,
                produced_item_id=start_item,
                bom_item_path=bom_path,
                order_id=order_id,
                customer_id=customer_by_order.get(order_id) if include_customers else None,
                affects_fact_id=af,
                produces_fact_id=pf,
                edge_lookup=edges,
                path_index=count,
            )
            selected.append(path)
            if context is not None:
                for hop in path.hops:
                    ensure_fact_ref(
                        session,
                        context,
                        predicate=hop.relationship_type,
                        subject_id=hop.from_id if hop.relationship_type != "PLACES" else hop.from_id,
                        object_id=hop.to_id,
                        fact_id=hop.fact_id,
                    )
            count += 1
    return selected


def select_dependency_paths(
    session: Session,
    *,
    item_id: str,
    dependent_ids: list[str],
    max_bom_depth: int,
    max_paths_per_entity: int,
    context: RetrievedContext | None = None,
) -> list[RetrievedPath]:
    """Shortest USED_IN paths from component to selected dependents."""
    adj = load_bom_adjacency(session)
    edges = _edge_map(adj)
    paths_by_item = shortest_bom_paths_to_items(
        starts=[item_id],
        targets=set(dependent_ids),
        adj=adj,
        max_depth=max_bom_depth,
        max_paths_per_target=max_paths_per_entity,
    )
    out: list[RetrievedPath] = []
    for dep in sorted(dependent_ids):
        for idx, bom_path in enumerate(paths_by_item.get(dep, [])[:max_paths_per_entity]):
            hops = []
            for a, b in zip(bom_path, bom_path[1:]):
                edge = edges.get((a, b))
                hops.append(
                    PathHop(
                        from_id=a,
                        from_type="Item",
                        to_id=b,
                        to_type="Item",
                        relationship_type="USED_IN",
                        relationship_attributes={"quantity": edge.quantity} if edge else {},
                        fact_id=(edge.fact_id if edge else None)
                        or relational_fact_id("USED_IN", a, b),
                    )
                )
            path = RetrievedPath(
                path_id=f"dep:{item_id}:{dep}:{idx}",
                node_ids=list(bom_path),
                node_types=["Item"] * len(bom_path),
                hops=hops,
                path_length=len(hops),
                bom_hops=len(hops),
                explained_entity_id=dep,
            )
            out.append(path)
            if context is not None:
                for hop in hops:
                    ensure_fact_ref(
                        session,
                        context,
                        predicate="USED_IN",
                        subject_id=hop.from_id,
                        object_id=hop.to_id,
                        fact_id=hop.fact_id,
                    )
    return out
