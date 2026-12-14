"""Offline OWL RL-style reasoning over an isolated ontology + accepted graph.

The selected reasoner is owlrl's OWLRL_Semantics implementation. Closure is a
rule-based deductive expansion. It is not complete OWL DL consistency checking
and not closed-world integrity validation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from owlrl import OWLRL_Semantics, DeductiveClosure
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF

from supply_chain_kg.ontology.graphs import (
    build_reasoning_input,
    clone_graph,
    graph_triples,
    load_ontology_graph,
)
from supply_chain_kg.ontology.namespaces import (
    DOMAIN_CLASS_NAMES,
    DOMAIN_OBJECT_PROPERTY_NAMES,
    SC,
)

ERROR_NS = "http://www.daml.org/2002/03/agents/agent-ont#"
ERROR_TYPE = URIRef(f"{ERROR_NS}ErrorMessage")
ERROR_PRED = URIRef(f"{ERROR_NS}error")

DOMAIN_CLASSES = frozenset(SC[name] for name in DOMAIN_CLASS_NAMES)
DOMAIN_OBJECT_PROPERTIES = frozenset(SC[name] for name in DOMAIN_OBJECT_PROPERTY_NAMES)


@dataclass(frozen=True)
class ReasonerConfig:
    """Explicit owlrl closure configuration used by this package."""

    closure_class: str = "OWLRL_Semantics"
    improved_datatypes: bool = True
    rdfs_closure: bool = True
    axiomatic_triples: bool = False
    datatype_axioms: bool = False
    profile_target: str = "OWL 2 RL"
    notes: str = (
        "OWLRL_Semantics with rdfs_closure=True. Axiomatic triples are omitted "
        "to keep the closure smaller. This is not a profile-compliance proof."
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "closure_class": self.closure_class,
            "improved_datatypes": self.improved_datatypes,
            "rdfs_closure": self.rdfs_closure,
            "axiomatic_triples": self.axiomatic_triples,
            "datatype_axioms": self.datatype_axioms,
            "profile_target": self.profile_target,
            "notes": self.notes,
        }


DEFAULT_REASONER_CONFIG = ReasonerConfig()


@dataclass
class ReasoningResult:
    config: ReasonerConfig
    ontology_triples: frozenset[tuple]
    accepted_triples: frozenset[tuple]
    input_triples: frozenset[tuple]
    closure_graph: Graph
    added_triples: frozenset[tuple]
    inferred_domain_triples: frozenset[tuple]
    diagnostic_messages: tuple[str, ...] = field(default_factory=tuple)
    diagnostic_triples: frozenset[tuple] = field(default_factory=frozenset)

    @property
    def incompatible(self) -> bool:
        return bool(self.diagnostic_messages)


def _closure(graph: Graph, config: ReasonerConfig) -> None:
    DeductiveClosure(
        OWLRL_Semantics,
        improved_datatypes=config.improved_datatypes,
        rdfs_closure=config.rdfs_closure,
        axiomatic_triples=config.axiomatic_triples,
        datatype_axioms=config.datatype_axioms,
    ).expand(graph)


def _diagnostic_triples(graph: Graph) -> frozenset[tuple]:
    found: set[tuple] = set()
    for subject in graph.subjects(RDF.type, ERROR_TYPE):
        found.add((subject, RDF.type, ERROR_TYPE))
        for obj in graph.objects(subject, ERROR_PRED):
            found.add((subject, ERROR_PRED, obj))
    return frozenset(found)


def _diagnostic_messages(graph: Graph) -> tuple[str, ...]:
    messages = [
        str(obj)
        for obj in graph.objects(None, ERROR_PRED)
        if isinstance(obj, Literal)
    ]
    return tuple(sorted(messages))


def project_domain_inferences(
    added_triples: frozenset[tuple],
    *,
    diagnostic_triples: frozenset[tuple] | None = None,
) -> frozenset[tuple]:
    """Separate domain-level inferences from generic RDF/RDFS/OWL scaffolding.

    The complete closure is preserved on ReasoningResult.closure_graph.
    Reflexive owl:sameAs triples are not treated as domain inferences.
    """
    diagnostics = diagnostic_triples or frozenset()
    projected: set[tuple] = set()
    for triple in added_triples:
        if triple in diagnostics:
            continue
        subject, predicate, obj = triple
        if predicate == RDF.type and obj in DOMAIN_CLASSES:
            projected.add(triple)
            continue
        if predicate in DOMAIN_OBJECT_PROPERTIES:
            projected.add(triple)
    return frozenset(projected)


def reason_accepted_graph(
    accepted: Graph,
    *,
    ontology: Graph | None = None,
    config: ReasonerConfig = DEFAULT_REASONER_CONFIG,
) -> ReasoningResult:
    """Compute OWL RL-style closure without mutating caller graphs.

    The reasoning input is ontology ∪ accepted facts only.
    """
    ontology_graph = ontology if ontology is not None else load_ontology_graph()
    ontology_snapshot = graph_triples(ontology_graph)
    accepted_snapshot = graph_triples(accepted)

    working = build_reasoning_input(ontology_graph, accepted)
    input_triples = graph_triples(working)
    _closure(working, config)

    if graph_triples(ontology_graph) != ontology_snapshot:
        raise RuntimeError("reasoner mutated the ontology graph")
    if graph_triples(accepted) != accepted_snapshot:
        raise RuntimeError("reasoner mutated the accepted knowledge graph")

    closure_triples = graph_triples(working)
    added = closure_triples - input_triples
    diagnostics = _diagnostic_triples(working)
    messages = _diagnostic_messages(working)
    inferred_domain = project_domain_inferences(
        added, diagnostic_triples=diagnostics
    )
    return ReasoningResult(
        config=config,
        ontology_triples=ontology_snapshot,
        accepted_triples=accepted_snapshot,
        input_triples=input_triples,
        closure_graph=working,
        added_triples=added,
        inferred_domain_triples=inferred_domain,
        diagnostic_messages=messages,
        diagnostic_triples=diagnostics,
    )


def serialize_graph(graph: Graph) -> str:
    """Serialize without relying on blank-node labels as stable identifiers."""
    return graph.serialize(format="turtle")
