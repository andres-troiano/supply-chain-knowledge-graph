"""Representative reasoning smoke test over an accepted export."""

from __future__ import annotations

from typing import Any

from rdflib import Graph
from rdflib.namespace import RDF

from supply_chain_kg.ontology.graphs import clone_graph, graph_triples
from supply_chain_kg.ontology.namespaces import SC
from supply_chain_kg.ontology.reasoning import reason_accepted_graph


def run_reasoning_smoke_test(accepted: Graph) -> dict[str, Any]:
    """Run the existing reasoner and fail closed on detected incompatibilities."""
    before = graph_triples(accepted)
    working = clone_graph(accepted)
    result = reason_accepted_graph(working)
    after = graph_triples(accepted)
    inferred = result.inferred_domain_triples
    report = {
        "accepted_unchanged": before == after and before == result.accepted_triples,
        "incompatible": result.incompatible,
        "diagnostic_messages": list(result.diagnostic_messages),
        "publishable_inferences": (not result.incompatible) and before == after,
        "organization_inferences": sorted(
            str(s) for s, p, o in inferred if p == RDF.type and o == SC.Organization
        ),
        "producedBy": len([1 for s, p, o in inferred if p == SC.producedBy]),
        "hasConstituent": len([1 for s, p, o in inferred if p == SC.hasConstituent]),
        "placedBy": len([1 for s, p, o in inferred if p == SC.placedBy]),
        "usedInTransitively": len(
            [1 for s, p, o in inferred if p == SC.usedInTransitively]
        ),
        "hasProductionAssociation": len(
            [1 for s, p, o in inferred if p == SC.hasProductionAssociation]
        ),
        "structurallyExposesOrder": len(
            [1 for s, p, o in inferred if p == SC.structurallyExposesOrder]
        ),
        "structurallyExposesCustomer": len(
            [1 for s, p, o in inferred if p == SC.structurallyExposesCustomer]
        ),
        "direct_usedIn_not_made_transitive": not any(
            p == SC.usedIn and (s, SC.usedIn, o) not in before
            for s, p, o in inferred
        ),
        "accepted_triple_count": len(before),
        "inferred_domain_triple_count": len(inferred),
    }
    if result.incompatible:
        report["status"] = "incompatible_not_validated"
    elif not report["accepted_unchanged"]:
        report["status"] = "accepted_graph_mutated"
    else:
        report["status"] = "closure_without_detected_incompatibility"
    return report
