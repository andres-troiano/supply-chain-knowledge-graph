"""Independent Python reference calculations over a canonical Dataset.

Used for downstream evaluation ground truth. Does not invoke production Cypher.
Semantics mirror M1 Q4–Q7 traversal rules.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from supply_chain_kg.models import Dataset, OrderStatus


@dataclass(frozen=True)
class EvidencePath:
    incident_id: str
    facility_id: str
    directly_affected_item_id: str
    bom_path_item_ids: tuple[str, ...]
    ordered_item_id: str
    order_id: str
    customer_id: str


def _bom_parents(dataset: Dataset) -> dict[str, list[tuple[str, float]]]:
    adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for row in dataset.used_in:
        adj[row.constituent_item_id].append((row.parent_item_id, row.quantity))
    return adj


def _reachable_items(start: str, parents: dict[str, list[tuple[str, float]]], max_depth: int) -> set[str]:
    """Items reachable via USED_IN*0..max_depth including the start item (depth 0)."""
    reached = {start}
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        node, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for parent, _ in parents.get(node, []):
            if parent not in reached:
                reached.add(parent)
                queue.append((parent, depth + 1))
            elif parent in reached:
                # still explore alternative depths? keep simple BFS first-visit
                pass
    return reached


def _all_bom_paths(
    start: str,
    target_set: set[str],
    parents: dict[str, list[tuple[str, float]]],
    max_depth: int,
) -> list[list[str]]:
    """All USED_IN paths from start to any ordered item within max_depth (incl depth 0)."""
    paths: list[list[str]] = []

    def dfs(node: str, path: list[str]) -> None:
        if node in target_set:
            paths.append(list(path))
        if len(path) - 1 >= max_depth:
            return
        for parent, _ in parents.get(node, []):
            if parent in path:
                continue
            path.append(parent)
            dfs(parent, path)
            path.pop()

    dfs(start, [start])
    return paths


def pending_order_exposure(dataset: Dataset, incident_id: str, max_depth: int = 10) -> list[str]:
    incident_ids = {i.id for i in dataset.incidents}
    if incident_id not in incident_ids:
        return []
    affected_facilities = {
        r.facility_id for r in dataset.incident_facilities if r.incident_id == incident_id
    }
    produced = {
        r.item_id for r in dataset.produces if r.facility_id in affected_facilities
    }
    parents = _bom_parents(dataset)
    exposed_items: set[str] = set()
    for item in produced:
        exposed_items |= _reachable_items(item, parents, max_depth)

    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    exposed_orders: set[str] = set()
    for row in dataset.order_items:
        if row.order_id in pending and row.item_id in exposed_items:
            exposed_orders.add(row.order_id)
    return sorted(exposed_orders)


def customer_exposure(
    dataset: Dataset, incident_id: str, max_depth: int = 10
) -> tuple[list[str], list[EvidencePath]]:
    incident_ids = {i.id for i in dataset.incidents}
    if incident_id not in incident_ids:
        return [], []

    affected_facilities = {
        r.facility_id for r in dataset.incident_facilities if r.incident_id == incident_id
    }
    produces_by_fac: dict[str, list[str]] = defaultdict(list)
    for r in dataset.produces:
        produces_by_fac[r.facility_id].append(r.item_id)

    order_customer = {o.id: o.customer_id for o in dataset.orders}
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    items_by_order: dict[str, list[str]] = defaultdict(list)
    for row in dataset.order_items:
        items_by_order[row.order_id].append(row.item_id)

    parents = _bom_parents(dataset)
    evidence: list[EvidencePath] = []
    customers: set[str] = set()

    for facility_id in sorted(affected_facilities):
        for affected_item in sorted(produces_by_fac.get(facility_id, [])):
            for order_id in sorted(pending):
                ordered_items = items_by_order.get(order_id, [])
                target_set = set(ordered_items)
                for path in _all_bom_paths(affected_item, target_set, parents, max_depth):
                    ordered_item = path[-1]
                    if ordered_item not in target_set:
                        continue
                    customer_id = order_customer[order_id]
                    customers.add(customer_id)
                    evidence.append(
                        EvidencePath(
                            incident_id=incident_id,
                            facility_id=facility_id,
                            directly_affected_item_id=affected_item,
                            bom_path_item_ids=tuple(path),
                            ordered_item_id=ordered_item,
                            order_id=order_id,
                            customer_id=customer_id,
                        )
                    )

    evidence_sorted = sorted(
        evidence,
        key=lambda e: (
            e.customer_id,
            e.order_id,
            e.ordered_item_id,
            e.facility_id,
            e.directly_affected_item_id,
            e.bom_path_item_ids,
        ),
    )
    return sorted(customers), evidence_sorted


def alternative_sources(dataset: Dataset, incident_id: str) -> dict[str, list[str]]:
    affected_facilities = {
        r.facility_id for r in dataset.incident_facilities if r.incident_id == incident_id
    }
    directly_exposed = {
        r.item_id for r in dataset.produces if r.facility_id in affected_facilities
    }
    producers: dict[str, set[str]] = defaultdict(set)
    for r in dataset.produces:
        producers[r.item_id].add(r.facility_id)
    result: dict[str, list[str]] = {}
    for item_id in sorted(directly_exposed):
        alts = sorted(producers[item_id] - affected_facilities)
        result[item_id] = alts
    return result


def single_source_items(dataset: Dataset) -> list[str]:
    producers: dict[str, set[str]] = defaultdict(set)
    for r in dataset.produces:
        producers[r.item_id].add(r.facility_id)
    return sorted(iid for iid, facs in producers.items() if len(facs) == 1)


def evidence_path_key(path: EvidencePath) -> tuple:
    return (
        path.incident_id,
        path.facility_id,
        path.directly_affected_item_id,
        path.bom_path_item_ids,
        path.ordered_item_id,
        path.order_id,
        path.customer_id,
    )


def evidence_from_query_row(row: dict) -> EvidencePath:
    return EvidencePath(
        incident_id=row["incident_id"],
        facility_id=row["facility_id"],
        directly_affected_item_id=row["directly_affected_item_id"],
        bom_path_item_ids=tuple(row["bom_path_item_ids"]),
        ordered_item_id=row["ordered_item_id"],
        order_id=row["order_id"],
        customer_id=row["customer_id"],
    )
