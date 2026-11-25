"""Topology analysis and optional deterministic BOM enrichment for M5.0.

Historical ``generate_world`` behaviour is unchanged. Enrichment is applied only
to the M5.0 world after generation, and must keep ERP BOM / ground-truth facts
consistent with the canonical dataset.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from random import Random
from typing import Any

from supply_chain_kg.evaluation.generator import GeneratedWorld
from supply_chain_kg.evaluation.ground_truth import RelationshipFact
from supply_chain_kg.evaluation.m5_world.config import TOPOLOGY_EXTENSION_VERSION
from supply_chain_kg.integration.source_models import ERPBomLine
from supply_chain_kg.models import (
    Dataset,
    ItemCategory,
    OrderItemRecord,
    OrderStatus,
    UsedInRecord,
)
from supply_chain_kg.validation import validate_dataset


@dataclass
class TopologyStats:
    """Structural statistics for a Dataset (reference or reconstructed)."""

    n_suppliers: int
    n_facilities: int
    n_items: int
    n_customers: int
    n_orders: int
    n_incidents: int
    n_produces: int
    n_used_in: int
    n_order_items: int
    n_affects: int
    max_bom_depth: int
    bom_depth_histogram: dict[str, int]
    ordered_products_by_upstream_depth: dict[str, int]
    incident_to_order_path_length_histogram: dict[str, int]
    n_parents_with_branching: int
    n_shared_components: int
    max_children_per_parent: int
    max_parents_per_constituent: int
    n_diamond_pairs: int
    n_multi_path_item_order_pairs: int
    n_single_sourced_items: int
    n_multi_sourced_items: int
    n_zero_producer_items: int
    exposure_pending_orders: list[int]
    exposure_distinct_cardinalities: int
    exposure_zero_incidents: int
    exposure_min: int
    exposure_max: int
    n_multi_facility_incidents: int
    examples: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parents(dataset: Dataset) -> dict[str, set[str]]:
    parents: dict[str, set[str]] = defaultdict(set)
    for u in dataset.used_in:
        parents[u.constituent_item_id].add(u.parent_item_id)
    return parents


def _children(dataset: Dataset) -> dict[str, set[str]]:
    children: dict[str, set[str]] = defaultdict(set)
    for u in dataset.used_in:
        children[u.parent_item_id].add(u.constituent_item_id)
    return children


def _dependents(start: str, parents: dict[str, set[str]]) -> set[str]:
    out: set[str] = set()
    stack = [start]
    while stack:
        n = stack.pop()
        for p in parents.get(n, ()):
            if p not in out:
                out.add(p)
                stack.append(p)
    return out


def _max_upward_depth(start: str, parents: dict[str, set[str]]) -> int:
    best = 0
    stack = [(start, 0)]
    seen: set[tuple[str, int]] = set()
    while stack:
        n, d = stack.pop()
        if (n, d) in seen:
            continue
        seen.add((n, d))
        best = max(best, d)
        for p in parents.get(n, ()):
            stack.append((p, d + 1))
    return best


def _count_paths(src: str, dst: str, parents: dict[str, set[str]], *, limit: int = 50) -> int:
    """Count distinct upward paths from src to dst (USED_IN direction)."""
    count = 0

    def dfs(node: str, visited: set[str]) -> None:
        nonlocal count
        if count >= limit:
            return
        if node == dst and visited:
            count += 1
            return
        for p in parents.get(node, ()):
            if p in visited:
                continue
            visited.add(p)
            dfs(p, visited)
            visited.remove(p)

    dfs(src, set())
    return count


def _diamond_pairs(parents: dict[str, set[str]]) -> int:
    """Count (component, ancestor) pairs with ≥2 distinct upward paths."""
    n = 0
    for c, ps in parents.items():
        if not ps:
            continue
        ancestors = _dependents(c, parents)
        for a in ancestors:
            if _count_paths(c, a, parents, limit=3) >= 2:
                n += 1
                if n >= 200:
                    return n
    return n


def analyze_topology(dataset: Dataset) -> TopologyStats:
    parents = _parents(dataset)
    children = _children(dataset)
    finished = {i.id for i in dataset.items if i.category == ItemCategory.FINISHED_PRODUCT}
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    item_orders: dict[str, set[str]] = defaultdict(set)
    for oi in dataset.order_items:
        if oi.order_id in pending:
            item_orders[oi.item_id].add(oi.order_id)

    depths = [_max_upward_depth(i.id, parents) for i in dataset.items]
    depth_hist = Counter(str(d) for d in depths)
    max_depth = max(depths) if depths else 0

    ordered_depth_buckets = Counter()
    ordered_examples: dict[str, str] = {}
    for oid in sorted(pending):
        items = [oi.item_id for oi in dataset.order_items if oi.order_id == oid]
        # upstream depth of ordered item: how deep its BOM goes downward
        # For "dependency depth of ordered product", use max child-chain into the product
        # Approximated as max upward depth among constituents that reach this product.
        best = 0
        for iid in items:
            # depth as longest path into this finished item from any leaf through USED_IN
            # Reverse: find constituents that can reach iid
            for c in list(parents.keys()) + [iid]:
                if iid in _dependents(c, parents) or c == iid:
                    # path length from c to iid
                    # use max upward from constituents of iid recursively
                    pass
            # simpler: max depth among all nodes that have iid as ancestor
            for node in [x.id for x in dataset.items]:
                if iid in _dependents(node, parents):
                    # distance node -> iid
                    # BFS
                    dist = _shortest_up(node, iid, parents)
                    if dist is not None:
                        best = max(best, dist)
        if best <= 1:
            bucket = "shallow_0_1"
        elif best <= 3:
            bucket = "intermediate_2_3"
        else:
            bucket = "deep_4_plus"
        ordered_depth_buckets[bucket] += 1
        if bucket not in ordered_examples and items:
            ordered_examples[bucket] = oid

    # Incident exposure + path lengths
    fac_items: dict[str, set[str]] = defaultdict(set)
    for p in dataset.produces:
        fac_items[p.facility_id].add(p.item_id)
    inc_facs: dict[str, set[str]] = defaultdict(set)
    for a in dataset.incident_facilities:
        inc_facs[a.incident_id].add(a.facility_id)

    exposures: list[int] = []
    path_len_hist: Counter[str] = Counter()
    low_ex = mid_ex = high_ex = None
    zero_ex = None
    for inc in dataset.incidents:
        exposed: set[str] = set()
        for fac in inc_facs[inc.id]:
            for itm in fac_items[fac]:
                reach = {itm} | _dependents(itm, parents)
                for r in reach:
                    for oid in item_orders.get(r, ()):
                        exposed.add(oid)
                        # hops: AFFECTS + PRODUCES + BOM* + REQUIRED_BY ≈ 2 + bom + 1
                        bom = _shortest_up(itm, r, parents) if r != itm else 0
                        if bom is None:
                            bom = 0
                        total = 3 + bom  # affects, produces, required_by + bom
                        path_len_hist[str(total)] += 1
        n_exp = len(exposed)
        exposures.append(n_exp)
        if n_exp == 0 and zero_ex is None:
            zero_ex = inc.id
        elif 1 <= n_exp <= 10 and low_ex is None:
            low_ex = inc.id
        elif 11 <= n_exp <= 40 and mid_ex is None:
            mid_ex = inc.id
        elif n_exp > 40 and high_ex is None:
            high_ex = inc.id

    prod_count = Counter(p.item_id for p in dataset.produces)
    single = sum(1 for v in prod_count.values() if v == 1)
    multi = sum(1 for v in prod_count.values() if v > 1)
    zero_prod = sum(1 for i in dataset.items if i.id not in prod_count)

    branching_parents = sum(1 for kids in children.values() if len(kids) > 1)
    shared = sum(1 for ps in parents.values() if len(ps) > 1)
    diamonds = _diamond_pairs(parents)

    # multi-path item->ordered-ancestor
    multi_path = 0
    for c, ps in parents.items():
        ancestors = _dependents(c, parents)
        for a in ancestors:
            if a in item_orders and _count_paths(c, a, parents, limit=3) >= 2:
                multi_path += 1
                if multi_path >= 100:
                    break
        if multi_path >= 100:
            break

    examples: dict[str, Any] = {
        "zero_exposure_incident": zero_ex,
        "low_exposure_incident": low_ex,
        "mid_exposure_incident": mid_ex,
        "high_exposure_incident": high_ex,
        "ordered_depth_examples": ordered_examples,
        "single_sourced_item": next(
            (iid for iid, c in prod_count.items() if c == 1), None
        ),
        "multi_sourced_item": next(
            (iid for iid, c in prod_count.items() if c > 1), None
        ),
        "shared_component": next(
            (cid for cid, ps in parents.items() if len(ps) > 1), None
        ),
    }

    notes: list[str] = []
    if max_depth < 4:
        notes.append("max_bom_depth_below_4")
    if diamonds < 10:
        notes.append("few_diamond_bom_patterns")
    if multi_path < 5:
        notes.append("few_converging_paths_to_orders")
    if ordered_depth_buckets.get("deep_4_plus", 0) < 5:
        notes.append("few_deep_ordered_dependencies")
    if len(set(exposures)) < 8:
        notes.append("low_exposure_cardinality_diversity")

    return TopologyStats(
        n_suppliers=len(dataset.suppliers),
        n_facilities=len(dataset.facilities),
        n_items=len(dataset.items),
        n_customers=len(dataset.customers),
        n_orders=len(dataset.orders),
        n_incidents=len(dataset.incidents),
        n_produces=len(dataset.produces),
        n_used_in=len(dataset.used_in),
        n_order_items=len(dataset.order_items),
        n_affects=len(dataset.incident_facilities),
        max_bom_depth=max_depth,
        bom_depth_histogram=dict(sorted(depth_hist.items(), key=lambda x: int(x[0]))),
        ordered_products_by_upstream_depth=dict(ordered_depth_buckets),
        incident_to_order_path_length_histogram=dict(
            sorted(path_len_hist.items(), key=lambda x: int(x[0]))
        ),
        n_parents_with_branching=branching_parents,
        n_shared_components=shared,
        max_children_per_parent=max((len(v) for v in children.values()), default=0),
        max_parents_per_constituent=max((len(v) for v in parents.values()), default=0),
        n_diamond_pairs=diamonds,
        n_multi_path_item_order_pairs=multi_path,
        n_single_sourced_items=single,
        n_multi_sourced_items=multi,
        n_zero_producer_items=zero_prod,
        exposure_pending_orders=sorted(exposures),
        exposure_distinct_cardinalities=len(set(exposures)),
        exposure_zero_incidents=sum(1 for e in exposures if e == 0),
        exposure_min=min(exposures) if exposures else 0,
        exposure_max=max(exposures) if exposures else 0,
        n_multi_facility_incidents=sum(
            1 for iid, facs in inc_facs.items() if len(facs) > 1
        ),
        examples=examples,
        notes=notes,
    )


def _shortest_up(src: str, dst: str, parents: dict[str, set[str]]) -> int | None:
    if src == dst:
        return 0
    q = [(src, 0)]
    seen = {src}
    while q:
        n, d = q.pop(0)
        for p in parents.get(n, ()):
            if p in seen:
                continue
            if p == dst:
                return d + 1
            seen.add(p)
            q.append((p, d + 1))
    return None


def needs_topology_extension(stats: TopologyStats) -> bool:
    """True when structural diversity is too weak for GraphRAG demos."""
    return (
        "few_diamond_bom_patterns" in stats.notes
        or "few_converging_paths_to_orders" in stats.notes
        or "few_deep_ordered_dependencies" in stats.notes
        or stats.max_bom_depth < 4
        or stats.n_multi_path_item_order_pairs < 5
        or stats.n_diamond_pairs < 10
    )


def enrich_topology(world: GeneratedWorld, *, seed: int, n_families: int = 12) -> tuple[GeneratedWorld, dict[str, Any]]:
    """Add deterministic diamond / deep BOM families connected to ordered products.

    Extends canonical USED_IN, ERP BOM lines, and ground-truth USED_IN facts.
    Does not invent new entity types. Preserves acyclicity (lower index → higher).
    """
    rng = Random(seed)
    ds = Dataset.model_validate(deepcopy(world.canonical.model_dump(mode="json")))
    prefix = world.config.id_prefix
    items_by_id = {i.id: i for i in ds.items}
    finished = [
        i for i in ds.items if i.category == ItemCategory.FINISHED_PRODUCT
    ]
    components = [
        i
        for i in ds.items
        if i.category in {ItemCategory.COMPONENT, ItemCategory.RAW_MATERIAL}
    ]
    subassemblies = [
        i for i in ds.items if i.category == ItemCategory.SUBASSEMBLY
    ]
    if len(finished) < n_families or len(components) < n_families * 2 or len(subassemblies) < n_families * 2:
        return world, {
            "applied": False,
            "reason": "insufficient_items_for_families",
            "version": TOPOLOGY_EXTENSION_VERSION,
        }

    existing = {
        (u.constituent_item_id, u.parent_item_id) for u in ds.used_in
    }
    added: list[tuple[str, str, float]] = []
    family_meta: list[dict[str, Any]] = []

    # Prefer finished products that appear on pending orders
    pending = {o.id for o in ds.orders if o.status == OrderStatus.PENDING}
    ordered_finished = []
    for oi in ds.order_items:
        if oi.order_id in pending and items_by_id[oi.item_id].category == ItemCategory.FINISHED_PRODUCT:
            if oi.item_id not in ordered_finished:
                ordered_finished.append(oi.item_id)
    targets = ordered_finished[:n_families]
    while len(targets) < n_families:
        fid = rng.choice(finished).id
        if fid not in targets:
            targets.append(fid)

    def _idx(item_id: str) -> int:
        return int(item_id.split("-")[-1])

    def try_add(c: str, p: str, qty: float = 1.0) -> bool:
        # Acyclicity: only allow edges where constituent numeric index < parent index
        try:
            if _idx(c) >= _idx(p):
                return False
        except ValueError:
            return False
        edge = (c, p)
        if edge in existing:
            return False
        existing.add(edge)
        ds.used_in.append(
            UsedInRecord(constituent_item_id=c, parent_item_id=p, quantity=qty)
        )
        added.append((c, p, qty))
        return True

    used_comp: set[str] = set()
    used_sub: set[str] = set()
    for fam_i, finished_id in enumerate(targets):
        # Diamond feeding an ordered finished product:
        #   raw -> shared -> sub_a -> finished
        #                 -> sub_b -> finished
        fin_i = _idx(finished_id)
        cand_subs = [
            s.id
            for s in subassemblies
            if s.id not in used_sub and _idx(s.id) < fin_i
        ]
        cand_comps = [
            c.id
            for c in components
            if c.id not in used_comp and _idx(c.id) < fin_i - 2
        ]
        rng.shuffle(cand_subs)
        rng.shuffle(cand_comps)
        if len(cand_subs) < 2 or len(cand_comps) < 2:
            family_meta.append(
                {
                    "family_index": fam_i,
                    "finished_id": finished_id,
                    "edges_added": 0,
                    "skipped": "insufficient_lower_index_items",
                }
            )
            continue
        sub_a, sub_b = cand_subs[0], cand_subs[1]
        # shared and raw must be below both subs
        max_sub = max(_idx(sub_a), _idx(sub_b))
        lower_comps = [c for c in cand_comps if _idx(c) < max_sub]
        if len(lower_comps) < 2:
            family_meta.append(
                {
                    "family_index": fam_i,
                    "finished_id": finished_id,
                    "edges_added": 0,
                    "skipped": "insufficient_components_below_subs",
                }
            )
            continue
        shared, raw = lower_comps[0], lower_comps[1]
        if _idx(raw) >= _idx(shared):
            raw, shared = shared, raw
        used_sub.update({sub_a, sub_b})
        used_comp.update({shared, raw})
        ok = [
            try_add(raw, shared, 2.0),
            try_add(shared, sub_a, 1.0),
            try_add(shared, sub_b, 1.0),
            try_add(sub_a, finished_id, 1.0),
            try_add(sub_b, finished_id, 1.0),
        ]
        family_meta.append(
            {
                "family_index": fam_i,
                "finished_id": finished_id,
                "raw": raw,
                "shared": shared,
                "sub_a": sub_a,
                "sub_b": sub_b,
                "edges_added": sum(1 for x in ok if x),
            }
        )

    # Ensure a few deep chains still reach additional ordered products
    validate_dataset(ds).raise_if_invalid()

    # Sync ERP BOM
    sources = world.sources.model_copy(deep=True)
    sources.erp.bom = [
        ERPBomLine(
            constituent_item_code=u.constituent_item_id,
            parent_item_code=u.parent_item_id,
            quantity=u.quantity,
        )
        for u in ds.used_in
    ]

    # Sync ground-truth USED_IN facts (replace USED_IN entries)
    gt = deepcopy(world.ground_truth)
    gt.reference_dataset = ds
    other_rels = [
        r for r in gt.in_scope_relationships if r.relationship_type != "USED_IN"
    ]
    used_rels = [
        RelationshipFact(
            relationship_type="USED_IN",
            start_label="Item",
            start_id=u.constituent_item_id,
            end_label="Item",
            end_id=u.parent_item_id,
            properties={"quantity": u.quantity},
            source_origin="erp",
            depends_on_er=False,
        )
        for u in ds.used_in
    ]
    gt.in_scope_relationships = other_rels + used_rels
    gt.notes = (
        (gt.notes or "")
        + f" | topology_extension={TOPOLOGY_EXTENSION_VERSION} added_edges={len(added)}"
    ).strip(" |")

    meta = dict(world.metadata)
    meta["topology_extension"] = {
        "version": TOPOLOGY_EXTENSION_VERSION,
        "seed": seed,
        "n_families": n_families,
        "edges_added": len(added),
        "families": family_meta,
        "applied": True,
    }
    meta["counts"] = {
        **meta.get("counts", {}),
        "used_in": len(ds.used_in),
    }

    new_world = GeneratedWorld(
        config=world.config,
        canonical=ds,
        sources=sources,
        ground_truth=gt,
        metadata=meta,
    )
    return new_world, meta["topology_extension"]
