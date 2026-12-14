"""Deterministic accepted-content digest.

Semantic equivalence is defined over the accepted RDF graph, not Turtle
statement order or serializer byte order. The digest hashes a sorted
N-Triples representation of accepted triples. Extraction timestamps and
manifest self-digests are excluded because they are not part of the graph.
"""

from __future__ import annotations

import hashlib

from rdflib import Graph


def canonical_ntriples(graph: Graph) -> str:
    lines = sorted(f"{s.n3()} {p.n3()} {o.n3()} ." for s, p, o in graph)
    return "\n".join(lines) + ("\n" if lines else "")


def content_digest(graph: Graph) -> str:
    payload = canonical_ntriples(graph).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
