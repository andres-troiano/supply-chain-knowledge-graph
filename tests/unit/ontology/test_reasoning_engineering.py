from __future__ import annotations

import hashlib
from pathlib import Path

from rdflib import Graph
from rdflib.namespace import OWL, RDF

from supply_chain_kg.ontology.graphs import clone_graph, graph_triples, load_ontology_graph
from supply_chain_kg.ontology.reasoning import (
    DEFAULT_REASONER_CONFIG,
    reason_accepted_graph,
    serialize_graph,
)
from tests.unit.ontology.conftest import load_fixture, reason_fixture

REPO_ROOT = Path(__file__).resolve().parents[3]
PROTECTED_PATHS = (
    REPO_ROOT / "data" / "synthetic" / "items.csv",
    REPO_ROOT / "docs" / "m6_closure_report.md",
    REPO_ROOT / "artifacts" / "m6_3_evaluation" / "final_1_3_0" / "evaluation_results.json",
)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_reasoner_config_is_explicit() -> None:
    config = DEFAULT_REASONER_CONFIG.as_dict()
    assert config["closure_class"] == "OWLRL_Semantics"
    assert config["improved_datatypes"] is True
    assert config["rdfs_closure"] is True
    assert config["axiomatic_triples"] is False
    assert config["datatype_axioms"] is False
    assert config["profile_target"] == "OWL 2 RL"


def test_reasoner_does_not_mutate_caller_graphs() -> None:
    ontology = load_ontology_graph()
    accepted = load_fixture("p08_production_association.ttl")
    ontology_before = graph_triples(ontology)
    accepted_before = graph_triples(accepted)
    reason_accepted_graph(accepted, ontology=ontology)
    assert graph_triples(ontology) == ontology_before
    assert graph_triples(accepted) == accepted_before


def test_inferred_triples_are_separated_from_explicit_input() -> None:
    result = reason_fixture("p08_production_association.ttl")
    assert result.added_triples
    assert result.inferred_domain_triples
    assert result.input_triples.isdisjoint(result.added_triples)
    for triple in result.inferred_domain_triples:
        assert triple not in result.accepted_triples
        assert triple in result.closure_graph


def test_complete_closure_retains_generic_sameas_scaffolding() -> None:
    result = reason_fixture("p01_p02_subclass.ttl")
    same_as = [triple for triple in result.added_triples if triple[1] == OWL.sameAs]
    assert same_as, "owlrl emits reflexive owl:sameAs scaffolding"
    assert not any(triple[1] == OWL.sameAs for triple in result.inferred_domain_triples)


def test_repeated_reasoning_over_equivalent_inputs() -> None:
    first = reason_fixture("p10_indirect_exposure.ttl")
    second = reason_accepted_graph(load_fixture("p10_indirect_exposure.ttl"))
    assert first.inferred_domain_triples == second.inferred_domain_triples
    assert first.diagnostic_messages == second.diagnostic_messages


def test_reasoning_after_serialization_reload() -> None:
    accepted = load_fixture("p09_direct_exposure.ttl")
    reloaded = Graph()
    reloaded.parse(data=serialize_graph(accepted), format="turtle")
    original = reason_accepted_graph(accepted)
    again = reason_accepted_graph(reloaded)
    assert original.inferred_domain_triples == again.inferred_domain_triples


def test_empty_accepted_graph() -> None:
    empty = Graph()
    result = reason_accepted_graph(empty)
    assert result.accepted_triples == frozenset()
    assert result.inferred_domain_triples == frozenset()
    assert not result.incompatible


def test_minimal_typed_graph() -> None:
    graph = Graph()
    graph.parse(
        data="""
        @prefix sc: <https://supply-chain-kg.invalid/ontology#> .
        <https://supply-chain-kg.invalid/world/alpha/item/ITM-A> a sc:Item .
        """,
        format="turtle",
    )
    result = reason_accepted_graph(graph)
    assert not result.incompatible
    domain_object_inferences = [
        triple
        for triple in result.inferred_domain_triples
        if triple[1] != RDF.type
    ]
    assert domain_object_inferences == []


def test_clone_graph_is_independent() -> None:
    original = load_fixture("p01_p02_subclass.ttl")
    cloned = clone_graph(original)
    cloned.remove((None, None, None))
    assert len(original) > 0
    assert len(cloned) == 0


def test_reasoning_does_not_modify_repository_data() -> None:
    before = {path: _digest(path) for path in PROTECTED_PATHS if path.exists()}
    reason_fixture("p11_customer_exposure.ttl")
    after = {path: _digest(path) for path in PROTECTED_PATHS if path.exists()}
    assert before == after
    assert before, "protected fixture files should exist"
