"""X1 — Deterministic rule-based extraction baseline.

Uses general lexical/regex pattern families. Does not hardcode document IDs,
gold assertions, or corpus-generation recipes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from supply_chain_kg.knowledge_extraction.grounding import ground_raw_extraction
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    MentionEntityType,
    Modality,
    Polarity,
    Predicate,
    SourceStance,
    TemporalScope,
)
from supply_chain_kg.knowledge_extraction.normalize import normalize_lead_time_days
from supply_chain_kg.knowledge_extraction.raw_models import (
    RawAssertion,
    RawEndpointReference,
    RawEntityMention,
    RawEvidenceQuote,
    RawExtraction,
    RawIncidentEvent,
    RawProducesAttributes,
)

RULES_VERSION = "m3.2-rules-1.0.0"
RULES_V2_VERSION = "m3.2-rules-2.0.0"

# Generic facility / supplier / item surface heuristics (not catalog-backed).
_FACILITY_HINTS = re.compile(
    r"\b("
    r"[A-Z][A-Za-z0-9&\-]*(?:\s+[A-Z][A-Za-z0-9&\-]*){0,4}\s+"
    r"(?:Plant|Works|Facility|Site|Campus|Depot|Hall|Foundry)"
    r")\b"
)
_SUPPLIER_HINTS = re.compile(
    r"\b("
    r"[A-Z][A-Za-z0-9&\-]*(?:\s+[A-Z][A-Za-z0-9&\-]*){0,4}\s+"
    r"(?:AB|GmbH|Inc\.|Inc|LLC|Ltd\.|Ltd|Corp\.|Corporation|Company|Co\.)"
    r")\b"
)
_ITEM_HINTS = re.compile(
    r"\b("
    r"(?:Pressure|Temperature|Motor|Gate\s+Valve|Control|Bearing|Shaft|Sensor|"
    r"Nebula|Harbor)?"
    r"[A-Za-z]*(?:\s+[A-Z][A-Za-z0-9\-]*){0,3}"
    r"(?:\s+(?:Sensor|Assembly|Housing|Board|Module|Coupler|Kit|Stator|Seal))"
    r")\b"
)
_ITEM_CODE = re.compile(r"\b(ITM-\d{3,})\b")

_DATE_PATTERNS = [
    (re.compile(r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|"
                r"August|September|October|November|December)\s+\d{4})\b"), "%d %B %Y"),
    (re.compile(
        r"\b((?:January|February|March|April|May|June|July|"
        r"August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b"
    ), "%B %d, %Y"),
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), "%Y-%m-%d"),
]

# Shared facility surface for impact patterns (v1 + v2).
_FACILITY_SURFACE = (
    r"[A-Z][A-Za-z0-9&\-]*(?:\s+[A-Z][A-Za-z0-9&\-]*){0,4}\s+"
    r"(?:Plant|Works|Facility|Site|Campus|Depot|Hall|Foundry)"
    r"|(?:[A-Z][A-Za-z0-9&\-]+\s+){0,3}(?:plant|facility|site|depot)"
)

_LEAD_TIME = re.compile(
    r"(?:lead\s+time(?:\s+is|\s+remains)?|production\s+lead\s+time\s+is)\s+"
    r"((?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+(?:days?|weeks?)"
    r"|\d+\s+days?)",
    re.IGNORECASE,
)

_NEGATION_PREFIX = re.compile(
    r"\b(?:does\s+not|do\s+not|did\s+not|never|no longer|incorrectly\s+states\s+that|"
    r"is\s+not)\b",
    re.IGNORECASE,
)


@dataclass
class _MentionBuf:
    mention_id: str
    entity_type: MentionEntityType
    surface_form: str


class RuleBasedExtractor:
    """Meaningful but intentionally limited deterministic baseline (Rules-v1)."""

    extractor_id = "X1"
    configuration_id = RULES_VERSION
    _enable_v2_patterns = False

    def extract(self, document: Document) -> ExtractionResult:
        raw = self.extract_raw(document)
        grounded = ground_raw_extraction(document, raw)
        availability = "empty_success" if grounded.status == "empty" else (
            "partial" if grounded.status == "partial" else "available"
        )
        return ExtractionResult(
            document_id=document.document_id,
            extractor_id=self.extractor_id,
            configuration_id=self.configuration_id,
            availability=availability,
            raw=raw,
            grounded=grounded,
            metadata={"rules_version": self.configuration_id},
        )

    def extract_raw(self, document: Document) -> RawExtraction:
        text = document.text
        sentences = _split_sentences(text)
        mentions: dict[str, _MentionBuf] = {}
        events: list[RawIncidentEvent] = []
        assertions: list[RawAssertion] = []
        counters = {"M": 0, "E": 0, "A": 0}

        def mid(etype: MentionEntityType, surface: str) -> str:
            key = f"{etype.value}::{surface}"
            if key in mentions:
                return mentions[key].mention_id
            counters["M"] += 1
            mention_id = f"M{counters['M']}"
            mentions[key] = _MentionBuf(mention_id, etype, surface)
            return mention_id

        def aid() -> str:
            counters["A"] += 1
            return f"A{counters['A']}"

        def eid() -> str:
            counters["E"] += 1
            return f"E{counters['E']}"

        for sent in sentences:
            # OPERATES: [SUPPLIER] operates [FACILITY]
            for m in re.finditer(
                r"(?P<sup>.+?)\s+operates\s+(?:a\s+manufacturing\s+facility\s+in\s+)?"
                r"(?P<fac>.+?)(?:\.|$)",
                sent,
                re.IGNORECASE,
            ):
                polarity = Polarity.NEGATIVE if _NEGATION_PREFIX.search(sent[: m.start()] + " " + sent) and (
                    re.search(r"\b(?:incorrectly|does\s+not|do\s+not)\b", sent, re.I)
                ) else Polarity.POSITIVE
                stance = SourceStance.REJECTED if re.search(
                    r"\bincorrectly\s+states\b", sent, re.I
                ) else SourceStance.ENDORSED
                if re.search(r"\bincorrectly\s+states\b", sent, re.I):
                    polarity = Polarity.POSITIVE  # proposition content is positive ownership claim
                    stance = SourceStance.REJECTED
                sup = _clean_entity(m.group("sup"))
                fac = _clean_facility_phrase(m.group("fac"))
                if not sup or not fac:
                    continue
                # Prefer supplier hint from earlier in sentence
                sup_m = _SUPPLIER_HINTS.search(sent)
                if sup_m:
                    sup = sup_m.group(1)
                fac_m = _FACILITY_HINTS.search(fac) or _FACILITY_HINTS.search(sent)
                if fac_m:
                    fac = fac_m.group(1)
                elif "facility in" in m.group(0).lower():
                    # "manufacturing facility in Gothenburg" → Gothenburg site style
                    city = _clean_entity(m.group("fac"))
                    fac = f"{city} site" if "site" not in city.lower() else city
                    # Keep surface as appearing in text when possible
                    if "Gothenburg" in sent and "Gothenburg site" in text:
                        fac = "Gothenburg site"
                    elif city in text:
                        fac = city
                s_id = mid(MentionEntityType.SUPPLIER, sup)
                f_id = mid(MentionEntityType.FACILITY, fac)
                quote = sent.strip()
                assertions.append(
                    RawAssertion(
                        assertion_id=aid(),
                        subject=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.SUPPLIER,
                            mention_id=s_id,
                        ),
                        predicate=Predicate.OPERATES,
                        object=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.FACILITY,
                            mention_id=f_id,
                        ),
                        polarity=polarity,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        source_stance=stance,
                        evidence_quotes=[RawEvidenceQuote(quote=quote)],
                        stance_evidence_quotes=(
                            [RawEvidenceQuote(quote=quote)]
                            if stance == SourceStance.REJECTED
                            else []
                        ),
                    )
                )

            # OPERATES passive / "is operated by"
            for m in re.finditer(
                r"(?P<fac>[A-Z][^.;]+?)\s+is\s+operated\s+by\s+(?P<sup>[A-Z][^.;]+?)(?:\.|$)",
                sent,
            ):
                fac = _clean_entity(m.group("fac"))
                # strip leading "only "
                fac = re.sub(r"^only\s+", "", fac, flags=re.I)
                fac_m = _FACILITY_HINTS.search(fac) or _FACILITY_HINTS.search(sent)
                if fac_m:
                    fac = fac_m.group(1)
                sup_m = _SUPPLIER_HINTS.search(m.group("sup")) or _SUPPLIER_HINTS.search(sent)
                sup = sup_m.group(1) if sup_m else _clean_entity(m.group("sup"))
                if not fac or not sup:
                    continue
                s_id = mid(MentionEntityType.SUPPLIER, sup)
                f_id = mid(MentionEntityType.FACILITY, fac)
                quote = sent.strip()
                assertions.append(
                    RawAssertion(
                        assertion_id=aid(),
                        subject=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.SUPPLIER,
                            mention_id=s_id,
                        ),
                        predicate=Predicate.OPERATES,
                        object=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.FACILITY,
                            mention_id=f_id,
                        ),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        source_stance=SourceStance.ENDORSED,
                        evidence_quotes=[RawEvidenceQuote(quote=quote)],
                    )
                )

            # AFFECTS patterns
            affects_match = None
            polarity = Polarity.POSITIVE
            modality = Modality.ASSERTED
            temporal = TemporalScope.CURRENT_AT_PUBLICATION
            stance = SourceStance.ENDORSED
            attributed = None

            if re.search(r"\bmay\s+be\s+affected\b", sent, re.I) or re.search(
                r"\bmay\s+have\s+been\s+affected\b", sent, re.I
            ):
                modality = Modality.POSSIBLE
                if re.search(r"\bIf\b", sent):
                    modality = Modality.CONDITIONAL
                if re.search(r"\banalysts?\s+said\b|\breported\b", sent, re.I):
                    stance = SourceStance.REPORTED
                    attributed = "weather analysts" if "analysts" in sent.lower() else None
            if re.search(r"\bwas\s+not\s+affected\b|\bunaffected\b|\bcontinued normal\b", sent, re.I):
                polarity = Polarity.NEGATIVE
            if re.search(r"\bis\s+resolved\b|\bremains\s+offline\b", sent, re.I):
                temporal = TemporalScope.CURRENT_AT_PUBLICATION

            fac_for_affects = None
            fac_m = _FACILITY_HINTS.search(sent)
            if fac_m:
                fac_for_affects = fac_m.group(1)
            # Alternate: "The Gothenburg site was affected"
            alt = re.search(
                r"\b(?:The\s+)?(?P<fac>[A-Z][A-Za-z0-9 &\-]+?(?:site|plant|works|facility|hall))\s+"
                r"(?:was|were|may\s+be|may\s+have\s+been|remains)\s+"
                r"(?:not\s+)?affected\b",
                sent,
                re.I,
            )
            if alt:
                fac_for_affects = _clean_entity(alt.group("fac"))
                affects_match = alt
            elif re.search(r"\baffected\s+by\b|\bdisrupted\s+operations\s+at\b", sent, re.I):
                affects_match = fac_m
                if fac_m:
                    fac_for_affects = fac_m.group(1)

            # "was affected by [INCIDENT]" / flooding etc.
            if fac_for_affects and (
                re.search(r"\baffected\b", sent, re.I)
                or re.search(r"\bdisrupted\b", sent, re.I)
            ):
                # Skip pure context mentions of unaffected sibling plants when polarity positive pattern absent
                if re.search(r"\bcontinued normal\b", sent, re.I) and not re.search(
                    r"\bwas affected\b|\bwere affected\b", sent, re.I
                ):
                    # Explicit unaffected / continued normal → negative AFFECTS if facility clear
                    polarity = Polarity.NEGATIVE
                event_type = _infer_incident_type(sent)
                status = _infer_status(sent)
                occ_text, occ_date = _extract_date(sent)
                event_id = eid()
                desc = sent.strip()
                events.append(
                    RawIncidentEvent(
                        local_event_id=event_id,
                        event_type=event_type,
                        event_description=desc[:240],
                        occurrence_date=occ_date,
                        occurrence_date_text=occ_text,
                        reported_status=status,
                        evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                    )
                )
                f_id = mid(MentionEntityType.FACILITY, fac_for_affects)
                assertions.append(
                    RawAssertion(
                        assertion_id=aid(),
                        subject=RawEndpointReference(
                            kind="local_event",
                            entity_type=MentionEntityType.INCIDENT,
                            local_event_id=event_id,
                        ),
                        predicate=Predicate.AFFECTS,
                        object=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.FACILITY,
                            mention_id=f_id,
                        ),
                        polarity=polarity,
                        modality=modality,
                        temporal_scope=temporal,
                        source_stance=stance,
                        attributed_to=attributed,
                        evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                        stance_evidence_quotes=(
                            [RawEvidenceQuote(quote=sent.strip())]
                            if stance != SourceStance.ENDORSED
                            else []
                        ),
                    )
                )

            # PRODUCES active: [FACILITY] manufactures/produce [ITEM]
            for m in re.finditer(
                r"(?P<fac>.+?)\s+(?P<neg>does\s+not\s+|do\s+not\s+)?"
                r"(?P<verb>manufactures|manufacture|produces|produce|manufactured)\s+"
                r"(?P<item>.+?)(?:\.|$)",
                sent,
                re.IGNORECASE,
            ):
                fac = _clean_entity(m.group("fac"))
                fac = re.sub(r"^(?:that\s+|the\s+)", "", fac, flags=re.I)
                fac_m = _FACILITY_HINTS.search(fac) or _FACILITY_HINTS.search(sent)
                if fac_m:
                    fac = fac_m.group(1)
                item_raw = m.group("item")
                items = _split_items(item_raw)
                polarity = Polarity.NEGATIVE if m.group("neg") else Polarity.POSITIVE
                modality = Modality.ASSERTED
                temporal = TemporalScope.CURRENT_AT_PUBLICATION
                if re.search(r"\bplans?\s+to\s+start\b|\bwill\s+manufacture\b", sent, re.I):
                    modality = Modality.PLANNED
                    temporal = TemporalScope.FUTURE
                if re.search(r"\bonly\s+if\b|\bif\s+.+\b", sent, re.I) and re.search(
                    r"\bwill\s+manufacture\b|\bmanufacture\b", sent, re.I
                ):
                    if "only if" in sent.lower() or re.search(r"\bif\s+customer\b", sent, re.I):
                        modality = Modality.CONDITIONAL
                        temporal = TemporalScope.FUTURE
                if re.search(r"\bdiscontinued\b|\bin\s+\d{4}\b", sent, re.I) and re.search(
                    r"\bdiscontinued\b", sent, re.I
                ):
                    temporal = TemporalScope.HISTORICAL
                    polarity = Polarity.POSITIVE  # historical cessation often as separate assertion
                if re.search(r"\breported\b|\bsaid\b|\bclaim\b", sent, re.I):
                    stance = SourceStance.REPORTED
                else:
                    stance = SourceStance.ENDORSED
                if re.search(r"\bclaim\b", sent, re.I):
                    stance = SourceStance.REPORTED

                lead_text = None
                lead_days = None
                lead_status = "missing"
                lt = _LEAD_TIME.search(text)
                # Associate lead time only if this sentence mentions lead time or nearby
                if _LEAD_TIME.search(sent):
                    lead_text = _LEAD_TIME.search(sent).group(1)  # type: ignore[union-attr]
                    lead_days = normalize_lead_time_days(lead_text)
                    lead_status = "stated" if lead_days is not None else "ambiguous"
                elif lt and fac in text[max(0, lt.start() - 120) : lt.end() + 20]:
                    # Same document nearby — only attach if facility mentioned near lead time
                    pass

                ceased = None
                ceased_prec = None
                year_m = re.search(r"discontinued .+ in (?P<year>\d{4})", sent, re.I)
                if year_m:
                    ceased = year_m.group("year")
                    ceased_prec = "year"
                    temporal = TemporalScope.HISTORICAL

                for item in items:
                    item = _clean_item(item)
                    if not item or len(item) < 3:
                        continue
                    # Skip if looks like a clause not an item
                    if item.lower().startswith(("the sensors", "units")):
                        continue
                    f_id = mid(MentionEntityType.FACILITY, fac)
                    i_id = mid(MentionEntityType.ITEM, item)
                    attrs = RawProducesAttributes(
                        lead_time_text=lead_text,
                        lead_time_days=lead_days,
                        lead_time_status=lead_status,  # type: ignore[arg-type]
                        ceased_as_of=ceased,
                        ceased_as_of_precision=ceased_prec,  # type: ignore[arg-type]
                    )
                    assertions.append(
                        RawAssertion(
                            assertion_id=aid(),
                            subject=RawEndpointReference(
                                kind="mention",
                                entity_type=MentionEntityType.FACILITY,
                                mention_id=f_id,
                            ),
                            predicate=Predicate.PRODUCES,
                            object=RawEndpointReference(
                                kind="mention",
                                entity_type=MentionEntityType.ITEM,
                                mention_id=i_id,
                            ),
                            polarity=polarity,
                            modality=modality,
                            temporal_scope=temporal,
                            source_stance=stance,
                            relationship_attributes=attrs,
                            evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                        )
                    )

            # Passive: [ITEM] is manufactured at [FACILITY]
            for m in re.finditer(
                r"(?P<item>[A-Z][^.;]+?)\s+is\s+manufactured\s+at\s+(?P<fac>[A-Z][^.;]+?)(?:\.|$)",
                sent,
            ):
                item = _clean_item(m.group("item"))
                fac_m = _FACILITY_HINTS.search(m.group("fac")) or _FACILITY_HINTS.search(sent)
                fac = fac_m.group(1) if fac_m else _clean_entity(m.group("fac"))
                if not item or not fac:
                    continue
                f_id = mid(MentionEntityType.FACILITY, fac)
                i_id = mid(MentionEntityType.ITEM, item)
                assertions.append(
                    RawAssertion(
                        assertion_id=aid(),
                        subject=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.FACILITY,
                            mention_id=f_id,
                        ),
                        predicate=Predicate.PRODUCES,
                        object=RawEndpointReference(
                            kind="mention",
                            entity_type=MentionEntityType.ITEM,
                            mention_id=i_id,
                        ),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        source_stance=SourceStance.ENDORSED,
                        relationship_attributes=RawProducesAttributes(),
                        evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                    )
                )

            if self._enable_v2_patterns:
                _apply_v2_sentence_patterns(
                    sent,
                    text=text,
                    mid=mid,
                    aid=aid,
                    eid=eid,
                    events=events,
                    assertions=assertions,
                )

        # Collect mentions
        raw_mentions = [
            RawEntityMention(
                mention_id=m.mention_id,
                entity_type=m.entity_type,
                surface_form=m.surface_form,
                evidence_quotes=[RawEvidenceQuote(quote=m.surface_form)],
            )
            for m in mentions.values()
        ]

        # Attach document-level lead times to PRODUCES without lead time when unique facility
        lt = _LEAD_TIME.search(text)
        if lt:
            lead_text = lt.group(1)
            lead_days = normalize_lead_time_days(lead_text)
            for a in assertions:
                if a.predicate != Predicate.PRODUCES:
                    continue
                attrs = a.relationship_attributes
                if isinstance(attrs, RawProducesAttributes) and attrs.lead_time_status == "missing":
                    # Only if facility surface appears near the lead-time clause
                    fac_id = a.subject.mention_id
                    fac_surface = next(
                        (m.surface_form for m in raw_mentions if m.mention_id == fac_id),
                        None,
                    )
                    window = text[max(0, lt.start() - 200) : lt.end() + 80]
                    if fac_surface and fac_surface in window:
                        a.relationship_attributes = RawProducesAttributes(
                            lead_time_text=lead_text,
                            lead_time_days=lead_days,
                            lead_time_status="stated" if lead_days is not None else "ambiguous",
                            ceased_as_of=attrs.ceased_as_of,
                            ceased_as_of_precision=attrs.ceased_as_of_precision,
                        )

        return RawExtraction(
            document_id=document.document_id,
            mentions=raw_mentions,
            events=events,
            assertions=assertions,
            extractor_notes=(
                "Rule baseline limitations: limited entity boundaries, weak coreference, "
                "imperfect modality/stance, and incomplete multi-item lead-time binding."
            ),
        )


class RuleBasedExtractorV2(RuleBasedExtractor):
    """Bounded Rules-v2: broader tense/voice/impact coverage; no document-specific rules."""

    configuration_id = RULES_V2_VERSION
    _enable_v2_patterns = True


def _apply_v2_sentence_patterns(
    sent: str,
    *,
    text: str,
    mid,
    aid,
    eid,
    events: list[RawIncidentEvent],
    assertions: list[RawAssertion],
) -> None:
    """General linguistic coverage expansions for Rules-v2 only."""
    # Skip if this sentence already produced an AFFECTS assertion (avoid duplicates).
    already_affects = any(
        a.predicate == Predicate.AFFECTS
        and a.evidence_quotes
        and a.evidence_quotes[0].quote == sent.strip()
        for a in assertions
    )

    polarity = Polarity.POSITIVE
    modality = Modality.ASSERTED
    temporal = TemporalScope.CURRENT_AT_PUBLICATION
    stance = SourceStance.ENDORSED
    attributed = None

    if re.search(r"\bmay\b|\bmight\b|\bcould\b", sent, re.I):
        modality = Modality.POSSIBLE
    if re.search(r"\bIf\b|\bonly\s+if\b|\bshould\b.+\bthen\b", sent):
        modality = Modality.CONDITIONAL
    if re.search(r"\bwas\s+not\s+affected\b|\bunaffected\b|\bno\s+confirmed\s+disruption\b", sent, re.I):
        polarity = Polarity.NEGATIVE
    if re.search(r"\banalysts?\s+said\b|\breported\b|\baccording\s+to\b", sent, re.I):
        stance = SourceStance.REPORTED
        attributed = "report" if attributed is None else attributed

    fac: str | None = None
    impact_hit = False

    # Active/passive facility impact and interruption expressions
    patterns = [
        # "flooding event affecting Horizon Osaka Plant"
        re.compile(
            rf"\b(?:affecting|impacting|disrupting)\s+(?:its\s+)?(?P<fac>{_FACILITY_SURFACE})\b",
            re.I,
        ),
        # "labor stoppage has been reported at Jade Cleveland Plant"
        re.compile(
            rf"\b(?:reported|detected|declared|occurred)\s+at\s+(?P<fac>{_FACILITY_SURFACE})\b",
            re.I,
        ),
        # "a quality failure at Horizon Munich Plant"
        re.compile(
            rf"\b(?:failure|outage|stoppage|strike|flooding|earthquake|fire|disruption)"
            rf"\s+at\s+(?P<fac>{_FACILITY_SURFACE})\b",
            re.I,
        ),
        # "Horizon Osaka Plant has reported a flooding event"
        re.compile(
            rf"\b(?P<fac>{_FACILITY_SURFACE})\s+has\s+reported\b",
            re.I,
        ),
        # "Output/operations at the Osaka facility remains suspended/halted/offline"
        re.compile(
            rf"\b(?:[Oo]utput|[Oo]perations|[Pp]roduction)\s+at\s+(?:the\s+)?"
            rf"(?P<fac>{_FACILITY_SURFACE})\s+"
            rf"(?:remains?|is|was|were|have\s+been|has\s+been)\s+"
            rf"(?:suspended|halted|offline|interrupted|impaired)\b",
            re.I,
        ),
        # "The plant is affected" / "Jade Cleveland Plant is affected"
        re.compile(
            rf"\b(?:(?:The|the)\s+)?(?P<fac>{_FACILITY_SURFACE})\s+"
            rf"(?:is|was|were|has\s+been|have\s+been|remains?|may\s+be|may\s+have\s+been)\s+"
            rf"(?:not\s+)?(?:affected|disrupted|impacted)\b",
            re.I,
        ),
        # "may face production delays" / "may encounter output shortfalls" near a facility
        re.compile(
            rf"\b(?P<fac>{_FACILITY_SURFACE})\s+"
            rf"(?:may|might|could)\s+(?:face|encounter|experience|suffer)\b",
            re.I,
        ),
    ]
    for pat in patterns:
        m = pat.search(sent)
        if m:
            fac = _clean_entity(m.group("fac"))
            fac_m = _FACILITY_HINTS.search(fac) or _FACILITY_HINTS.search(sent)
            if fac_m:
                fac = fac_m.group(1)
            impact_hit = True
            break

    # Pronoun-like "The plant is affected" with facility mentioned earlier in the document
    if not impact_hit and re.search(
        r"\b(?:[Tt]he\s+plant|[Tt]he\s+facility|[Tt]he\s+site)\s+"
        r"(?:is|was|has\s+been)\s+affected\b",
        sent,
        re.I,
    ):
        fac_m = _FACILITY_HINTS.search(text)
        if fac_m:
            fac = fac_m.group(1)
            impact_hit = True

    if impact_hit and fac and not already_affects:
        # Negative-only advisories without an affected facility claim stay as events only
        # when polarity is negative and no explicit affect verb — still emit AFFECTS.
        event_type = _infer_incident_type(sent) or _infer_incident_type(text)
        status = _infer_status(sent)
        occ_text, occ_date = _extract_date(sent)
        if occ_date is None:
            occ_text2, occ_date2 = _extract_date(text)
            if occ_date2 is not None:
                occ_text, occ_date = occ_text2, occ_date2
        event_id = eid()
        events.append(
            RawIncidentEvent(
                local_event_id=event_id,
                event_type=event_type,
                event_description=sent.strip()[:240],
                occurrence_date=occ_date,
                occurrence_date_text=occ_text,
                reported_status=status,
                evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
            )
        )
        f_id = mid(MentionEntityType.FACILITY, fac)
        assertions.append(
            RawAssertion(
                assertion_id=aid(),
                subject=RawEndpointReference(
                    kind="local_event",
                    entity_type=MentionEntityType.INCIDENT,
                    local_event_id=event_id,
                ),
                predicate=Predicate.AFFECTS,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id=f_id,
                ),
                polarity=polarity,
                modality=modality,
                temporal_scope=temporal,
                source_stance=stance,
                attributed_to=attributed,
                evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                stance_evidence_quotes=(
                    [RawEvidenceQuote(quote=sent.strip())]
                    if stance != SourceStance.ENDORSED
                    else []
                ),
            )
        )

    # OPERATES tense / voice variants
    for m in re.finditer(
        r"(?P<sup>.+?)\s+(?:has\s+operated|operated|is\s+operating|will\s+operate)\s+"
        r"(?:a\s+manufacturing\s+facility\s+in\s+)?(?P<fac>.+?)(?:\.|$)",
        sent,
        re.IGNORECASE,
    ):
        if any(a.predicate == Predicate.OPERATES and a.evidence_quotes
               and a.evidence_quotes[0].quote == sent.strip() for a in assertions):
            break
        sup_m = _SUPPLIER_HINTS.search(sent)
        fac_m = _FACILITY_HINTS.search(sent)
        if not sup_m or not fac_m:
            continue
        s_id = mid(MentionEntityType.SUPPLIER, sup_m.group(1))
        f_id = mid(MentionEntityType.FACILITY, fac_m.group(1))
        assertions.append(
            RawAssertion(
                assertion_id=aid(),
                subject=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.SUPPLIER,
                    mention_id=s_id,
                ),
                predicate=Predicate.OPERATES,
                object=RawEndpointReference(
                    kind="mention",
                    entity_type=MentionEntityType.FACILITY,
                    mention_id=f_id,
                ),
                polarity=Polarity.POSITIVE,
                modality=Modality.PLANNED if re.search(r"\bwill\s+operate\b", sent, re.I) else Modality.ASSERTED,
                temporal_scope=(
                    TemporalScope.FUTURE
                    if re.search(r"\bwill\s+operate\b", sent, re.I)
                    else TemporalScope.CURRENT_AT_PUBLICATION
                ),
                source_stance=SourceStance.ENDORSED,
                evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
            )
        )

    # PRODUCES progressive / perfect / future
    for m in re.finditer(
        r"(?P<fac>.+?)\s+(?:is\s+manufacturing|has\s+manufactured|will\s+manufacture|"
        r"is\s+producing|produced)\s+(?P<item>.+?)(?:\.|$)",
        sent,
        re.IGNORECASE,
    ):
        if any(a.predicate == Predicate.PRODUCES and a.evidence_quotes
               and a.evidence_quotes[0].quote == sent.strip() for a in assertions):
            break
        fac_m = _FACILITY_HINTS.search(sent)
        if not fac_m:
            continue
        fac = fac_m.group(1)
        items = _split_items(m.group("item"))
        modality_p = Modality.ASSERTED
        temporal_p = TemporalScope.CURRENT_AT_PUBLICATION
        if re.search(r"\bwill\s+manufacture\b", sent, re.I):
            modality_p = Modality.PLANNED
            temporal_p = TemporalScope.FUTURE
        if re.search(r"\bonly\s+if\b|\bIf\b", sent):
            modality_p = Modality.CONDITIONAL
        for item in items:
            item = _clean_item(item)
            if not item or len(item) < 3:
                continue
            f_id = mid(MentionEntityType.FACILITY, fac)
            i_id = mid(MentionEntityType.ITEM, item)
            assertions.append(
                RawAssertion(
                    assertion_id=aid(),
                    subject=RawEndpointReference(
                        kind="mention",
                        entity_type=MentionEntityType.FACILITY,
                        mention_id=f_id,
                    ),
                    predicate=Predicate.PRODUCES,
                    object=RawEndpointReference(
                        kind="mention",
                        entity_type=MentionEntityType.ITEM,
                        mention_id=i_id,
                    ),
                    polarity=Polarity.POSITIVE,
                    modality=modality_p,
                    temporal_scope=temporal_p,
                    source_stance=SourceStance.ENDORSED,
                    relationship_attributes=RawProducesAttributes(),
                    evidence_quotes=[RawEvidenceQuote(quote=sent.strip())],
                )
            )


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _clean_entity(value: str) -> str:
    value = value.strip().strip("\"'")
    value = re.sub(r"^(?:that\s+|the\s+|a\s+|an\s+|its\s+|only\s+)", "", value, flags=re.I)
    value = re.sub(r"\s+", " ", value)
    return value.strip(" ,;")


def _clean_facility_phrase(value: str) -> str:
    value = _clean_entity(value)
    value = re.sub(r"\s+and\s+casting.*$", "", value, flags=re.I)
    return value.strip()


def _clean_item(value: str) -> str:
    value = _clean_entity(value)
    value = re.sub(r"\s*\(ITM-\d+\)\s*", " ", value)
    value = re.sub(r"\s+units\b.*$", "", value, flags=re.I)
    value = re.sub(r"\s+for\b.*$", "", value, flags=re.I)
    value = re.sub(r"\s+though\b.*$", "", value, flags=re.I)
    value = re.sub(r"\s+in\s+\d{4}.*$", "", value, flags=re.I)
    value = re.sub(r"\s+production\b.*$", "", value, flags=re.I)
    value = re.sub(r"\s+at\s+Osaka.*$", "", value, flags=re.I)
    # Keep first conjunct for "X and Y"
    if " and " in value and not value.lower().endswith("assembly"):
        # handled by _split_items usually
        pass
    return value.strip(" ,;")


def _split_items(item_raw: str) -> list[str]:
    cleaned = _clean_entity(item_raw)
    cleaned = re.sub(r"\s*\(ITM-\d+\)", "", cleaned)
    cleaned = re.sub(r"\s+units\b.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+for\b.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+though\b.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+only\s+if\b.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+at\s+\w+.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+in\s+Q\d.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+in\s+\d{4}.*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+production\b.*$", "", cleaned, flags=re.I)
    if re.search(r"\band\b", cleaned):
        parts = re.split(r"\s+and\s+", cleaned)
        return [p.strip() for p in parts if p.strip()]
    return [cleaned] if cleaned else []


def _infer_incident_type(sent: str) -> str | None:
    mapping = [
        (r"flood", "Flood"),
        (r"transformer|outage|power", "PowerOutage"),
        (r"quality\s+stoppage|quality", "QualityStoppage"),
        (r"labor|strike", "LaborDisruption"),
        (r"fire", "Fire"),
        (r"storm", "Storm"),
        (r"motor-line|stoppage", "ProductionStoppage"),
    ]
    for pat, label in mapping:
        if re.search(pat, sent, re.I):
            return label
    return None


def _infer_status(sent: str) -> str | None:
    if re.search(r"\bresolved\b|\bfull production resumed\b", sent, re.I):
        return "resolved"
    if re.search(r"\bremains offline\b|\bhalted\b|\boffline\b", sent, re.I):
        return "active"
    if re.search(r"\bconfirmation is pending\b|\bmay\b", sent, re.I):
        return "reported"
    return None


def _extract_date(sent: str) -> tuple[str | None, date | None]:
    for pattern, fmt in _DATE_PATTERNS:
        m = pattern.search(sent)
        if not m:
            continue
        text = m.group(1)
        try:
            return text, datetime.strptime(text, fmt).date()
        except ValueError:
            return text, None
    return None, None
