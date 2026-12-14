"""Complementary formal ontology and isolated OWL RL-style reasoning.

This package is distinct from Semantic GraphRAG (`supply_chain_kg.semantic`).
"""

from supply_chain_kg.ontology.graphs import (
    SemanticGraphPartition,
    load_ontology_graph,
)
from supply_chain_kg.ontology.iri import individual_iri, schema_term
from supply_chain_kg.ontology.namespaces import ONTOLOGY_VERSION, SC
from supply_chain_kg.ontology.reasoning import (
    DEFAULT_REASONER_CONFIG,
    ReasoningResult,
    reason_accepted_graph,
)

__all__ = [
    "DEFAULT_REASONER_CONFIG",
    "ONTOLOGY_VERSION",
    "ReasoningResult",
    "SC",
    "SemanticGraphPartition",
    "individual_iri",
    "load_ontology_graph",
    "reason_accepted_graph",
    "schema_term",
]
