"""X0 — Evaluation-only oracle extractor from gold document annotations.

The oracle must not be used as an ordinary runtime fallback. It does not
perform canonical entity linking and does not filter by eligibility labels.
"""

from __future__ import annotations

from pathlib import Path

from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.knowledge_extraction.grounding import (
    GroundingResult,
    grounded_to_raw,
    ground_raw_extraction,
)
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    EntityMention,
    ExtractedIncident,
    MentionEntityType,
)
from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAssertion,
    RawEndpointReference,
    RawEntityMention,
    RawEvidenceQuote,
    RawExtraction,
    RawIncidentEvent,
    RawEventAttributeEvidence,
)

ORACLE_VERSION = "m3.2-oracle-1.0.0"


class OracleExtractor:
    """Evaluation-only extractor. Accesses gold extraction annotations."""

    extractor_id = "X0"
    configuration_id = ORACLE_VERSION

    def __init__(self, annotation_path: Path | None = None, *, gold: RawExtraction | None = None):
        if annotation_path is None and gold is None:
            raise ValueError("OracleExtractor requires annotation_path or gold raw extraction")
        self.annotation_path = annotation_path
        self._gold = gold

    def extract(self, document: Document) -> ExtractionResult:
        raw = self._load_raw(document)
        grounded = ground_raw_extraction(document, raw)
        # Gold should already be grounded; still run structural validation.
        availability = "empty_success" if grounded.status == "empty" else "available"
        if grounded.status == "partial":
            availability = "partial"
        return ExtractionResult(
            document_id=document.document_id,
            extractor_id=self.extractor_id,
            configuration_id=self.configuration_id,
            availability=availability,
            raw=raw,
            grounded=grounded,
            metadata={"evaluation_only": True, "oracle_version": ORACLE_VERSION},
        )

    def _load_raw(self, document: Document) -> RawExtraction:
        if self._gold is not None:
            raw = self._gold.model_copy(deep=True)
            raw.document_id = document.document_id
            return raw
        assert self.annotation_path is not None
        bundle = load_annotation_bundle(self.annotation_path)
        gold = bundle.extraction
        # Ignore eligibility / identities — extraction content only.
        return grounded_gold_to_raw(
            document_id=document.document_id,
            mentions=gold.mentions,
            events=gold.events,
            assertions=gold.assertions,
        )


def grounded_gold_to_raw(
    *,
    document_id: str,
    mentions: list[EntityMention],
    events: list[ExtractedIncident],
    assertions: list[Assertion],
) -> RawExtraction:
    """Convert gold grounded annotations into raw quote form for the oracle path."""
    raw_mentions = [
        RawEntityMention(
            mention_id=m.mention_id,
            entity_type=m.entity_type,
            surface_form=m.surface_form,
            evidence_quotes=[
                RawEvidenceQuote(quote=s.quote, expected_start=s.start) for s in m.evidence_spans
            ],
            extracted_attributes=dict(m.extracted_attributes),
            contextual_references=list(m.contextual_references),
            notes=m.notes,
        )
        for m in mentions
    ]
    raw_events = []
    for e in events:
        raw_events.append(
            RawIncidentEvent(
                local_event_id=e.local_event_id,
                event_type=e.event_type,
                event_description=e.event_description,
                occurrence_date=e.occurrence_date,
                occurrence_date_text=e.occurrence_date_text,
                reported_status=e.reported_status,
                evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start) for s in e.evidence
                ],
                attribute_evidence=RawEventAttributeEvidence(
                    event_type=[
                        RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                        for s in e.attribute_evidence.event_type
                    ],
                    occurrence_date=[
                        RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                        for s in e.attribute_evidence.occurrence_date
                    ],
                    reported_status=[
                        RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                        for s in e.attribute_evidence.reported_status
                    ],
                ),
                attribute_notes=dict(e.attribute_notes),
            )
        )
    raw_assertions = []
    for a in assertions:
        subj = a.subject_reference
        obj = a.object_reference
        if subj.kind == "mention":
            subject = RawEndpointReference(
                kind="mention",
                entity_type=subj.entity_type,
                mention_id=subj.mention_id,
            )
        else:
            subject = RawEndpointReference(
                kind="local_event",
                entity_type=MentionEntityType.INCIDENT,
                local_event_id=subj.local_event_id,
            )
        if obj.kind == "mention":
            object_ = RawEndpointReference(
                kind="mention",
                entity_type=obj.entity_type,
                mention_id=obj.mention_id,
            )
        else:
            object_ = RawEndpointReference(
                kind="local_event",
                entity_type=MentionEntityType.INCIDENT,
                local_event_id=obj.local_event_id,
            )
        attrs = (
            a.relationship_attributes.model_dump()
            if a.relationship_attributes is not None
            and hasattr(a.relationship_attributes, "model_dump")
            else a.relationship_attributes
        )
        raw_assertions.append(
            RawAssertion(
                assertion_id=a.assertion_id,
                subject=subject,
                predicate=a.predicate,
                object=object_,
                polarity=a.polarity,
                modality=a.modality,
                temporal_scope=a.temporal_scope,
                source_stance=a.source_stance,
                attributed_to=a.attributed_to,
                relationship_attributes=attrs,
                evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                    for s in a.evidence_spans
                ],
                stance_evidence_quotes=[
                    RawEvidenceQuote(quote=s.quote, expected_start=s.start)
                    for s in a.stance_evidence_spans
                ],
                notes=a.notes,
            )
        )
    return RawExtraction(
        document_id=document_id,
        mentions=raw_mentions,
        events=raw_events,
        assertions=raw_assertions,
    )


def oracle_from_partition(
    partition: str,
    document_id: str,
    *,
    root: Path | None = None,
) -> OracleExtractor:
    from supply_chain_kg.knowledge_extraction.corpus import partition_root

    path = partition_root(partition, root) / "annotations" / f"{document_id}.json"
    return OracleExtractor(annotation_path=path)


def perfect_grounding_from_gold(
    document: Document,
    *,
    annotation_path: Path,
) -> GroundingResult:
    """Helper for tests: gold as grounded result after validation."""
    extractor = OracleExtractor(annotation_path=annotation_path)
    result = extractor.extract(document)
    assert result.grounded is not None
    return result.grounded
