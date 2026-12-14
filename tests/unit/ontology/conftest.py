from __future__ import annotations

from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF

from supply_chain_kg.ontology.iri import individual_iri
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import ReasoningResult, reason_accepted_graph

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "ontology"
WORLD = "alpha"


def load_fixture(name: str) -> Graph:
    graph = Graph()
    graph.parse(FIXTURE_DIR / name, format="turtle")
    return graph


def iri(entity_type: str, canonical_id: str, world_id: str = WORLD) -> URIRef:
    return individual_iri(world_id, entity_type, canonical_id)


def reason_fixture(name: str) -> ReasoningResult:
    return reason_accepted_graph(load_fixture(name))


def has_triple(result: ReasoningResult, s, p, o) -> bool:
    return (s, p, o) in result.closure_graph


def inferred(result: ReasoningResult, s, p, o) -> bool:
    return (s, p, o) in result.inferred_domain_triples


def explicit(result: ReasoningResult, s, p, o) -> bool:
    return (s, p, o) in result.accepted_triples


def typed(result: ReasoningResult, individual, cls) -> bool:
    return has_triple(result, individual, RDF.type, cls)


def same_as_between(result: ReasoningResult, left, right) -> bool:
    return (left, OWL.sameAs, right) in result.closure_graph or (
        right,
        OWL.sameAs,
        left,
    ) in result.closure_graph


def domain_objects(result: ReasoningResult, subject, predicate) -> set:
    return {o for s, p, o in result.closure_graph if s == subject and p == predicate}


SC_NS = SC
