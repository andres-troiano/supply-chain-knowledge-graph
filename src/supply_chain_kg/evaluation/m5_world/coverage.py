"""Source coverage manifest for the M5.0 world.

The structured enterprise sources (procurement / risk) are deliberately made
*incomplete* with respect to the reference graph. Some facts are observable
only through documents ("documentary-only"), some are observable in both
structured sources and documents ("corroboration"), and the rest are
structured-only. The reference dataset in ``ground_truth`` is never modified.

Withholding rules
-----------------
* Documentary-only incidents: the whole ``RiskIncident`` and every
  ``RiskIncidentImpact`` for that incident are removed from ``sources.risk``.
* Documentary-only PRODUCES: every ``ProcurementSourcing`` row whose opaque
  ``site_id`` resolves (through the evaluation identity mappings) to the
  withheld facility and whose ``item_code`` equals the withheld item is removed.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from random import Random
from typing import Any

from supply_chain_kg.entity_resolution.models import EntityType, SourceSystem
from supply_chain_kg.evaluation.generator import GeneratedWorld
from supply_chain_kg.models import Dataset

COVERAGE_VERSION = "m5.0-coverage-1.0.0"


@dataclass
class SourceCoverageManifest:
    """Which reference facts are withheld from / shared with structured sources."""

    version: str
    seed: int
    documentary_only_produces: list[tuple[str, str]]  # facility_id, item_id
    documentary_only_incident_ids: list[str]  # whole reference incidents withheld from risk
    corroboration_produces: list[tuple[str, str]]
    structured_only_produces: list[tuple[str, str]]
    notes: dict[str, Any] = field(default_factory=dict)

    # -- derived views -----------------------------------------------------

    def structured_produces(self, reference: Dataset) -> set[tuple[str, str]]:
        """Reference PRODUCES pairs that remain observable in structured sources."""
        withheld = set(self.documentary_only_produces)
        return {
            (p.facility_id, p.item_id)
            for p in reference.produces
            if (p.facility_id, p.item_id) not in withheld
        }

    def structured_incident_ids(self, reference: Dataset) -> set[str]:
        """Reference incident ids that remain observable in the risk source."""
        withheld = set(self.documentary_only_incident_ids)
        return {i.id for i in reference.incidents if i.id not in withheld}

    # -- (de)serialisation -------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "seed": self.seed,
            "documentary_only_produces": [list(p) for p in self.documentary_only_produces],
            "documentary_only_incident_ids": list(self.documentary_only_incident_ids),
            "corroboration_produces": [list(p) for p in self.corroboration_produces],
            "structured_only_produces": [list(p) for p in self.structured_only_produces],
            "notes": dict(self.notes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceCoverageManifest:
        def pairs(key: str) -> list[tuple[str, str]]:
            return [(str(a), str(b)) for a, b in data[key]]

        return cls(
            version=data["version"],
            seed=int(data["seed"]),
            documentary_only_produces=pairs("documentary_only_produces"),
            documentary_only_incident_ids=list(data["documentary_only_incident_ids"]),
            corroboration_produces=pairs("corroboration_produces"),
            structured_only_produces=pairs("structured_only_produces"),
            notes=dict(data.get("notes", {})),
        )


def procurement_site_to_facility(world: GeneratedWorld) -> dict[str, str]:
    """Resolve opaque procurement ``site_id`` -> canonical facility id (evaluation-only)."""
    mapping: dict[str, str] = {}
    for m in world.ground_truth.identity_mappings:
        if (
            m.source_system == SourceSystem.PROCUREMENT
            and m.entity_type == EntityType.FACILITY
            and m.canonical_id is not None
        ):
            mapping[m.source_record_id] = m.canonical_id
    return mapping


def apply_source_coverage(
    world: GeneratedWorld, manifest: SourceCoverageManifest
) -> GeneratedWorld:
    """Return a copy-like world with structured observations filtered.

    ``canonical`` and ``ground_truth`` (including the reference dataset) are
    shared unchanged; only ``sources`` is rebuilt (deep copy) with the withheld
    sourcing rows, risk incidents, and impacts removed.
    """
    drop_pairs = set(manifest.documentary_only_produces)
    drop_incidents = set(manifest.documentary_only_incident_ids)
    site_to_facility = procurement_site_to_facility(world)

    sources = world.sources.model_copy(deep=True)

    sources.procurement.sourcing = [
        row
        for row in sources.procurement.sourcing
        if (site_to_facility.get(row.site_id), row.item_code) not in drop_pairs
    ]
    sources.risk.incidents = [
        inc for inc in sources.risk.incidents if inc.incident_ref not in drop_incidents
    ]
    sources.risk.impacts = [
        imp for imp in sources.risk.impacts if imp.incident_ref not in drop_incidents
    ]

    metadata = dict(world.metadata)
    metadata["source_coverage"] = {
        "version": manifest.version,
        "seed": manifest.seed,
        "documentary_only_produces": len(manifest.documentary_only_produces),
        "documentary_only_incidents": len(manifest.documentary_only_incident_ids),
        "corroboration_produces": len(manifest.corroboration_produces),
        "structured_only_produces": len(manifest.structured_only_produces),
        "sourcing_rows_removed": len(world.sources.procurement.sourcing)
        - len(sources.procurement.sourcing),
        "risk_incidents_removed": len(world.sources.risk.incidents)
        - len(sources.risk.incidents),
        "risk_impacts_removed": len(world.sources.risk.impacts) - len(sources.risk.impacts),
    }
    return replace(world, sources=sources, metadata=metadata)


def _round_robin_by_type(
    incident_ids_by_type: dict[str, list[str]], n: int, rng: Random
) -> list[str]:
    """Pick ``n`` incident ids spread across incident types (deterministic)."""
    buckets = {k: list(v) for k, v in sorted(incident_ids_by_type.items())}
    for bucket in buckets.values():
        rng.shuffle(bucket)
    chosen: list[str] = []
    while len(chosen) < n and any(buckets.values()):
        for key in sorted(buckets):
            if buckets[key] and len(chosen) < n:
                chosen.append(buckets[key].pop())
    return chosen


def build_source_coverage(
    world: GeneratedWorld,
    *,
    seed: int,
    n_doc_only_produces: int = 20,
    n_doc_only_incidents: int = 18,
    n_corroboration: int = 20,
) -> SourceCoverageManifest:
    """Choose which reference facts are documentary-only / corroboration / structured-only."""
    rng = Random(seed)
    reference = world.ground_truth.reference_dataset

    # --- documentary-only incidents (spread across incident types) --------
    facilities_by_incident: dict[str, list[str]] = defaultdict(list)
    for row in reference.incident_facilities:
        facilities_by_incident[row.incident_id].append(row.facility_id)
    by_type: dict[str, list[str]] = defaultdict(list)
    for inc in reference.incidents:
        if inc.id in facilities_by_incident and inc.type is not None:
            by_type[inc.type.value].append(inc.id)
    doc_only_incidents = sorted(
        _round_robin_by_type(by_type, n_doc_only_incidents, rng)
    )

    # --- documentary-only PRODUCES (some facilities contribute two items) --
    pairs_by_facility: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for p in sorted(reference.produces, key=lambda r: (r.facility_id, r.item_id)):
        pairs_by_facility[p.facility_id].append((p.facility_id, p.item_id))
    facility_order = sorted(pairs_by_facility)
    rng.shuffle(facility_order)
    doc_only: list[tuple[str, str]] = []
    for fid in facility_order:
        if len(doc_only) >= n_doc_only_produces:
            break
        available = pairs_by_facility[fid]
        take = 2 if (len(available) >= 2 and rng.random() < 0.3) else 1
        take = min(take, n_doc_only_produces - len(doc_only))
        doc_only.extend(rng.sample(available, k=take))
    doc_only_set = set(doc_only)

    # --- corroboration PRODUCES (remain structured-observable) -------------
    remaining = sorted(
        (p.facility_id, p.item_id)
        for p in reference.produces
        if (p.facility_id, p.item_id) not in doc_only_set
    )
    rng.shuffle(remaining)
    corroboration = sorted(remaining[:n_corroboration])
    structured_only = sorted(remaining[n_corroboration:])

    return SourceCoverageManifest(
        version=COVERAGE_VERSION,
        seed=seed,
        documentary_only_produces=sorted(doc_only),
        documentary_only_incident_ids=doc_only_incidents,
        corroboration_produces=corroboration,
        structured_only_produces=structured_only,
        notes={
            "n_doc_only_produces_requested": n_doc_only_produces,
            "n_doc_only_incidents_requested": n_doc_only_incidents,
            "n_corroboration_requested": n_corroboration,
        },
    )
