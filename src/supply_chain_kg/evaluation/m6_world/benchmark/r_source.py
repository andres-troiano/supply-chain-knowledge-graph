"""Independent R-source Dataset views and thin structural helpers for M6.1.

Does not use E3 reconstruction, L2 extractions, linking, or promotion outputs.
"""

from __future__ import annotations

import json
from pathlib import Path

from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.m5_world.coverage import SourceCoverageManifest
from supply_chain_kg.evaluation.reference_graph import (
    _bom_parents,
    _reachable_items,
    alternative_sources,
    customer_exposure,
    pending_order_exposure,
    single_source_items,
)
from supply_chain_kg.models import Dataset, OrderStatus, ProducesRecord

# Approved M6 runtime bound; reference computations use complete reachability at this depth.
M6_BOM_DEPTH = 10


def load_coverage(world_root: Path) -> SourceCoverageManifest:
    path = world_root / "reference" / "source_coverage_manifest.json"
    return SourceCoverageManifest.from_dict(json.loads(path.read_text(encoding="utf-8")))


def load_structured_r_source(world_root: Path) -> Dataset:
    """Observable structured R-source: reference world minus documentary-only coverage.

    Equivalent to generator coverage projection over independent reference entities/edges.
    Not the Stage B E3 reconstruction (which may quarantine ER rows).
    """
    reference = load_dataset(world_root / "reference" / "reference_world")
    coverage = load_coverage(world_root)
    drop_inc = set(coverage.documentary_only_incident_ids)
    drop_prod = set(coverage.documentary_only_produces)
    return Dataset(
        suppliers=list(reference.suppliers),
        facilities=list(reference.facilities),
        items=list(reference.items),
        customers=list(reference.customers),
        orders=list(reference.orders),
        incidents=[i for i in reference.incidents if i.id not in drop_inc],
        produces=[
            p
            for p in reference.produces
            if (p.facility_id, p.item_id) not in drop_prod
        ],
        used_in=list(reference.used_in),
        order_items=list(reference.order_items),
        incident_facilities=[
            a for a in reference.incident_facilities if a.incident_id not in drop_inc
        ],
    )


def _disposition_value(disposition: object) -> str:
    return str(getattr(disposition, "value", disposition))


def admissible_documentary_produces(world_root: Path) -> list[ProducesRecord]:
    """Eligible novel PRODUCES from independent annotation gold (not L2/construction)."""
    ann_dir = world_root / "reference" / "annotations"
    out: list[ProducesRecord] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted(ann_dir.glob("EDOC*.json")):
        bundle = load_annotation_bundle(path)
        eligible = {
            e.assertion_id
            for e in bundle.eligibility
            if _disposition_value(e.disposition) == "eligible_novel_fact"
        }
        for fact in bundle.canonical_facts:
            if _disposition_value(fact.predicate) != "PRODUCES":
                continue
            if not fact.is_novel:
                continue
            src = set(fact.source_assertion_ids or [])
            if not src or not (src & eligible):
                continue
            if not fact.subject_canonical_id or not fact.object_canonical_id:
                continue
            key = (fact.subject_canonical_id, fact.object_canonical_id)
            if key in seen:
                continue
            attrs = fact.relationship_attributes or {}
            if hasattr(attrs, "model_dump"):
                attrs = attrs.model_dump()
            lt = attrs.get("lead_time_days") if isinstance(attrs, dict) else None
            seen.add(key)
            out.append(
                ProducesRecord(
                    facility_id=fact.subject_canonical_id,
                    item_id=fact.object_canonical_id,
                    lead_time_days=lt,
                )
            )
    return out


def with_admissible_documentary_produces(
    structured: Dataset, world_root: Path
) -> Dataset:
    existing = {(p.facility_id, p.item_id) for p in structured.produces}
    extra = [
        p
        for p in admissible_documentary_produces(world_root)
        if (p.facility_id, p.item_id) not in existing
    ]
    return _with_extra_produces(structured, extra)


def with_specific_documentary_produces(
    structured: Dataset, produces: list[ProducesRecord]
) -> Dataset:
    """Admit only the named documentary PRODUCES edges (question-scoped)."""
    existing = {(p.facility_id, p.item_id) for p in structured.produces}
    extra = [p for p in produces if (p.facility_id, p.item_id) not in existing]
    return _with_extra_produces(structured, extra)


def _with_extra_produces(structured: Dataset, extra: list[ProducesRecord]) -> Dataset:
    return Dataset(
        suppliers=list(structured.suppliers),
        facilities=list(structured.facilities),
        items=list(structured.items),
        customers=list(structured.customers),
        orders=list(structured.orders),
        incidents=list(structured.incidents),
        produces=list(structured.produces) + list(extra),
        used_in=list(structured.used_in),
        order_items=list(structured.order_items),
        incident_facilities=list(structured.incident_facilities),
    )


def direct_constituents(dataset: Dataset, parent_item_id: str) -> list[str]:
    return sorted(
        {
            u.constituent_item_id
            for u in dataset.used_in
            if u.parent_item_id == parent_item_id
        }
    )


def transitive_parents(
    dataset: Dataset, item_id: str, *, max_depth: int = M6_BOM_DEPTH
) -> list[str]:
    parents = _bom_parents(dataset)
    reached = _reachable_items(item_id, parents, max_depth)
    return sorted(reached - {item_id})


def facility_production(dataset: Dataset, facility_id: str) -> list[str]:
    return sorted({p.item_id for p in dataset.produces if p.facility_id == facility_id})


def producer_facilities(dataset: Dataset, item_id: str) -> list[str]:
    return sorted({p.facility_id for p in dataset.produces if p.item_id == item_id})


def facility_pending_order_exposure(
    dataset: Dataset, facility_id: str, *, max_depth: int = M6_BOM_DEPTH
) -> list[str]:
    """Hypothetical exposure from disrupting all productions at a facility (no incident row)."""
    produced = {p.item_id for p in dataset.produces if p.facility_id == facility_id}
    parents = _bom_parents(dataset)
    exposed_items: set[str] = set()
    for item in produced:
        exposed_items |= _reachable_items(item, parents, max_depth)
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    return sorted(
        {
            row.order_id
            for row in dataset.order_items
            if row.order_id in pending and row.item_id in exposed_items
        }
    )


def produced_items_on_pending_orders(dataset: Dataset, facility_id: str) -> list[str]:
    produced = set(facility_production(dataset, facility_id))
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    pending_items = {
        row.item_id for row in dataset.order_items if row.order_id in pending
    }
    return sorted(produced & pending_items)


def pending_items_reachable_from_incident(
    dataset: Dataset,
    incident_id: str,
    *,
    max_depth: int = M6_BOM_DEPTH,
    finished_only: bool = False,
) -> list[str]:
    affected = {
        r.facility_id
        for r in dataset.incident_facilities
        if r.incident_id == incident_id
    }
    produced = {r.item_id for r in dataset.produces if r.facility_id in affected}
    parents = _bom_parents(dataset)
    reach: set[str] = set()
    for item in produced:
        reach |= _reachable_items(item, parents, max_depth)
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    pending_items = {
        row.item_id for row in dataset.order_items if row.order_id in pending
    }
    out = reach & pending_items
    if finished_only:
        finished = {
            i.id for i in dataset.items if str(i.category) == "finished_product"
            or getattr(i.category, "value", None) == "finished_product"
        }
        out &= finished
    return sorted(out)


def item_pending_order_dependencies(
    dataset: Dataset, item_id: str, *, max_depth: int = M6_BOM_DEPTH
) -> list[str]:
    parents = _bom_parents(dataset)
    reach = _reachable_items(item_id, parents, max_depth)
    pending = {o.id for o in dataset.orders if o.status == OrderStatus.PENDING}
    return sorted(
        {
            row.order_id
            for row in dataset.order_items
            if row.order_id in pending and row.item_id in reach
        }
    )


# Re-export Q4–Q7 for callers
__all_structural__ = [
    "pending_order_exposure",
    "customer_exposure",
    "alternative_sources",
    "single_source_items",
]
