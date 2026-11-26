"""Offline provenance consistency checks over constructed graph + provenance bundle.

Operates on CSV graph directories and a provenance bundle JSON. Does not require Neo4j
and does not hardcode world-specific record counts.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from supply_chain_kg.provenance.identity import relational_fact_id

# Graph CSV → (predicate, subject_col, object_col, optional_attr_col)
_EDGE_SPECS: tuple[tuple[str, str, str, str, str | None], ...] = (
    ("produces.csv", "PRODUCES", "facility_id", "item_id", "lead_time_days"),
    ("used_in.csv", "USED_IN", "constituent_item_id", "parent_item_id", "quantity"),
    ("order_items.csv", "REQUIRED_BY", "item_id", "order_id", "quantity"),
    ("orders.csv", "PLACES", "customer_id", "id", None),
    ("facilities.csv", "OPERATES", "supplier_id", "id", None),
    ("incident_facilities.csv", "AFFECTS", "incident_id", "facility_id", None),
)

_ACCEPTED_NOVEL_DISPOSITION = "eligible_novel_fact"
_ACCEPTED_MATERIALIZATION = frozenset({"accepted", "materialized", "promoted"})


@dataclass
class ProvenanceConsistencyReport:
    """Structured result of offline graph↔provenance checks."""

    n_expected_edges: int = 0
    n_facts: int = 0
    n_bindings: int = 0
    n_attribute_facts: int = 0
    missing_bindings: list[dict[str, Any]] = field(default_factory=list)
    missing_facts_for_bindings: list[str] = field(default_factory=list)
    endpoint_disagreements: list[dict[str, Any]] = field(default_factory=list)
    fact_id_disagreements: list[dict[str, Any]] = field(default_factory=list)
    extra_bindings: list[dict[str, Any]] = field(default_factory=list)
    attribute_mismatches: list[dict[str, Any]] = field(default_factory=list)
    novel_edges_without_accepted_support: list[dict[str, Any]] = field(default_factory=list)
    nonaccepted_only_positive_edges: list[dict[str, Any]] = field(default_factory=list)
    provenance_only_anchors: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(
            (
                self.missing_bindings,
                self.missing_facts_for_bindings,
                self.endpoint_disagreements,
                self.fact_id_disagreements,
                self.extra_bindings,
                self.attribute_mismatches,
                self.novel_edges_without_accepted_support,
                self.nonaccepted_only_positive_edges,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_bundle(bundle: Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(bundle, dict):
        return bundle
    return json.loads(Path(bundle).read_text(encoding="utf-8"))


def _load_edges(graph_dir: Path) -> list[tuple[str, str, str, dict[str, Any]]]:
    edges: list[tuple[str, str, str, dict[str, Any]]] = []
    for filename, predicate, subj_col, obj_col, attr_col in _EDGE_SPECS:
        path = graph_dir / filename
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                attrs: dict[str, Any] = {}
                if attr_col and attr_col in row and row[attr_col] not in (None, ""):
                    attrs[attr_col] = row[attr_col]
                edges.append((predicate, row[subj_col], row[obj_col], attrs))
    return edges


def _edge_keys(edges: list[tuple[str, str, str, dict[str, Any]]]) -> set[tuple[str, str, str]]:
    return {(p, s, o) for p, s, o, _ in edges}


def check_graph_provenance_consistency(
    *,
    graph_dir: Path | str,
    provenance_bundle: Path | str | dict[str, Any],
    base_graph_dir: Path | str | None = None,
) -> ProvenanceConsistencyReport:
    """Validate relationship bindings, attribute facts, and novel-edge promotion support.

    Parameters
    ----------
    graph_dir:
        Directory of canonical relationship CSVs (e.g. ``combined_graph/``).
    provenance_bundle:
        Path or loaded dict for the provenance bundle JSON.
    base_graph_dir:
        Optional structured-only graph used to identify documentary novel edges.
        When omitted, novel-edge promotion checks are skipped (noted).
    """
    gdir = Path(graph_dir)
    bundle = _load_bundle(provenance_bundle)
    report = ProvenanceConsistencyReport()

    facts = {f["fact_id"]: f for f in bundle.get("facts") or []}
    bindings_raw = bundle.get("relationship_fact_bindings") or []
    # Bindings are [fact_id, predicate, subject_id, object_id]
    bindings: list[tuple[str, str, str, str]] = []
    for b in bindings_raw:
        if isinstance(b, (list, tuple)) and len(b) >= 4:
            bindings.append((str(b[0]), str(b[1]), str(b[2]), str(b[3])))
        elif isinstance(b, dict):
            bindings.append(
                (
                    str(b["fact_id"]),
                    str(b.get("predicate") or b.get("relationship_type")),
                    str(b["subject_id"]),
                    str(b["object_id"]),
                )
            )
    binding_by_endpoints = {(pred, s, o): fid for fid, pred, s, o in bindings}
    binding_by_fid = {fid: (pred, s, o) for fid, pred, s, o in bindings}

    attr_by_owner: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for a in bundle.get("attribute_facts") or []:
        attr_by_owner[(a["owner_kind"], a["owner_id"], a["attribute_name"])].append(a)

    decisions = list(bundle.get("decisions") or [])
    edges = _load_edges(gdir)
    expected_keys = _edge_keys(edges)

    report.n_expected_edges = len(edges)
    report.n_facts = len(facts)
    report.n_bindings = len(bindings)
    report.n_attribute_facts = len(bundle.get("attribute_facts") or [])

    for pred, s, o, attrs in edges:
        expect_fid = relational_fact_id(pred, s, o)
        fid = binding_by_endpoints.get((pred, s, o))
        if fid is None:
            report.missing_bindings.append(
                {"predicate": pred, "subject_id": s, "object_id": o, "expected_fact_id": expect_fid}
            )
            continue
        if fid != expect_fid:
            report.fact_id_disagreements.append(
                {
                    "predicate": pred,
                    "subject_id": s,
                    "object_id": o,
                    "binding_fact_id": fid,
                    "expected_fact_id": expect_fid,
                }
            )
        fact = facts.get(fid)
        if fact is None:
            report.missing_facts_for_bindings.append(fid)
        elif (
            fact.get("predicate") != pred
            or fact.get("subject_id") != s
            or fact.get("object_id") != o
        ):
            report.endpoint_disagreements.append(
                {"fact_id": fid, "fact": fact, "edge": {"predicate": pred, "subject_id": s, "object_id": o}}
            )

        for attr_name, attr_val in attrs.items():
            afs = attr_by_owner.get(("fact", fid, attr_name), [])
            if not afs:
                report.attribute_mismatches.append(
                    {
                        "fact_id": fid,
                        "attribute_name": attr_name,
                        "canonical_value": attr_val,
                        "issue": "missing_attribute_fact",
                    }
                )
                continue
            vals = {str(a.get("value")) for a in afs}
            candidates = {str(attr_val)}
            try:
                candidates.add(str(int(float(attr_val))))
                candidates.add(str(float(attr_val)))
            except (TypeError, ValueError):
                pass
            if vals.isdisjoint(candidates):
                report.attribute_mismatches.append(
                    {
                        "fact_id": fid,
                        "attribute_name": attr_name,
                        "canonical_value": attr_val,
                        "attribute_fact_values": sorted(vals),
                        "issue": "value_mismatch",
                    }
                )

    for fid, pred, s, o in bindings:
        if (pred, s, o) not in expected_keys:
            report.extra_bindings.append(
                {"fact_id": fid, "predicate": pred, "subject_id": s, "object_id": o}
            )

    # Provenance-only anchors: CanonicalFact without a positive edge binding.
    for fid, fact in facts.items():
        if fid not in binding_by_fid:
            report.provenance_only_anchors.append(
                {
                    "fact_id": fid,
                    "predicate": fact.get("predicate"),
                    "subject_id": fact.get("subject_id"),
                    "object_id": fact.get("object_id"),
                }
            )

    if base_graph_dir is None:
        report.notes.append(
            "base_graph_dir not provided; skipped novel-edge promotion and non-accepted-only checks."
        )
        return report

    base_edges = _edge_keys(_load_edges(Path(base_graph_dir)))
    novel = [
        (pred, s, o)
        for pred, s, o, _ in edges
        if pred in {"PRODUCES", "AFFECTS"} and (pred, s, o) not in base_edges
    ]
    report.notes.append(f"novel_produces_or_affects_vs_base={len(novel)}")

    for pred, s, o in novel:
        fid = relational_fact_id(pred, s, o)
        supporting = [
            d
            for d in decisions
            if d.get("fact_id") == fid
            and d.get("disposition") == _ACCEPTED_NOVEL_DISPOSITION
            and (
                d.get("materialization_status") in _ACCEPTED_MATERIALIZATION
                or d.get("eligible_for_materialization") is True
            )
        ]
        if not supporting:
            report.novel_edges_without_accepted_support.append(
                {"predicate": pred, "subject_id": s, "object_id": o, "fact_id": fid}
            )

    non_accept_dispositions = {
        "negative_assertion",
        "planned_or_conditional",
        "attribute_conflict",
        "unresolved_entity",
        "possible_only",
        "rejected_or_unendorsed",
        "ambiguous_entity",
        "historical_not_current",
    }
    for d in decisions:
        if d.get("disposition") not in non_accept_dispositions:
            continue
        fid = d.get("fact_id")
        if not fid or fid not in facts:
            continue
        fact = facts[fid]
        key = (fact.get("predicate"), fact.get("subject_id"), fact.get("object_id"))
        if key not in expected_keys:
            continue
        if key in base_edges:
            continue
        if any(
            x.get("fact_id") == fid and x.get("disposition") == _ACCEPTED_NOVEL_DISPOSITION
            for x in decisions
        ):
            continue
        report.nonaccepted_only_positive_edges.append(
            {
                "decision_uid": d.get("decision_uid"),
                "disposition": d.get("disposition"),
                "fact_id": fid,
                "predicate": fact.get("predicate"),
                "subject_id": fact.get("subject_id"),
                "object_id": fact.get("object_id"),
            }
        )

    report.notes.append(
        "provenance_only_anchors_are_informational="
        f"{len(report.provenance_only_anchors)}; "
        "they must not be treated as positive canonical relationships."
    )
    report.notes.append(
        "decision_disposition_counts="
        + json.dumps(dict(Counter(d.get("disposition") for d in decisions)))
    )
    return report
