"""Document, mention, incident-event, and assertion models for M3.

An extracted assertion represents what a source document *states* (or attributes
to another party). It is not automatically a fact accepted into the knowledge graph.

Lifecycle (do not collapse these concepts):
1. Textual mention
2. Extracted assertion
3. Grounded assertion (evidence-validated; later stages)
4. Canonically resolved assertion (entity linking; later stages)
5. Integration-eligible fact (promotion policy; later stages)
6. Materialized graph relationship (Neo4j write; later stages)

M3.1 implements typed representations and corpus artifacts only.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

NonEmptyStr = Annotated[str, Field(min_length=1)]
LocalId = Annotated[str, Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")]


class DocumentType(StrEnum):
    INCIDENT_REPORT = "incident_report"
    RISK_BULLETIN = "risk_bulletin"
    SUPPLIER_ANNOUNCEMENT = "supplier_announcement"


class MentionEntityType(StrEnum):
    SUPPLIER = "Supplier"
    FACILITY = "Facility"
    ITEM = "Item"
    INCIDENT = "Incident"


class Predicate(StrEnum):
    """In-scope predicates for M3 document extraction."""

    AFFECTS = "AFFECTS"  # Incident -> Facility
    PRODUCES = "PRODUCES"  # Facility -> Item
    OPERATES = "OPERATES"  # Supplier -> Facility


class Polarity(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"


class Modality(StrEnum):
    """Epistemic / speech-act status of the proposition (not confidence)."""

    ASSERTED = "asserted"  # Presented as having occurred / being valid
    POSSIBLE = "possible"  # Uncertain without an explicit governing condition
    PLANNED = "planned"  # Intended or scheduled action
    CONDITIONAL = "conditional"  # Depends on an explicit condition
    UNKNOWN = "unknown"  # Cannot classify more finely


class TemporalScope(StrEnum):
    """Temporal framing of the proposition relative to publication."""

    CURRENT_AT_PUBLICATION = "current_at_publication"
    HISTORICAL = "historical"
    FUTURE = "future"
    UNSPECIFIED = "unspecified"


class SourceStance(StrEnum):
    """Document stance toward the proposition (distinct from polarity/modality)."""

    ENDORSED = "endorsed"  # Document presents the proposition as valid
    REPORTED = "reported"  # Attributed to another source without clear endorsement
    REJECTED = "rejected"  # Document disputes or rejects the proposition
    UNCLEAR = "unclear"  # Stance cannot be determined reliably


# Predicate → (subject entity type, object entity type)
PREDICATE_ENDPOINT_TYPES: dict[Predicate, tuple[MentionEntityType, MentionEntityType]] = {
    Predicate.AFFECTS: (MentionEntityType.INCIDENT, MentionEntityType.FACILITY),
    Predicate.PRODUCES: (MentionEntityType.FACILITY, MentionEntityType.ITEM),
    Predicate.OPERATES: (MentionEntityType.SUPPLIER, MentionEntityType.FACILITY),
}


class EvidenceSpan(BaseModel):
    """Character-offset evidence against ``Document.text``.

    Offset convention (authoritative):
    - Zero-based indexing
    - End-exclusive
    - Unicode character offsets matching Python ``str`` slicing
    - Measured against ``Document.text`` only (title is metadata, not evidence text)

    Exact quote validation proves the substring occurs; it does not prove
    semantic entailment of an assertion.

    Future raw extraction may return quotations without offsets; offsets are
    recovered deterministically via ``evidence.align_quote_to_offsets``.
    The grounded assertion representation still requires exact offsets.
    """

    quote: NonEmptyStr
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def check_range(self) -> EvidenceSpan:
        if self.end < self.start:
            raise ValueError("evidence end must be >= start")
        if self.end - self.start != len(self.quote):
            raise ValueError(
                "evidence (end - start) must equal len(quote) under Unicode character offsets"
            )
        return self


class Document(BaseModel):
    """Source document used as extraction input.

    ``text`` is the single authoritative evidence-addressable string. The title
    is metadata and is **not** included in evidence offsets unless it also
    appears inside ``text``.
    """

    document_id: LocalId
    document_type: DocumentType
    title: NonEmptyStr
    publication_date: date
    source_name: NonEmptyStr
    language: Literal["en"] = "en"
    text: NonEmptyStr
    content_hash: str | None = None

    @field_validator("text")
    @classmethod
    def reject_null_bytes(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("document text must not contain null bytes")
        return value

    @model_validator(mode="after")
    def ensure_content_hash(self) -> Document:
        digest = content_hash_for_text(self.text)
        if self.content_hash is None:
            object.__setattr__(self, "content_hash", digest)
        elif self.content_hash != digest:
            raise ValueError(
                f"content_hash mismatch for {self.document_id}: "
                f"stored={self.content_hash} computed={digest}"
            )
        return self


def content_hash_for_text(text: str) -> str:
    """SHA-256 hex digest of UTF-8 encoded document text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EntityMention(BaseModel):
    """Document-local mention of a domain entity.

    Mentions do not carry canonical graph identifiers. Gold identity mappings
    belong in evaluation-only annotation artifacts.
    """

    mention_id: LocalId
    entity_type: MentionEntityType
    surface_form: NonEmptyStr
    evidence_spans: list[EvidenceSpan] = Field(default_factory=list)
    extracted_attributes: dict[str, Any] = Field(default_factory=dict)
    contextual_references: list[LocalId] = Field(default_factory=list)
    notes: str | None = None


class EventAttributeEvidence(BaseModel):
    """Optional per-attribute evidence for incident event fields."""

    event_type: list[EvidenceSpan] = Field(default_factory=list)
    occurrence_date: list[EvidenceSpan] = Field(default_factory=list)
    reported_status: list[EvidenceSpan] = Field(default_factory=list)


class ExtractedIncident(BaseModel):
    """Structured local incident event record (document-local identity).

    Future canonical incident identifiers are planned as:
    ``DOCINC-{document_id}-{local_event_id}``
    Cross-document event coreference is out of M3 mandatory scope.
    """

    local_event_id: LocalId
    event_type: str | None = None  # Original extracted label (may be non-canonical)
    event_type_normalized: str | None = None  # M1 IncidentType when deterministically mapped
    event_type_normalization: dict[str, Any] | None = None  # Rule/outcome audit record
    event_description: NonEmptyStr
    occurrence_date: date | None = None
    occurrence_date_text: str | None = None  # Preserve incomplete / ambiguous date wording
    reported_status: str | None = None  # Aligns with M1 IncidentStatus when known
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    attribute_evidence: EventAttributeEvidence = Field(default_factory=EventAttributeEvidence)
    attribute_notes: dict[str, str] = Field(default_factory=dict)


class MentionReference(BaseModel):
    """Reference to a document-local entity mention."""

    kind: Literal["mention"] = "mention"
    entity_type: MentionEntityType
    mention_id: LocalId


class LocalEventReference(BaseModel):
    """Reference to a document-local incident event record."""

    kind: Literal["local_event"] = "local_event"
    entity_type: Literal[MentionEntityType.INCIDENT] = MentionEntityType.INCIDENT
    local_event_id: LocalId


EndpointReference = Annotated[
    MentionReference | LocalEventReference,
    Field(discriminator="kind"),
]


class ProducesAttributes(BaseModel):
    """Typed attributes for PRODUCES assertions."""

    attribute_kind: Literal["produces"] = "produces"
    lead_time_days: int | None = None
    lead_time_text: str | None = None
    lead_time_status: Literal["stated", "missing", "ambiguous"] = "missing"
    ceased_as_of: str | None = None  # Calendar year or ISO date text when cessation is stated
    ceased_as_of_precision: Literal["year", "date", "unspecified"] | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def check_lead_time_consistency(self) -> ProducesAttributes:
        if self.lead_time_days is not None and self.lead_time_days < 0:
            raise ValueError("lead_time_days must be non-negative")
        if self.lead_time_status == "stated" and self.lead_time_days is None:
            raise ValueError("stated lead time requires lead_time_days")
        if self.lead_time_status == "missing" and self.lead_time_days is not None:
            raise ValueError("missing lead time must not set lead_time_days")
        if self.lead_time_status == "ambiguous" and self.lead_time_days is not None:
            raise ValueError("ambiguous lead time must not set a normalized lead_time_days")
        return self


class OperatesAttributes(BaseModel):
    """Typed attributes for OPERATES assertions."""

    attribute_kind: Literal["operates"] = "operates"
    notes: str | None = None


class AffectsAttributes(BaseModel):
    """Typed attributes for AFFECTS assertions."""

    attribute_kind: Literal["affects"] = "affects"
    notes: str | None = None


RelationshipAttributes = Annotated[
    ProducesAttributes | OperatesAttributes | AffectsAttributes,
    Field(discriminator="attribute_kind"),
]


class Assertion(BaseModel):
    """Typed relationship claim stated or attributed by a source document.

    Well-formed assertions may still be semantically unsupported by the text;
    that distinction is evaluated later. Negative / planned / historical /
    rejected claims are first-class and must not be collapsed into a confidence
    score.
    """

    assertion_id: LocalId
    document_id: LocalId
    subject_reference: EndpointReference
    predicate: Predicate
    object_reference: EndpointReference
    polarity: Polarity
    modality: Modality
    temporal_scope: TemporalScope
    source_stance: SourceStance = SourceStance.ENDORSED
    attributed_to: str | None = None
    relationship_attributes: ProducesAttributes | OperatesAttributes | AffectsAttributes | dict[str, Any] | None = None
    evidence_spans: list[EvidenceSpan] = Field(min_length=1)
    stance_evidence_spans: list[EvidenceSpan] = Field(default_factory=list)
    notes: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_attributes_input(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        predicate = data.get("predicate")
        attrs = data.get("relationship_attributes")
        if predicate is None:
            return data
        pred = Predicate(predicate) if not isinstance(predicate, Predicate) else predicate
        if attrs is None:
            data["relationship_attributes"] = _default_attributes(pred).model_dump()
        elif isinstance(attrs, dict):
            data["relationship_attributes"] = _coerce_attributes(pred, attrs).model_dump()
        elif isinstance(attrs, (ProducesAttributes, OperatesAttributes, AffectsAttributes)):
            coerced = _coerce_attributes(pred, attrs.model_dump())
            data["relationship_attributes"] = coerced.model_dump()
        return data

    @model_validator(mode="after")
    def check_endpoint_and_attributes(self) -> Assertion:
        expected_subj, expected_obj = PREDICATE_ENDPOINT_TYPES[self.predicate]
        subj_type = _endpoint_entity_type(self.subject_reference)
        obj_type = _endpoint_entity_type(self.object_reference)
        if subj_type != expected_subj or obj_type != expected_obj:
            raise ValueError(
                f"predicate {self.predicate} requires "
                f"{expected_subj}->{expected_obj}, got {subj_type}->{obj_type}"
            )
        if self.predicate == Predicate.AFFECTS:
            if self.subject_reference.kind != "local_event":
                raise ValueError("AFFECTS subject must be a local_event reference")
            if self.object_reference.kind != "mention":
                raise ValueError("AFFECTS object must be a mention reference")
        if self.predicate in {Predicate.PRODUCES, Predicate.OPERATES}:
            if self.subject_reference.kind != "mention" or self.object_reference.kind != "mention":
                raise ValueError(f"{self.predicate} endpoints must be mention references")

        attrs = self.relationship_attributes
        if isinstance(attrs, dict):
            object.__setattr__(
                self,
                "relationship_attributes",
                _coerce_attributes(self.predicate, attrs),
            )
        elif attrs is None:
            object.__setattr__(
                self,
                "relationship_attributes",
                _default_attributes(self.predicate),
            )
        else:
            expected = {
                Predicate.PRODUCES: ProducesAttributes,
                Predicate.OPERATES: OperatesAttributes,
                Predicate.AFFECTS: AffectsAttributes,
            }[self.predicate]
            if not isinstance(attrs, expected):
                object.__setattr__(
                    self,
                    "relationship_attributes",
                    _coerce_attributes(self.predicate, attrs.model_dump()),
                )
        return self


def _default_attributes(
    predicate: Predicate,
) -> ProducesAttributes | OperatesAttributes | AffectsAttributes:
    if predicate == Predicate.PRODUCES:
        return ProducesAttributes()
    if predicate == Predicate.OPERATES:
        return OperatesAttributes()
    return AffectsAttributes()


def _coerce_attributes(
    predicate: Predicate, data: dict[str, Any]
) -> ProducesAttributes | OperatesAttributes | AffectsAttributes:
    cleaned = dict(data)
    cleaned.pop("attribute_kind", None)
    if predicate == Predicate.PRODUCES:
        return ProducesAttributes.model_validate(cleaned)
    if predicate == Predicate.OPERATES:
        return OperatesAttributes.model_validate(cleaned)
    return AffectsAttributes.model_validate(cleaned)


def _endpoint_entity_type(ref: MentionReference | LocalEventReference) -> MentionEntityType:
    return MentionEntityType(ref.entity_type)


_DOC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")


def planned_canonical_incident_id(document_id: str, local_event_id: str) -> str:
    """Deterministic future graph id strategy (not materialized in M3.1)."""
    if not _DOC_ID_RE.match(document_id) or not _DOC_ID_RE.match(local_event_id):
        raise ValueError("invalid document_id or local_event_id for incident id strategy")
    return f"DOCINC-{document_id}-{local_event_id}"


# Materialization-relevant stance rule (documented for M3.3; not enforced as graph write).
MATERIALIZATION_ELIGIBLE_STANCES = frozenset({SourceStance.ENDORSED})
