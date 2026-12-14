"""Assemble, serialize, and verify a provenance-augmented semantic dataset."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rdflib import Dataset, Graph

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.snapshot import CanonicalSnapshot
from supply_chain_kg.ontology.graphs import load_assertion_provenance_ontology
from supply_chain_kg.ontology.namespaces import (
    AP_ONTOLOGY_VERSION,
    EXPORT_MAPPING_VERSION,
    ONTOLOGY_VERSION,
    PROVENANCE_MAPPING_VERSION,
)
from supply_chain_kg.ontology.provenance.dataset import (
    assemble_dataset,
    dataset_digest,
    default_graph_empty,
    partition_digests,
    reload_trig,
)
from supply_chain_kg.ontology.provenance.fidelity import evaluate_provenance_fidelity
from supply_chain_kg.ontology.provenance.mapping import map_provenance_snapshot
from supply_chain_kg.ontology.provenance.snapshot import ProvenanceSnapshot
from supply_chain_kg.ontology.reasoning import reason_accepted_graph
from supply_chain_kg.ontology.sparql.graphs import build_semantic_graphs


@dataclass
class ProvenanceExportResult:
    accepted_graph: Graph
    assertion_graph: Graph
    provenance_graph: Graph
    dataset: Dataset
    manifest: dict[str, Any]
    fidelity: dict[str, Any]
    success: bool


def serialize_trig(dataset: Dataset) -> str:
    return dataset.serialize(format="trig")


def reload_equivalent(dataset: Dataset) -> bool:
    reloaded = reload_trig(serialize_trig(dataset))
    return dataset_digest(dataset) == dataset_digest(reloaded) and default_graph_empty(reloaded)


def export_provenance_dataset(
    canonical: CanonicalSnapshot,
    overlay: ProvenanceSnapshot,
) -> ProvenanceExportResult:
    accepted = map_snapshot(canonical).graph
    mapped = map_provenance_snapshot(overlay, accepted=canonical)
    dataset = assemble_dataset(
        accepted=accepted,
        assertion=mapped.assertion_graph,
        provenance=mapped.provenance_graph,
    )
    fidelity = evaluate_provenance_fidelity(overlay, mapped)
    success = bool(fidelity["exact_set_equality"]) and reload_equivalent(dataset)
    counts = {
        "documents": len(overlay.documents),
        "assertions": len(overlay.assertions),
        "decisions": len(overlay.decisions),
        "propositions": len(overlay.facts),
        "attribute_facts": len(overlay.attribute_facts),
        "source_records": len(overlay.source_records),
        "relationships": len(overlay.relationships),
    }
    qualifier_counts: dict[str, dict[str, int]] = {
        "polarity": {},
        "modality": {},
        "temporal_scope": {},
        "source_stance": {},
        "disposition": {},
        "support_role": {},
    }
    for node in overlay.assertions:
        for field in ("polarity", "modality", "temporal_scope", "source_stance"):
            value = str(node.properties.get(field))
            qualifier_counts[field][value] = qualifier_counts[field].get(value, 0) + 1
    for node in overlay.decisions:
        for field in ("disposition", "support_role"):
            value = str(node.properties.get(field))
            qualifier_counts[field][value] = qualifier_counts[field].get(value, 0) + 1
    rel_counts: dict[str, int] = {}
    for rel in overlay.relationships:
        rel_counts[rel.rel_type] = rel_counts.get(rel.rel_type, 0) + 1
    reasoning = reason_accepted_graph(accepted)
    bundle = build_semantic_graphs(accepted)
    manifest = {
        "world_id": canonical.world_id,
        "snapshot_id": canonical.snapshot_id,
        "accepted_digest": content_digest(accepted),
        "domain_ontology_version": ONTOLOGY_VERSION,
        "assertion_provenance_ontology_version": AP_ONTOLOGY_VERSION,
        "accepted_mapping_version": EXPORT_MAPPING_VERSION,
        "provenance_mapping_version": PROVENANCE_MAPPING_VERSION,
        "assertion_provenance_ontology_digest": content_digest(load_assertion_provenance_ontology()),
        "partition_digests": partition_digests(dataset),
        "dataset_digest": dataset_digest(dataset),
        "default_graph_empty": default_graph_empty(dataset),
        "resource_counts": counts,
        "relationship_counts": rel_counts,
        "qualifier_counts": qualifier_counts,
        "accepted_linked_propositions": len(mapped.linkage.get("accepted_linked_propositions", [])),
        "unaccepted_propositions": len(mapped.linkage.get("unaccepted_propositions", [])),
        "accepted_relationships_without_fact_id": len(
            mapped.linkage.get("accepted_relationships_without_fact_id", [])
        ),
        "unsupported": mapped.unsupported,
        "unavailable": mapped.unavailable,
        "inferred_domain_count": len(bundle.inferred_domain),
        "reasoning_incompatible": reasoning.incompatible,
        "limitations": [
            "Accepted RDF content is independent of the provenance overlay.",
            "Named graphs partition content; they are not a belief model.",
            "The default graph is intentionally empty.",
            "PROV-O alignment is not a PROV constraint-compliance claim.",
        ],
    }
    if not default_graph_empty(dataset):
        success = False
        fidelity.setdefault("discrepancies", []).append("default graph is not empty")
    return ProvenanceExportResult(
        accepted_graph=accepted,
        assertion_graph=mapped.assertion_graph,
        provenance_graph=mapped.provenance_graph,
        dataset=dataset,
        manifest=manifest,
        fidelity=fidelity,
        success=success,
    )
