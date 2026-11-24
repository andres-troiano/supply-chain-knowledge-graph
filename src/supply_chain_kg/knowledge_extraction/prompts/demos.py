"""Few-shot demonstrations drawn from the frozen fixture partition only."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.knowledge_extraction.corpus import load_document, partition_root
from supply_chain_kg.knowledge_extraction.prompts.common import DOCUMENT_USER_TEMPLATE

# Stable fixture demonstration set for L2 (covers required semantic phenomena).
L2_DEMO_DOCUMENT_IDS: tuple[str, ...] = (
    "FXDOC01",  # positive incident + OPERATES + unaffected sibling
    "FXDOC04",  # conditional modality
    "FXDOC09",  # PRODUCES + lead time
    "FXDOC11",  # negation / historical / planned / conditional production
    "FXDOC12",  # rejected stance + attribution
    "FXDOC18",  # possible+reported stance + OPERATES
)

DEMOS_VERSION = "m3.2-demos-fixture-1.0.0"


@dataclass(frozen=True)
class FewShotDemo:
    document_id: str
    partition: str
    user_text: str
    assistant_json: str
    content_hash: str


def _provider_payload_from_gold(gold: Any) -> dict[str, Any]:
    mentions = []
    for m in gold.mentions:
        mentions.append(
            {
                "mention_id": m.mention_id,
                "entity_type": m.entity_type.value,
                "surface_form": m.surface_form,
                "evidence_quotes": [{"quote": s.quote} for s in m.evidence_spans],
                "extracted_attributes": [
                    {"key": str(k), "value": str(v)}
                    for k, v in m.extracted_attributes.items()
                ],
                "contextual_references": list(m.contextual_references),
                "notes": m.notes,
            }
        )
    events = []
    for e in gold.events:
        events.append(
            {
                "local_event_id": e.local_event_id,
                "event_type": e.event_type,
                "event_description": e.event_description,
                "occurrence_date": e.occurrence_date.isoformat() if e.occurrence_date else None,
                "occurrence_date_text": e.occurrence_date_text,
                "reported_status": e.reported_status,
                "evidence_quotes": [{"quote": s.quote} for s in e.evidence],
                "attribute_evidence": {
                    "event_type": [
                        {"quote": s.quote} for s in e.attribute_evidence.event_type
                    ],
                    "occurrence_date": [
                        {"quote": s.quote} for s in e.attribute_evidence.occurrence_date
                    ],
                    "reported_status": [
                        {"quote": s.quote} for s in e.attribute_evidence.reported_status
                    ],
                },
                "attribute_notes": [
                    {"key": str(k), "value": str(v)} for k, v in e.attribute_notes.items()
                ],
            }
        )
    assertions = []
    for a in gold.assertions:
        attrs = (
            a.relationship_attributes.model_dump()
            if a.relationship_attributes is not None
            and hasattr(a.relationship_attributes, "model_dump")
            else None
        )
        item: dict[str, Any] = {
            "assertion_id": a.assertion_id,
            "subject": a.subject_reference.model_dump(mode="json"),
            "predicate": a.predicate.value,
            "object": a.object_reference.model_dump(mode="json"),
            "polarity": a.polarity.value,
            "modality": a.modality.value,
            "temporal_scope": a.temporal_scope.value,
            "source_stance": a.source_stance.value,
            "attributed_to": a.attributed_to,
            "evidence_quotes": [{"quote": s.quote} for s in a.evidence_spans],
            "stance_evidence_quotes": [
                {"quote": s.quote} for s in a.stance_evidence_spans
            ],
            "notes": a.notes,
            "produces_attributes": None,
            "operates_attributes": None,
            "affects_attributes": None,
        }
        if attrs and attrs.get("attribute_kind") == "produces":
            item["produces_attributes"] = attrs
        elif attrs and attrs.get("attribute_kind") == "operates":
            item["operates_attributes"] = attrs
        elif attrs and attrs.get("attribute_kind") == "affects":
            item["affects_attributes"] = attrs
        assertions.append(item)
    return {"mentions": mentions, "events": events, "assertions": assertions}


def load_l2_demos(*, root=None) -> list[FewShotDemo]:
    demos: list[FewShotDemo] = []
    p_root = partition_root("fixture", root)
    for doc_id in L2_DEMO_DOCUMENT_IDS:
        doc = load_document(p_root / "documents" / f"{doc_id}.json")
        gold = load_annotation_bundle(p_root / "annotations" / f"{doc_id}.json").extraction
        user = DOCUMENT_USER_TEMPLATE.format(
            document_type=doc.document_type.value,
            title=doc.title,
            publication_date=doc.publication_date.isoformat(),
            source_name=doc.source_name,
            text=doc.text,
        )
        assistant = json.dumps(
            _provider_payload_from_gold(gold),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(
            (doc.content_hash or "").encode() + assistant.encode("utf-8")
        ).hexdigest()
        demos.append(
            FewShotDemo(
                document_id=doc_id,
                partition="fixture",
                user_text=user,
                assistant_json=assistant,
                content_hash=digest,
            )
        )
    return demos


def demos_content_hash(demos: list[FewShotDemo]) -> str:
    blob = "".join(d.content_hash for d in demos)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
