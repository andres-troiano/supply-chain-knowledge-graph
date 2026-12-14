"""Convert a captured ProvenanceBundle into a provenance snapshot reference."""

from __future__ import annotations

from supply_chain_kg.ontology.provenance.snapshot import (
    ProvenanceNode,
    ProvenanceRelationship,
    ProvenanceSnapshot,
)
from supply_chain_kg.provenance.models import ProvenanceBundle

ROLE_TO_REL = {
    ("decision", "fact", "supports"): "PROV_SUPPORTS_FACT",
    ("decision", "fact", "relates_non_supporting"): "PROV_RELATES_TO_FACT",
    ("decision", "fact", "negative"): "PROV_NEGATES_FACT",
    ("decision", "fact", "unresolved"): "PROV_RELATES_TO_FACT",
    ("decision", "attribute", "supports"): "PROV_SUPPORTS_ATTRIBUTE",
    ("source_record", "fact", "supports"): "PROV_SUPPORTS_FACT",
    ("source_record", "attribute", "supports"): "PROV_SUPPORTS_ATTRIBUTE",
}


def snapshot_from_bundle(
    bundle: ProvenanceBundle,
    *,
    world_id: str,
    snapshot_id: str,
    source_description: str,
) -> ProvenanceSnapshot:
    documents = [
        ProvenanceNode(
            "ProvDocument",
            item.document_id,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.documents
    ]
    assertions = [
        ProvenanceNode(
            "ProvAssertion",
            item.assertion_uid,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.assertions
    ]
    decisions = [
        ProvenanceNode(
            "ProvDecision",
            item.decision_uid,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.decisions
    ]
    facts = [
        ProvenanceNode(
            "CanonicalFact",
            item.fact_id,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.facts
    ]
    attribute_facts = [
        ProvenanceNode(
            "AttributeFact",
            item.attr_fact_id,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.attribute_facts
    ]
    source_records = [
        ProvenanceNode(
            "ProvSourceRecord",
            item.record_uid,
            {key: getattr(item, key) for key in item.__dataclass_fields__},
        )
        for item in bundle.source_records
    ]
    relationships: list[ProvenanceRelationship] = []
    for assertion in bundle.assertions:
        relationships.append(
            ProvenanceRelationship(
                "PROV_HAS_ASSERTION",
                "ProvDocument",
                assertion.document_id,
                "ProvAssertion",
                assertion.assertion_uid,
            )
        )
    for decision in bundle.decisions:
        relationships.append(
            ProvenanceRelationship(
                "PROV_HAS_DECISION",
                "ProvAssertion",
                decision.assertion_uid,
                "ProvDecision",
                decision.decision_uid,
            )
        )
    for attr in bundle.attribute_facts:
        if attr.owner_kind == "fact":
            relationships.append(
                ProvenanceRelationship(
                    "PROV_HAS_ATTRIBUTE",
                    "CanonicalFact",
                    attr.owner_id,
                    "AttributeFact",
                    attr.attr_fact_id,
                )
            )
    for link in bundle.support_links:
        rel_type = ROLE_TO_REL.get((link.source_kind, link.target_kind, link.role))
        if rel_type is None:
            continue
        start_label = "ProvDecision" if link.source_kind == "decision" else "ProvSourceRecord"
        end_label = "CanonicalFact" if link.target_kind == "fact" else "AttributeFact"
        relationships.append(
            ProvenanceRelationship(
                rel_type,
                start_label,
                link.source_id,
                end_label,
                link.target_id,
                {"contributed_attributes_json": link.contributed_attributes_json},
            )
        )
    return ProvenanceSnapshot(
        world_id=world_id,
        snapshot_id=snapshot_id,
        source_description=source_description,
        documents=documents,
        assertions=assertions,
        decisions=decisions,
        facts=facts,
        attribute_facts=attribute_facts,
        source_records=source_records,
        relationships=relationships,
        extraction_assumptions=(
            "Captured ProvenanceBundle reference. Not a live Neo4j extraction.",
        ),
    )
