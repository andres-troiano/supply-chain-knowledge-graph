"""Conceptual graph partitions and isolated reasoning-input construction.

Named graphs are a data-partitioning mechanism. They are not a belief or truth
model. Documentary claims must remain claim resources and must not be encoded
as accepted domain predicate triples merely because their endpoints resolve.
"""

from __future__ import annotations

from enum import StrEnum
from importlib.resources import files

from rdflib import Graph, URIRef

from supply_chain_kg.ontology.namespaces import (
    AP,
    CLAIM_NS,
    ONTOLOGY_IRI,
    PROV,
    SC,
)


class SemanticGraphPartition(StrEnum):
    ONTOLOGY = "ontology"
    ASSERTION_PROVENANCE_ONTOLOGY = "assertion_provenance_ontology"
    ACCEPTED = "accepted"
    ASSERTION = "assertion"
    PROVENANCE = "provenance"
    INFERRED = "inferred"


PARTITION_GRAPH_IRIS: dict[SemanticGraphPartition, URIRef] = {
    SemanticGraphPartition.ONTOLOGY: URIRef(
        "https://supply-chain-kg.invalid/graph/ontology"
    ),
    SemanticGraphPartition.ASSERTION_PROVENANCE_ONTOLOGY: URIRef(
        "https://supply-chain-kg.invalid/graph/assertion-provenance-ontology"
    ),
    SemanticGraphPartition.ACCEPTED: URIRef(
        "https://supply-chain-kg.invalid/graph/accepted"
    ),
    SemanticGraphPartition.ASSERTION: URIRef(
        "https://supply-chain-kg.invalid/graph/assertion"
    ),
    SemanticGraphPartition.PROVENANCE: URIRef(
        "https://supply-chain-kg.invalid/graph/provenance"
    ),
    SemanticGraphPartition.INFERRED: URIRef(
        "https://supply-chain-kg.invalid/graph/inferred"
    ),
}

EMPTY_DEFAULT_GRAPH_IRI = URIRef("urn:x-rdflib:default")


def assertion_provenance_ontology_path():
    return files("supply_chain_kg.ontology").joinpath("vocab/assertion_provenance.ttl")


def load_assertion_provenance_ontology() -> Graph:
    graph = Graph()
    graph.parse(assertion_provenance_ontology_path(), format="turtle")
    return graph


def ontology_path():
    return files("supply_chain_kg.ontology").joinpath("vocab/supply_chain.ttl")


def load_ontology_graph() -> Graph:
    graph = Graph()
    graph.parse(ontology_path(), format="turtle")
    return graph


def clone_graph(source: Graph) -> Graph:
    """Copy a graph without sharing store mutation with the caller."""
    cloned = Graph()
    for prefix, namespace in source.namespaces():
        cloned.bind(prefix, namespace)
    for triple in source:
        cloned.add(triple)
    return cloned


def graph_triples(graph: Graph) -> frozenset[tuple]:
    return frozenset(graph)


def build_reasoning_input(ontology: Graph, accepted: Graph) -> Graph:
    """Union ontology and accepted domain facts only.

    Assertion and provenance graphs are intentionally excluded. Reasoning over
    an uncontrolled union of all named graphs is not permitted.
    """
    working = clone_graph(ontology)
    for triple in accepted:
        working.add(triple)
    return working


def bind_common_prefixes(graph: Graph) -> Graph:
    graph.bind("sc", SC)
    graph.bind("claim", CLAIM_NS)
    graph.bind("ap", AP)
    graph.bind("prov", PROV)
    graph.bind("owl", "http://www.w3.org/2002/07/owl#")
    return graph


def ontology_identity() -> URIRef:
    return ONTOLOGY_IRI
