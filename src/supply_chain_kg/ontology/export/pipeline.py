"""Export pipeline: snapshot to RDF, manifest, fidelity, optional smoke test."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rdflib import Dataset, Graph, URIRef

from supply_chain_kg.ontology.export.digest import content_digest
from supply_chain_kg.ontology.export.errors import ExportError
from supply_chain_kg.ontology.export.fidelity import compare_snapshots, evaluate_fidelity
from supply_chain_kg.ontology.export.manifest import build_manifest
from supply_chain_kg.ontology.export.mapping import map_snapshot
from supply_chain_kg.ontology.export.smoke import run_reasoning_smoke_test
from supply_chain_kg.ontology.export.snapshot import CanonicalSnapshot
from supply_chain_kg.ontology.graphs import (
    PARTITION_GRAPH_IRIS,
    SemanticGraphPartition,
    clone_graph,
    load_ontology_graph,
)
from supply_chain_kg.ontology.reasoning import serialize_graph


@dataclass
class ExportResult:
    snapshot: CanonicalSnapshot
    accepted_graph: Graph
    manifest: dict[str, Any]
    fidelity: dict[str, Any]
    smoke: dict[str, Any] | None
    success: bool


def graphs_equivalent(left: Graph, right: Graph) -> bool:
    return content_digest(left) == content_digest(right) and set(left) == set(right)


def serialize_accepted_turtle(graph: Graph) -> str:
    return serialize_graph(graph)


def reload_turtle(text: str) -> Graph:
    graph = Graph()
    graph.parse(data=text, format="turtle")
    return graph


def build_dataset(accepted: Graph) -> Dataset:
    dataset = Dataset()
    ontology = load_ontology_graph()
    ontology_graph = dataset.graph(PARTITION_GRAPH_IRIS[SemanticGraphPartition.ONTOLOGY])
    accepted_graph = dataset.graph(PARTITION_GRAPH_IRIS[SemanticGraphPartition.ACCEPTED])
    for triple in ontology:
        ontology_graph.add(triple)
    for triple in accepted:
        accepted_graph.add(triple)
    return dataset


def export_snapshot(
    snapshot: CanonicalSnapshot,
    *,
    run_smoke: bool = False,
    reference_snapshot: CanonicalSnapshot | None = None,
) -> ExportResult:
    mapped = map_snapshot(snapshot)
    fidelity = evaluate_fidelity(snapshot, mapped.graph)
    if reference_snapshot is not None:
        ignore_fact_id = all(rel.fact_id is None for rel in reference_snapshot.relationships)
        fidelity["reference_snapshot_comparison"] = compare_snapshots(
            reference_snapshot, snapshot, ignore_fact_id=ignore_fact_id
        )
        if not fidelity["reference_snapshot_comparison"]["exact_set_equality"]:
            fidelity["exact_set_equality"] = False
            fidelity["discrepancies"] = list(fidelity["discrepancies"]) + [
                "extracted snapshot differs from independent reference"
            ]
    manifest = build_manifest(snapshot, mapped.graph)
    smoke = run_reasoning_smoke_test(mapped.graph) if run_smoke else None
    success = bool(fidelity["exact_set_equality"])
    if smoke is not None and smoke["status"] != "closure_without_detected_incompatibility":
        success = False
    return ExportResult(
        snapshot=snapshot,
        accepted_graph=mapped.graph,
        manifest=manifest,
        fidelity=fidelity,
        smoke=smoke,
        success=success,
    )


def write_export_artifacts(
    result: ExportResult,
    out_dir: Path,
    *,
    write_turtle: bool = True,
    write_trig: bool = False,
) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(result.manifest, indent=2) + "\n", encoding="utf-8")
    paths["manifest"] = str(manifest_path)
    fidelity_path = out_dir / "fidelity.json"
    fidelity_path.write_text(json.dumps(result.fidelity, indent=2) + "\n", encoding="utf-8")
    paths["fidelity"] = str(fidelity_path)
    if result.smoke is not None:
        smoke_path = out_dir / "reasoning_smoke.json"
        smoke_path.write_text(json.dumps(result.smoke, indent=2) + "\n", encoding="utf-8")
        paths["smoke"] = str(smoke_path)
    if write_turtle:
        turtle_path = out_dir / "accepted.ttl"
        turtle_path.write_text(serialize_accepted_turtle(result.accepted_graph), encoding="utf-8")
        paths["turtle"] = str(turtle_path)
    if write_trig:
        dataset = build_dataset(result.accepted_graph)
        trig_path = out_dir / "dataset.trig"
        trig_path.write_text(dataset.serialize(format="trig"), encoding="utf-8")
        paths["trig"] = str(trig_path)
    return paths


def assert_reload_equivalent(graph: Graph) -> None:
    reloaded = reload_turtle(serialize_accepted_turtle(graph))
    if not graphs_equivalent(graph, reloaded):
        raise ExportError("serialization and reload changed semantic content")
