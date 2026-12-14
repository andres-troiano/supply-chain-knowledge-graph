"""SPARQL competency queries over partitioned assertion and provenance graphs."""

from __future__ import annotations

import json
from typing import Any

from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import XSD

from supply_chain_kg.ontology.export.snapshot import CanonicalSnapshot
from supply_chain_kg.ontology.graphs import PARTITION_GRAPH_IRIS, SemanticGraphPartition
from supply_chain_kg.ontology.iri import provenance_iri, relationship_iri
from supply_chain_kg.ontology.provenance.snapshot import ProvenanceSnapshot

PREFIX = """
PREFIX sc: <https://supply-chain-kg.invalid/ontology#>
PREFIX ap: <https://supply-chain-kg.invalid/assertion-provenance#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""

G_ACCEPTED = PARTITION_GRAPH_IRIS[SemanticGraphPartition.ACCEPTED]
G_ASSERTION = PARTITION_GRAPH_IRIS[SemanticGraphPartition.ASSERTION]
G_PROVENANCE = PARTITION_GRAPH_IRIS[SemanticGraphPartition.PROVENANCE]


def _query(dataset: Dataset, sparql: str, **bindings):
    return dataset.query(PREFIX + sparql, initBindings=bindings)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _json_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def p1_supporting_sources(dataset: Dataset, world_id: str, fact_id: str) -> dict[str, Any]:
    proposition = provenance_iri(world_id, "proposition", fact_id)
    decision_rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?decision ?assertion ?document ?disposition ?polarity ?modality ?stance
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?decision a ap:ConstructionDecision ;
                      ap:supportsFact ?proposition .
            OPTIONAL {{ ?decision ap:disposition ?disposition }}
            OPTIONAL {{ ?decision ap:evaluatesAssertion ?assertion }}
          }}
          OPTIONAL {{
            GRAPH <{G_ASSERTION}> {{
              ?assertion ap:fromDocument ?document .
              OPTIONAL {{ ?assertion ap:polarity ?polarity }}
              OPTIONAL {{ ?assertion ap:modality ?modality }}
              OPTIONAL {{ ?assertion ap:sourceStance ?stance }}
            }}
          }}
        }}
        """,
        initBindings={"proposition": proposition},
    )
    record_rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?record
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?record a ap:SourceRecord ;
                    ap:supportsFact ?proposition .
          }}
        }}
        """,
        initBindings={"proposition": proposition},
    )
    supporting_assertions = []
    structured = []
    seen_decisions: set[str] = set()
    seen_records: set[str] = set()
    for row in decision_rows:
        decision_uid = dataset.graph(G_PROVENANCE).value(
            row.decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#decisionUid")
        )
        key = str(decision_uid)
        if key in seen_decisions:
            continue
        seen_decisions.add(key)
        assertion_uid = None
        document_id = None
        if row.assertion is not None:
            assertion_uid = dataset.graph(G_ASSERTION).value(
                row.assertion, URIRef("https://supply-chain-kg.invalid/assertion-provenance#assertionUid")
            )
        if row.document is not None:
            document_id = dataset.graph(G_ASSERTION).value(
                row.document, URIRef("https://supply-chain-kg.invalid/assertion-provenance#documentId")
            )
        supporting_assertions.append(
            {
                "decision_uid": _text(decision_uid),
                "assertion_uid": _text(assertion_uid),
                "document_id": _text(document_id),
                "disposition": _text(row.disposition),
                "polarity": _text(row.polarity),
                "modality": _text(row.modality),
                "source_stance": _text(row.stance),
                "evidence_role": "supports",
            }
        )
    for row in record_rows:
        record_uid = dataset.graph(G_PROVENANCE).value(
            row.record, URIRef("https://supply-chain-kg.invalid/assertion-provenance#recordUid")
        )
        key = str(record_uid)
        if key in seen_records:
            continue
        seen_records.add(key)
        structured.append(
            {
                "record_uid": _text(record_uid),
                "source_system": _text(
                    dataset.graph(G_PROVENANCE).value(
                        row.record, URIRef("https://supply-chain-kg.invalid/assertion-provenance#sourceSystem")
                    )
                ),
                "record_type": _text(
                    dataset.graph(G_PROVENANCE).value(
                        row.record, URIRef("https://supply-chain-kg.invalid/assertion-provenance#recordType")
                    )
                ),
                "record_key": _text(
                    dataset.graph(G_PROVENANCE).value(
                        row.record, URIRef("https://supply-chain-kg.invalid/assertion-provenance#recordKey")
                    )
                ),
                "evidence_role": "supports",
            }
        )
    proposition_found = (
        proposition,
        URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"),
        URIRef("https://supply-chain-kg.invalid/assertion-provenance#CanonicalProposition"),
    ) in dataset.graph(G_PROVENANCE)
    return {
        "found": proposition_found,
        "fact_id": fact_id,
        "supporting_assertions": sorted(supporting_assertions, key=lambda item: item["decision_uid"] or ""),
        "structured_records": sorted(structured, key=lambda item: item["record_uid"] or ""),
        "related_non_supporting": p_related(dataset, world_id, fact_id, "relates"),
        "negative_claims": p_related(dataset, world_id, fact_id, "negative"),
    }


def p_related(dataset: Dataset, world_id: str, fact_id: str, role: str) -> list[dict[str, Any]]:
    proposition = provenance_iri(world_id, "proposition", fact_id)
    predicate = "ap:relatesToFact" if role == "relates" else "ap:negatesFact"
    rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?decision ?assertion ?document ?disposition ?polarity ?modality ?stance ?reasons
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?decision {predicate} ?proposition .
            OPTIONAL {{ ?decision ap:disposition ?disposition }}
            OPTIONAL {{ ?decision ap:reasonCodesJson ?reasons }}
            OPTIONAL {{ ?decision ap:evaluatesAssertion ?assertion }}
          }}
          OPTIONAL {{
            GRAPH <{G_ASSERTION}> {{
              ?assertion ap:fromDocument ?document .
              OPTIONAL {{ ?assertion ap:polarity ?polarity }}
              OPTIONAL {{ ?assertion ap:modality ?modality }}
              OPTIONAL {{ ?assertion ap:sourceStance ?stance }}
            }}
          }}
        }}
        """,
        initBindings={"proposition": proposition},
    )
    out = []
    for row in rows:
        out.append(
            {
                "decision_uid": _text(dataset.graph(G_PROVENANCE).value(row.decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#decisionUid"))),
                "assertion_uid": _text(dataset.graph(G_ASSERTION).value(row.assertion, URIRef("https://supply-chain-kg.invalid/assertion-provenance#assertionUid"))) if row.assertion else None,
                "document_id": _text(dataset.graph(G_ASSERTION).value(row.document, URIRef("https://supply-chain-kg.invalid/assertion-provenance#documentId"))) if row.document else None,
                "disposition": _text(row.disposition),
                "reason_codes": _json_list(_text(row.reasons)),
                "polarity": _text(row.polarity),
                "modality": _text(row.modality),
                "source_stance": _text(row.stance),
                "evidence_role": "relates_non_supporting" if role == "relates" else "negative",
            }
        )
    return sorted(out, key=lambda item: item["decision_uid"] or "")


def _canonical_attribute_value(accepted: CanonicalSnapshot, owner_kind: str, owner_id: str, attribute_name: str) -> Any:
    if owner_kind == "entity":
        for entity in accepted.entities:
            if entity.canonical_id == owner_id:
                return entity.attributes.get(attribute_name)
        return None
    if owner_kind == "fact":
        for rel in accepted.relationships:
            if rel.fact_id == owner_id:
                return rel.attributes.get(attribute_name)
        return None
    return None


def p2_p5_attribute_evidence(
    dataset: Dataset,
    accepted: CanonicalSnapshot,
    *,
    owner_kind: str,
    owner_id: str,
    attribute_name: str,
) -> dict[str, Any]:
    canonical_raw = _canonical_attribute_value(accepted, owner_kind, owner_id, attribute_name)
    canonical_str = None if canonical_raw is None else str(canonical_raw)
    rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?attr ?value ?valueType ?source ?kind ?decision ?record ?assertion ?document
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?attr a ap:AttributeProposition ;
                  ap:ownerKind ?ownerKind ;
                  ap:ownerId ?ownerId ;
                  ap:attributeName ?attributeName ;
                  ap:attributeValue ?value .
            OPTIONAL {{ ?attr ap:attributeValueType ?valueType }}
            OPTIONAL {{
              ?source ap:supportsAttribute ?attr .
              OPTIONAL {{ ?source a ap:ConstructionDecision . BIND("decision" AS ?kind) BIND(?source AS ?decision) }}
              OPTIONAL {{ ?source a ap:SourceRecord . BIND("source_record" AS ?kind) BIND(?source AS ?record) }}
              OPTIONAL {{ ?source ap:evaluatesAssertion ?assertion }}
            }}
          }}
          OPTIONAL {{
            GRAPH <{G_ASSERTION}> {{
              ?assertion ap:fromDocument ?document .
            }}
          }}
        }}
        """,
        initBindings={
            "ownerKind": URIRef  # placeholders replaced below
        },
    )
    # Use literal bindings through a second query with string FILTER to avoid RDFLib initBinding issues.
    rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?attr ?value ?valueType ?source ?decisionUid ?recordUid ?assertionUid ?documentId
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?attr a ap:AttributeProposition ;
                  ap:ownerKind ?ownerKind ;
                  ap:ownerId ?ownerId ;
                  ap:attributeName ?attributeName ;
                  ap:attributeValue ?value .
            FILTER(str(?ownerKind) = ?ownerKindValue)
            FILTER(str(?ownerId) = ?ownerIdValue)
            FILTER(str(?attributeName) = ?attributeNameValue)
            OPTIONAL {{ ?attr ap:attributeValueType ?valueType }}
            OPTIONAL {{
              ?source ap:supportsAttribute ?attr .
              OPTIONAL {{ ?source ap:decisionUid ?decisionUid }}
              OPTIONAL {{ ?source ap:recordUid ?recordUid }}
              OPTIONAL {{ ?source ap:evaluatesAssertion ?assertion }}
            }}
          }}
          OPTIONAL {{
            GRAPH <{G_ASSERTION}> {{
              ?assertion ap:assertionUid ?assertionUid .
              ?assertion ap:fromDocument ?document .
              ?document ap:documentId ?documentId .
            }}
          }}
        }}
        """,
        initBindings={
            "ownerKindValue": Literal(owner_kind, datatype=XSD.string),
            "ownerIdValue": Literal(owner_id, datatype=XSD.string),
            "attributeNameValue": Literal(attribute_name, datatype=XSD.string),
        },
    )
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        attr_id = _text(dataset.graph(G_PROVENANCE).value(row.attr, URIRef("https://supply-chain-kg.invalid/assertion-provenance#attrFactId")))
        if attr_id is None:
            continue
        bucket = grouped.setdefault(
            attr_id,
            {
                "attr_fact_id": attr_id,
                "value": _text(row.value),
                "value_type": _text(row.valueType),
                "decision_evidence": [],
                "structured_evidence": [],
            },
        )
        if row.decisionUid:
            evidence = {
                "kind": "decision",
                "decision_uid": _text(row.decisionUid),
                "assertion_uid": _text(row.assertionUid),
                "document_id": _text(row.documentId),
            }
            if evidence not in bucket["decision_evidence"]:
                bucket["decision_evidence"].append(evidence)
        if row.recordUid:
            evidence = {"kind": "source_record", "record_uid": _text(row.recordUid)}
            if evidence not in bucket["structured_evidence"]:
                bucket["structured_evidence"].append(evidence)
    values = []
    for item in grouped.values():
        item["matches_canonical"] = canonical_str is not None and str(item["value"]) == canonical_str
        item["decision_evidence"] = sorted(item["decision_evidence"], key=lambda e: e["decision_uid"] or "")
        item["structured_evidence"] = sorted(item["structured_evidence"], key=lambda e: e["record_uid"] or "")
        values.append(item)
    values.sort(key=lambda item: item["attr_fact_id"])
    canonical_support = [item for item in values if item["matches_canonical"]]
    alternate_claims = [item for item in values if not item["matches_canonical"]]
    if not values:
        status = "unknown" if canonical_raw is None else "known_unprovenanced"
        found = False
    else:
        status = "known" if canonical_raw is not None else "canonical_absent_with_claims"
        found = True
    return {
        "found": found,
        "owner_kind": owner_kind,
        "owner_id": owner_id,
        "attribute_name": attribute_name,
        "canonical_value": canonical_raw,
        "status": status,
        "values": values,
        "canonical_support": canonical_support,
        "alternate_claims": alternate_claims,
    }


def p3_withheld_assertions(dataset: Dataset, *, fact_id: str | None = None, document_id: str | None = None) -> dict[str, Any]:
    if fact_id:
        related = p_related(dataset, _world_from_dataset(dataset), fact_id, "relates")
        negative = p_related(dataset, _world_from_dataset(dataset), fact_id, "negative")
        return {"scope": "fact", "fact_id": fact_id, "assertions": related + negative}
    if document_id:
        world_id = _world_from_dataset(dataset)
        document = provenance_iri(world_id, "document", document_id)
        rows = dataset.query(
            PREFIX
            + f"""
            SELECT ?decision ?assertion ?disposition ?reasons ?role ?status ?factId ?polarity
            WHERE {{
              GRAPH <{G_ASSERTION}> {{
                ?assertion ap:fromDocument ?document ;
                           ap:hasDecision ?decision .
                OPTIONAL {{ ?assertion ap:polarity ?polarity }}
              }}
              GRAPH <{G_PROVENANCE}> {{
                ?decision ap:disposition ?disposition .
                OPTIONAL {{ ?decision ap:reasonCodesJson ?reasons }}
                OPTIONAL {{ ?decision ap:supportRole ?role }}
                OPTIONAL {{ ?decision ap:materializationStatus ?status }}
                OPTIONAL {{ ?decision ap:canonicalFactId ?factId }}
              }}
              FILTER(?role != "supports" || ?status = "withheld" || ?status = "corroboration_only")
            }}
            """,
            initBindings={"document": document},
        )
        assertions = []
        for row in rows:
            assertions.append(
                {
                    "decision_uid": _text(dataset.graph(G_PROVENANCE).value(row.decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#decisionUid"))),
                    "disposition": _text(row.disposition),
                    "reason_codes": _json_list(_text(row.reasons)),
                    "support_role": _text(row.role),
                    "materialization_status": _text(row.status),
                    "fact_id": _text(row.factId),
                    "assertion_uid": _text(dataset.graph(G_ASSERTION).value(row.assertion, URIRef("https://supply-chain-kg.invalid/assertion-provenance#assertionUid"))),
                    "polarity": _text(row.polarity),
                    "document_id": document_id,
                }
            )
        return {
            "scope": "document",
            "document_id": document_id,
            "assertions": sorted(assertions, key=lambda item: item["decision_uid"] or ""),
        }
    raise ValueError("provide fact_id or document_id")


def _world_from_dataset(dataset: Dataset) -> str:
    graph = dataset.graph(G_PROVENANCE)
    for snapshot in graph.subjects(URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), URIRef("https://supply-chain-kg.invalid/assertion-provenance#Snapshot")):
        world = graph.value(snapshot, URIRef("https://supply-chain-kg.invalid/assertion-provenance#worldId"))
        if world is not None:
            return str(world)
    raise ValueError("dataset provenance graph has no snapshot world identity")


def p4_negative_claims_for_accepted(dataset: Dataset, world_id: str, fact_id: str) -> dict[str, Any]:
    proposition = provenance_iri(world_id, "proposition", fact_id)
    accepted = (proposition, URIRef("https://supply-chain-kg.invalid/assertion-provenance#acceptedInSnapshot"), None) in dataset.graph(G_PROVENANCE)
    return {
        "fact_id": fact_id,
        "accepted_in_snapshot": accepted,
        "negative_claims": p_related(dataset, world_id, fact_id, "negative") if accepted else [],
    }


def p6_unaccepted_propositions(dataset: Dataset) -> list[dict[str, Any]]:
    rows = dataset.query(
        PREFIX
        + f"""
        SELECT ?proposition ?factId ?predicate ?subject ?object
        WHERE {{
          GRAPH <{G_PROVENANCE}> {{
            ?proposition a ap:CanonicalProposition ;
                         ap:canonicalFactId ?factId .
            OPTIONAL {{ ?proposition ap:propositionPredicate ?predicate }}
            OPTIONAL {{ ?proposition ap:subjectCanonicalId ?subject }}
            OPTIONAL {{ ?proposition ap:objectCanonicalId ?object }}
            FILTER NOT EXISTS {{ ?proposition ap:acceptedInSnapshot ?snapshot }}
          }}
        }}
        """
    )
    out = []
    for row in rows:
        out.append(
            {
                "fact_id": _text(row.factId),
                "predicate": _text(row.predicate),
                "subject_id": _text(row.subject),
                "object_id": _text(row.object),
            }
        )
    return sorted(out, key=lambda item: item["fact_id"] or "")


def p7_decision_policy(dataset: Dataset, world_id: str, decision_uid: str) -> dict[str, Any]:
    decision = provenance_iri(world_id, "decision", decision_uid)
    graph = dataset.graph(G_PROVENANCE)
    if (decision, URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), URIRef("https://supply-chain-kg.invalid/assertion-provenance#ConstructionDecision")) not in graph:
        return {"found": False, "decision_uid": decision_uid}
    reasons = [str(value) for value in graph.objects(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#reasonCode"))]
    return {
        "found": True,
        "decision_uid": decision_uid,
        "disposition": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#disposition"))),
        "policy_version": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#policyVersion"))),
        "reason_codes": sorted(reasons),
        "materialization_status": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#materializationStatus"))),
        "support_role": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#supportRole"))),
    }


def p8_authorized_update(dataset: Dataset, world_id: str, decision_uid: str) -> dict[str, Any]:
    decision = provenance_iri(world_id, "decision", decision_uid)
    graph = dataset.graph(G_PROVENANCE)
    if (decision, URIRef("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"), URIRef("https://supply-chain-kg.invalid/assertion-provenance#AuthorizedUpdateRecord")) not in graph:
        return {"found": False, "decision_uid": decision_uid}
    assertion = graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#evaluatesAssertion"))
    evidence = []
    if assertion is not None:
        for span in dataset.graph(G_ASSERTION).objects(assertion, URIRef("https://supply-chain-kg.invalid/assertion-provenance#hasEvidence")):
            evidence.append(
                {
                    "quote": _text(dataset.graph(G_ASSERTION).value(span, URIRef("https://supply-chain-kg.invalid/assertion-provenance#quote"))),
                    "start": _text(dataset.graph(G_ASSERTION).value(span, URIRef("https://supply-chain-kg.invalid/assertion-provenance#startOffset"))),
                    "end": _text(dataset.graph(G_ASSERTION).value(span, URIRef("https://supply-chain-kg.invalid/assertion-provenance#endOffset"))),
                }
            )
    target = graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#updateTarget"))
    current = None
    if target is not None:
        current = dataset.graph(G_ACCEPTED).value(target, URIRef("https://supply-chain-kg.invalid/ontology#incidentStatus"))
    return {
        "found": True,
        "decision_uid": decision_uid,
        "incident_id": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#subjectCanonicalId"))),
        "update_attribute": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#updateAttribute"))),
        "previous_value": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#previousValue"))),
        "requested_value": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#requestedValue"))),
        "accepted_current_value": _text(current),
        "authorization_id": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#authorizationId"))),
        "authorized_by": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#authorizedBy"))),
        "authorization_reason": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#authorizationReason"))),
        "policy_version": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#policyVersion"))),
        "disposition": _text(graph.value(decision, URIRef("https://supply-chain-kg.invalid/assertion-provenance#disposition"))),
        "evidence": evidence,
    }


def implicit_union_would_assert_claim(dataset: Dataset) -> bool:
    """Return True if an uncontrolled default/union query could see claim triples as domain facts.

    Provenance queries must not use this union. The function exists for isolation tests.
    """
    query = PREFIX + """
    ASK { ?s sc:produces ?o }
    """
    # Query only the assertion graph; documentary claims must not appear as sc:produces.
    result = dataset.query(
        PREFIX
        + f"""
        ASK {{ GRAPH <{G_ASSERTION}> {{ ?s sc:produces ?o }} }}
        """
    )
    return bool(result.askAnswer)
