"""Deterministic IRI construction for ontology fixtures and future RDF export."""

from __future__ import annotations

from urllib.parse import quote

from rdflib import URIRef

from supply_chain_kg.ontology.namespaces import INSTANCE_BASE, INSTANCE_ENTITY_TYPES, SC


class IriConstructionError(ValueError):
    """Raised when an IRI component cannot be encoded safely."""


def encode_iri_component(value: str) -> str:
    """Percent-encode one IRI path component.

    Encoding is deterministic and does not depend on Neo4j identifiers.
    Distinct encoded components remain distinct; this function does not
    assert OWL inequality between the resulting IRIs.
    """
    if not isinstance(value, str):
        raise IriConstructionError("IRI component must be a string")
    if value == "" or value.strip() != value:
        raise IriConstructionError(
            "IRI component must be non-empty and must not have leading or trailing whitespace"
        )
    return quote(value, safe="-._~")


def schema_term(local_name: str) -> URIRef:
    """Return a schema vocabulary IRI. Schema terms are not instance IRIs."""
    if not local_name or local_name.strip() != local_name:
        raise IriConstructionError("schema local name must be a non-empty token")
    return SC[local_name]


RELATION_PREDICATE_TOKENS: frozenset[str] = frozenset(
    {"operates", "produces", "used_in", "required_by", "places", "affects"}
)


def relationship_iri(
    world_id: str,
    predicate: str,
    subject_type: str,
    subject_id: str,
    object_type: str,
    object_id: str,
) -> URIRef:
    """Mint a stable accepted-relationship IRI.

    Identity depends on world, canonical predicate, and typed endpoint
    identities. It does not depend on Neo4j internal IDs, attribute values,
    export timestamps, or snapshot identifiers.
    """
    predicate_token = predicate.strip().lower().replace("-", "_")
    if predicate_token not in RELATION_PREDICATE_TOKENS:
        raise IriConstructionError(f"unsupported relationship predicate: {predicate!r}")
    subject = individual_iri(world_id, subject_type, subject_id)
    obj = individual_iri(world_id, object_type, object_id)
    world = encode_iri_component(world_id)
    return URIRef(
        f"{INSTANCE_BASE}world/{world}/relation/{predicate_token}/"
        f"{subject_type.strip().lower()}/{encode_iri_component(subject_id)}/"
        f"{object_type.strip().lower()}/{encode_iri_component(object_id)}"
    )
    # subject/obj construction validates typed endpoint identities.
    _ = (subject, obj)


PROVENANCE_RESOURCE_KINDS: frozenset[str] = frozenset(
    {
        "document",
        "assertion",
        "decision",
        "proposition",
        "attribute-proposition",
        "source-record",
        "evidence",
        "snapshot",
    }
)


def provenance_iri(world_id: str, resource_kind: str, persistent_id: str) -> URIRef:
    """Mint a world-scoped provenance or assertion resource IRI.

    Identity uses the existing persistent source identifier. Neo4j internal
    IDs, export timestamps, and snapshot membership are not part of stable
    proposition or assertion identity. Snapshot resources are the exception:
    their identifier is a snapshot identifier because they describe one
    membership view rather than a stable proposition.
    """
    kind = resource_kind.strip().lower()
    if kind not in PROVENANCE_RESOURCE_KINDS:
        raise IriConstructionError(f"unsupported provenance resource kind: {resource_kind!r}")
    world = encode_iri_component(world_id)
    ident = encode_iri_component(persistent_id)
    return URIRef(f"{INSTANCE_BASE}world/{world}/{kind}/{ident}")


def individual_iri(world_id: str, entity_type: str, canonical_id: str) -> URIRef:
    """Mint a domain individual IRI.

    Pattern: ``{namespace}/world/{world_id}/{entity_type}/{canonical_id}``.

    Independent worlds are distinct identity scopes. Snapshots of the same
    world should reuse the same world_id so individual identity remains stable.
    Different IRIs are not, by themselves, a proof of logical inequality.
    """
    entity_type_normalized = entity_type.strip().lower()
    if entity_type_normalized not in INSTANCE_ENTITY_TYPES:
        raise IriConstructionError(
            f"unsupported instance entity type: {entity_type!r}"
        )
    world = encode_iri_component(world_id)
    ident = encode_iri_component(canonical_id)
    return URIRef(
        f"{INSTANCE_BASE}world/{world}/{entity_type_normalized}/{ident}"
    )
