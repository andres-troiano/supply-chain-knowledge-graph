"""Named-graph assembly for accepted knowledge plus assertion/provenance overlays."""

from __future__ import annotations

from rdflib import Dataset, Graph, URIRef

from rdflib.compare import to_canonical_graph

from supply_chain_kg.ontology.export.digest import canonical_ntriples, content_digest
from supply_chain_kg.ontology.graphs import (
    PARTITION_GRAPH_IRIS,
    SemanticGraphPartition,
    clone_graph,
    load_assertion_provenance_ontology,
    load_ontology_graph,
)

import hashlib


DATASET_PARTITIONS = (
    SemanticGraphPartition.ONTOLOGY,
    SemanticGraphPartition.ASSERTION_PROVENANCE_ONTOLOGY,
    SemanticGraphPartition.ACCEPTED,
    SemanticGraphPartition.ASSERTION,
    SemanticGraphPartition.PROVENANCE,
    SemanticGraphPartition.INFERRED,
)


def assemble_dataset(
    *,
    accepted: Graph,
    assertion: Graph,
    provenance: Graph,
    inferred: Graph | None = None,
    include_inferred: bool = False,
) -> Dataset:
    dataset = Dataset()
    graphs = {
        SemanticGraphPartition.ONTOLOGY: load_ontology_graph(),
        SemanticGraphPartition.ASSERTION_PROVENANCE_ONTOLOGY: load_assertion_provenance_ontology(),
        SemanticGraphPartition.ACCEPTED: accepted,
        SemanticGraphPartition.ASSERTION: assertion,
        SemanticGraphPartition.PROVENANCE: provenance,
    }
    if include_inferred and inferred is not None:
        graphs[SemanticGraphPartition.INFERRED] = inferred
    for partition, source in graphs.items():
        target = dataset.graph(PARTITION_GRAPH_IRIS[partition])
        for triple in source:
            target.add(triple)
    return dataset


def partition_graph(dataset: Dataset, partition: SemanticGraphPartition) -> Graph:
    return clone_graph(dataset.graph(PARTITION_GRAPH_IRIS[partition]))


def default_graph_empty(dataset: Dataset) -> bool:
    return len(dataset.default_graph) == 0


def canonical_graph_digest(graph: Graph) -> str:
    """Hash graph content after blank-node canonicalization."""
    canonical = to_canonical_graph(graph)
    return content_digest(canonical)


def dataset_digest(dataset: Dataset) -> str:
    """Hash named-graph membership. The default graph is not unioned."""
    hasher = hashlib.sha256()
    for partition in DATASET_PARTITIONS:
        iri = PARTITION_GRAPH_IRIS[partition]
        graph = dataset.graph(iri)
        hasher.update(str(iri).encode("utf-8"))
        hasher.update(b"\n")
        hasher.update(canonical_graph_digest(graph).encode("utf-8"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def partition_digests(dataset: Dataset) -> dict[str, str]:
    return {
        partition.value: canonical_graph_digest(dataset.graph(PARTITION_GRAPH_IRIS[partition]))
        for partition in DATASET_PARTITIONS
    }


def reload_trig(text: str) -> Dataset:
    dataset = Dataset()
    dataset.parse(data=text, format="trig")
    return dataset


def named_graph_iris(dataset: Dataset) -> set[str]:
    found: set[str] = set()
    for graph in dataset.graphs():
        ident = graph.identifier
        if isinstance(ident, URIRef) and str(ident) != "urn:x-rdflib:default":
            found.add(str(ident))
    return found
