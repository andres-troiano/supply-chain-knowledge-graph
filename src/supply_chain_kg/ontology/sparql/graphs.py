"""Graph representations used by semantic evaluation.

G-explicit: accepted export, no reasoner additions.
G-closure: complete owlrl closure.
G-inferred-domain: projected newly inferred domain triples.
G-query-materialized: G-explicit plus G-inferred-domain.
"""

from __future__ import annotations

from dataclasses import dataclass

from rdflib import Graph

from supply_chain_kg.ontology.graphs import clone_graph, graph_triples, load_ontology_graph
from supply_chain_kg.ontology.reasoning import ReasoningResult, reason_accepted_graph


@dataclass
class SemanticGraphBundle:
    explicit: Graph
    closure: Graph
    inferred_domain: frozenset[tuple]
    query_materialized: Graph
    reasoning: ReasoningResult
    publishable: bool

    @property
    def incompatible(self) -> bool:
        return self.reasoning.incompatible


def build_semantic_graphs(
    explicit: Graph,
    *,
    ontology: Graph | None = None,
) -> SemanticGraphBundle:
    """Materialize query graphs without mutating the accepted export."""
    before = graph_triples(explicit)
    ontology_graph = ontology if ontology is not None else load_ontology_graph()
    reasoning = reason_accepted_graph(explicit, ontology=ontology_graph)
    if graph_triples(explicit) != before:
        raise RuntimeError("reasoning mutated G-explicit")

    query_materialized = clone_graph(explicit)
    publishable = not reasoning.incompatible
    if publishable:
        for triple in reasoning.inferred_domain_triples:
            query_materialized.add(triple)

    return SemanticGraphBundle(
        explicit=explicit,
        closure=reasoning.closure_graph,
        inferred_domain=reasoning.inferred_domain_triples,
        query_materialized=query_materialized,
        reasoning=reasoning,
        publishable=publishable,
    )
