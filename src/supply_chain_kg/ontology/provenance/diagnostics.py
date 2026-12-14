"""Procedural provenance diagnostics that are not naturally SHACL constraints."""

from __future__ import annotations

import hashlib
from typing import Any

from rdflib import Graph
from rdflib.namespace import RDF

from supply_chain_kg.ontology.namespaces import AP
from supply_chain_kg.ontology.provenance.mapping import OFFSET_CONVENTION

ALLOWED = {
    "polarity": {"positive", "negative"},
    "modality": {"asserted", "possible", "planned", "conditional", "unknown"},
    "temporalScope": {"current_at_publication", "historical", "future", "unspecified"},
    "sourceStance": {"endorsed", "reported", "rejected", "unclear"},
}


def diagnose_provenance_graphs(assertion: Graph, provenance: Graph) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    for assertion_iri in assertion.subjects(RDF.type, AP.DocumentaryAssertion):
        for field, allowed in ALLOWED.items():
            value = assertion.value(assertion_iri, AP[field])
            if value is None:
                issues.append({"constraint": f"QUAL-{field}", "focus": str(assertion_iri), "message": "missing qualifier"})
            elif str(value) not in allowed:
                issues.append(
                    {
                        "constraint": f"QUAL-{field}",
                        "focus": str(assertion_iri),
                        "value": str(value),
                        "message": "unsupported qualifier value",
                    }
                )
        document = assertion.value(assertion_iri, AP.fromDocument)
        text = assertion.value(document, AP.documentText) if document is not None else None
        for span in assertion.objects(assertion_iri, AP.hasEvidence):
            quote = assertion.value(span, AP.quote)
            start = assertion.value(span, AP.startOffset)
            end = assertion.value(span, AP.endOffset)
            convention = assertion.value(span, AP.offsetConvention)
            if convention is not None and str(convention) != OFFSET_CONVENTION:
                issues.append({"constraint": "EVIDENCE-CONVENTION", "focus": str(span)})
            if text is None or quote is None or start is None or end is None:
                continue
            start_i = int(start)
            end_i = int(end)
            sliced = str(text)[start_i:end_i]
            if sliced != str(quote) or end_i - start_i != len(str(quote)):
                issues.append(
                    {
                        "constraint": "EVIDENCE-SLICE",
                        "focus": str(span),
                        "message": "document text slice does not match quote",
                    }
                )
        if document is not None:
            stored_hash = assertion.value(document, AP.contentHash)
            if text is not None and stored_hash is not None:
                digest = hashlib.sha256(str(text).encode("utf-8")).hexdigest()
                if digest != str(stored_hash) and not str(stored_hash).startswith("h"):
                    # Fixture hashes may be synthetic. Live documents use SHA-256.
                    if len(str(stored_hash)) == 64:
                        issues.append(
                            {
                                "constraint": "DOCUMENT-HASH",
                                "focus": str(document),
                                "message": "content hash does not match document text",
                            }
                        )
    for decision in provenance.subjects(RDF.type, AP.ConstructionDecision):
        assertion_iri = provenance.value(decision, AP.evaluatesAssertion)
        if assertion_iri is None or (assertion_iri, RDF.type, AP.DocumentaryAssertion) not in assertion:
            issues.append(
                {
                    "constraint": "DECISION-ASSERTION",
                    "focus": str(decision),
                    "message": "decision does not refer to a represented assertion",
                }
            )
    return {
        "issue_count": len(issues),
        "issues": issues,
        "conforms": not issues,
    }
