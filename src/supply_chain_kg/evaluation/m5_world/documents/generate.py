"""Render M5.0 documentary scenarios into documents and gold annotations.

``generate_documentary_corpus`` plans scenarios (``scenarios.py``), renders each
into text with exact evidence offsets (``templates.py`` provides the wording)
and emits one ``DocumentEvaluationBundle`` per document using the shared M3
annotation models and helpers.

Determinism: all randomness derives from ``seed`` (planner) and
``Random(f"{seed}:{doc_id}")`` (per-document rendering).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from random import Random
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import (
    AssertionEligibilityGold,
    CanonicalFactGold,
    DocumentEvaluationBundle,
    EventIdentityGold,
    MentionIdentityGold,
)
from supply_chain_kg.evaluation.document_corpus.build_helpers import (
    bundle_from_parts,
    eligibility,
    event_identity,
    event_ref,
    identity,
    make_assertion,
    mention_ref,
    span,
)
from supply_chain_kg.evaluation.m5_world.coverage import SourceCoverageManifest
from supply_chain_kg.evaluation.m5_world.documents import templates as T
from supply_chain_kg.evaluation.m5_world.documents.scenarios import (
    AssertionSpec,
    DocumentScenario,
    EntityRef,
    EventSpec,
    plan_scenarios,
    scenario_counts,
)
from supply_chain_kg.knowledge_extraction.evidence import (
    find_exact_occurrences,
    validate_evidence_against_text,
)
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    EntityMention,
    EvidenceSpan,
    ExtractedIncident,
    MentionEntityType,
    Polarity,
    Predicate,
    planned_canonical_incident_id,
)
from supply_chain_kg.models import Dataset

CORPUS_ID = "m5.0-stage-a-documentary-1.0.0"
MIN_REPORT_WORDS = 165  # render target (>= the 150-word documented floor)
MAX_REPORT_WORDS = 400


@dataclass
class DocumentaryCorpusResult:
    documents: list[Document]
    bundles: list[DocumentEvaluationBundle]
    scenario_by_doc: dict[str, list[str]]
    scenarios: list[DocumentScenario]
    stats: dict[str, Any]
    review_sample_ids: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Text composition with exact offsets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Frag:
    text: str
    start: int

    def locate(self, sub: str) -> int | None:
        idx = self.text.find(sub)
        return None if idx < 0 else self.start + idx


class _Composer:
    def __init__(self) -> None:
        self.text = ""

    def raw(self, value: str) -> None:
        self.text += value

    def sentence(self, value: str) -> _Frag:
        frag = _Frag(value, len(self.text))
        self.text += value
        return frag


@dataclass
class _Unit:
    """A group of consecutive sentences that jointly express one or more claims."""

    sentences: dict[str, str]  # role -> sentence text (insertion order = text order)
    evidence: dict[str, list[str]] = field(default_factory=dict)  # assertion key -> roles
    stance_role: dict[str, str] = field(default_factory=dict)  # assertion key -> role
    attached: bool = False  # glued to the previous unit (no paragraph break)
    event_key: str | None = None
    cues: dict[str, str] = field(default_factory=dict)  # cause / date / status phrases
    frags: dict[str, _Frag] = field(default_factory=dict)


def _clean(sentence: str) -> str:
    """Capitalise and collapse accidental double periods (e.g. ``Inc.`` + ``.``)."""
    return re.sub(r"\.\.+", ".", T.ucfirst(sentence))


def _join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _item_text(ref: EntityRef) -> str:
    return f"{ref.surface} (item code {ref.product_code})" if ref.product_code else ref.surface


# ---------------------------------------------------------------------------
# Unit builders
# ---------------------------------------------------------------------------


def _event_unit(
    ev: EventSpec,
    specs: list[AssertionSpec],
    rng: Random,
    style: int,
    layout: str,
) -> _Unit:
    positives = [s for s in specs if s.polarity == Polarity.POSITIVE]
    kind = positives[0].surface_kind
    names = [s.obj.surface for s in positives]
    fields = {"facility": names[0], "facilities": _join_names(names)}
    sentences: dict[str, str] = {}
    cues: dict[str, str] = {}

    cause = T.pick(rng, T.CAUSES[ev.incident_type]) if ev.incident_type else None
    if kind == "affects_possible":
        claim = T.pick(rng, T.AFFECTS_POSSIBLE).format(cause=cause, **fields)
    elif kind == "affects_rejected":
        claim = T.pick(rng, T.AFFECTS_REJECTED_CLAIM).format(cause=cause, **fields)
    else:
        date_text = T.format_date(ev.occurrence_date, style)
        multi = len(positives) > 1
        if ev.incident_type is not None:
            pool = T.AFFECTS_TYPED_MULTI if multi else T.AFFECTS_TYPED
            claim = T.pick(rng, pool).format(
                cause=cause, Cause=T.ucfirst(cause), date=date_text, **fields
            )
        else:
            pool = T.AFFECTS_UNTYPED_MULTI if multi else T.AFFECTS_UNTYPED
            claim = T.pick(rng, pool).format(date=date_text, **fields)
        cues["date"] = date_text
    claim = _clean(claim)
    if cause:
        cues["cause"] = cause if cause in claim else T.ucfirst(cause)
    sentences["claim"] = claim

    unit = _Unit(sentences=sentences, event_key=ev.key, cues=cues)
    unit.evidence = {s.key: ["claim"] for s in specs if s.polarity == Polarity.POSITIVE}

    if kind == "affects_rejected":
        sentences["stance"] = _clean(T.pick(rng, T.REJECTION_SENTENCES))
        unit.stance_role = {s.key: "stance" for s in positives}
        return unit

    if ev.status is not None and kind == "affects_reported":
        status_sentence = _clean(T.pick(rng, T.STATUS_SENTENCES[ev.status]))
        sentences["status"] = status_sentence
        unit.cues["status"] = next(c for c in T.STATUS_CUES[ev.status] if c in status_sentence)

    if kind == "affects_reported":
        n_details = 2 if layout == "report" else (1 if rng.random() < 0.4 else 0)
        bank = T.DETAIL_SENTENCES[ev.incident_type] if ev.incident_type else T.NEUTRAL_DETAIL_SENTENCES
        for i, text in enumerate(rng.sample(bank, k=min(n_details, len(bank)))):
            sentences[f"detail{i}"] = _clean(text)
    return unit


def _lead_time_phrase(days: int, rng: Random) -> str:
    if days >= 14 and days % 7 == 0 and rng.random() < 0.4:
        return f"{days // 7} weeks"
    return f"{days} days"


def _produces_unit(spec: AssertionSpec, rng: Random) -> tuple[_Unit, dict[str, Any]]:
    fac = spec.subject
    item = spec.obj
    assert fac is not None
    fields = {"facility": fac.surface, "item": _item_text(item)}
    attrs = dict(spec.attributes)
    sentences: dict[str, str] = {}
    kind = spec.surface_kind
    if kind == "produces_new":
        claim = T.pick(rng, T.PRODUCES_NEW)
    elif kind == "produces_existing":
        claim = T.pick(rng, T.PRODUCES_EXISTING)
    elif kind == "produces_negative":
        claim = T.pick(rng, T.PRODUCES_NEGATIVE)
    elif kind == "produces_planned":
        claim = T.pick(rng, T.PRODUCES_PLANNED).replace("{horizon}", T.pick(rng, T.PLAN_HORIZONS))
    elif kind == "produces_conditional":
        claim = T.pick(rng, T.PRODUCES_CONDITIONAL)
    elif kind == "produces_historical":
        claim = T.pick(rng, T.PRODUCES_HISTORICAL).replace("{year}", str(attrs["ceased_as_of"]))
    elif kind == "produces_no_longer":
        claim = T.pick(rng, T.PRODUCES_NO_LONGER)
    else:  # pragma: no cover - guarded by planner
        raise ValueError(f"unknown PRODUCES surface kind: {kind}")
    sentences["claim"] = _clean(claim.format(**fields))
    evidence = ["claim"]

    status = attrs.get("lead_time_status", "missing")
    if kind in ("produces_new", "produces_existing"):
        if status == "stated":
            phrase = _lead_time_phrase(int(attrs["lead_time_days"]), rng)
            sentences["lead"] = _clean(T.pick(rng, T.LEAD_TIME_STATED).format(lead_time=phrase))
            evidence.append("lead")
            attrs["lead_time_text"] = phrase
        elif status == "ambiguous":
            text, cue = T.pick_pair(rng, T.LEAD_TIME_AMBIGUOUS)
            sentences["lead"] = _clean(text)
            evidence.append("lead")
            attrs["lead_time_text"] = cue
        elif spec.role.value == "novel_produces" and rng.random() < 0.7:
            sentences["lead"] = _clean(T.pick(rng, T.LEAD_TIME_MISSING))
    unit = _Unit(sentences=sentences, evidence={spec.key: evidence})
    return unit, attrs


def _simple_unit(spec: AssertionSpec, rng: Random) -> _Unit:
    if spec.predicate == Predicate.OPERATES:
        template = T.pick(rng, T.OPERATES_SENTENCES)
        sentence = template.format(supplier=spec.subject.surface, facility=spec.obj.surface)
    else:  # negative AFFECTS
        sentence = T.pick(rng, T.AFFECTS_NEGATIVE).format(facility=spec.obj.surface)
    return _Unit(sentences={"claim": _clean(sentence)}, evidence={spec.key: ["claim"]}, attached=True)


def _word_count(*parts: str) -> int:
    return sum(len(p.split()) for p in parts)


# ---------------------------------------------------------------------------
# Document rendering
# ---------------------------------------------------------------------------


def _render(
    sc: DocumentScenario,
    *,
    seed: int,
    facility_city: dict[str, str],
) -> tuple[Document, DocumentEvaluationBundle]:
    rng = Random(f"{seed}:{sc.doc_id}")
    style = rng.randrange(3)
    pub_text = T.format_date(sc.publication_date, style)

    # ---- build units -----------------------------------------------------
    units: list[_Unit] = []
    attrs_by_key: dict[str, dict[str, Any]] = {}
    specs_by_event: dict[str, list[AssertionSpec]] = {}
    for spec in sc.assertions:
        if spec.predicate == Predicate.AFFECTS:
            specs_by_event.setdefault(spec.event_key, []).append(spec)

    main_units: list[_Unit] = []
    attached_units: list[_Unit] = []
    for ev in sc.events:
        specs = specs_by_event.get(ev.key, [])
        positives = [s for s in specs if s.polarity == Polarity.POSITIVE]
        if positives:
            main_units.append(_event_unit(ev, specs, rng, style, sc.layout))
        for spec in specs:
            if spec.polarity == Polarity.NEGATIVE:
                attached_units.append(_simple_unit(spec, rng))
    for spec in sc.assertions:
        if spec.predicate == Predicate.PRODUCES:
            unit, attrs = _produces_unit(spec, rng)
            attrs_by_key[spec.key] = attrs
            main_units.append(unit)
        elif spec.predicate == Predicate.OPERATES:
            attached_units.append(_simple_unit(spec, rng))

    ambient_units: list[_Unit] = []
    if sc.doc_kind == "investment":
        amount = rng.choice([12, 18, 24, 30, 45, 60])
        s1 = T.pick(rng, T.INVESTMENT_DOC_SENTENCES).format(
            facility=sc.ambient_entities[0].surface, amount=amount
        )
        s2 = T.pick(rng, T.INVESTMENT_DOC_FOLLOWUPS)
        ambient_units.append(_Unit(sentences={"claim": _clean(s1), "follow": _clean(s2)}))
    elif sc.doc_kind == "unrelated":
        s1 = T.pick(rng, T.UNRELATED_DOC_SENTENCES).format(facility=sc.ambient_entities[0].surface)
        s2 = T.pick(rng, T.UNRELATED_DOC_FOLLOWUPS)
        ambient_units.append(_Unit(sentences={"claim": _clean(s1), "follow": _clean(s2)}))

    # Attached sentences follow the first main unit (OPERATES / negative AFFECTS).
    main_units = main_units or ambient_units
    units = main_units[:1] + attached_units + main_units[1:]

    # ---- context material ------------------------------------------------
    distractors = [_clean(d) for d in sc.distractor_text]
    opener = ""
    intro = ""
    outro = ""
    context: list[str] = []
    closer = ""
    if sc.layout == "bulletin":
        opener = T.pick(rng, T.BULLETIN_OPENERS).format(date=pub_text)
    elif sc.layout == "announcement":
        intro = T.pick(rng, T.ANNOUNCEMENT_INTROS)
        outro = T.pick(rng, T.ANNOUNCEMENT_OUTROS)
        context = rng.sample(T.ANNOUNCEMENT_CONTEXT, k=rng.randint(1, 3))
    else:
        closer = T.pick(rng, T.REPORT_CLOSERS)
        bank = list(T.REPORT_CONTEXT)
        rng.shuffle(bank)
        base_words = _word_count(
            closer,
            *distractors,
            *(s for u in units for s in u.sentences.values()),
            "City, 14 March 2026 —",
        )
        target_words = rng.randint(MIN_REPORT_WORDS, 300)
        n_ctx = 3
        while n_ctx < len(bank) and base_words + _word_count(*bank[:n_ctx]) < target_words:
            n_ctx += 1
        context = bank[:n_ctx]

    # ---- compose ---------------------------------------------------------
    comp = _Composer()
    first_fid = None
    for spec in sc.assertions:
        endpoint = spec.obj if spec.predicate == Predicate.AFFECTS else spec.subject
        if endpoint is not None and endpoint.entity_type == MentionEntityType.FACILITY:
            first_fid = endpoint.canonical_id or endpoint.underlying_id
            break
    paragraph_break = {"report": "\n\n", "announcement": "\n\n", "bulletin": " "}[sc.layout]

    if sc.layout == "report":
        city = facility_city.get(first_fid) if first_fid else None
        if city:
            comp.raw(f"{city}, {pub_text} \u2014 ")
    if opener:
        comp.raw(opener + " ")
    if intro:
        comp.raw(intro + paragraph_break)

    for idx, unit in enumerate(units):
        if idx > 0:
            comp.raw(" " if unit.attached else paragraph_break)
        for j, (role, sentence) in enumerate(unit.sentences.items()):
            if j > 0:
                comp.raw(" ")
            unit.frags[role] = comp.sentence(sentence)

    if context:
        chunk = 5 if sc.layout == "report" else len(context)
        for i in range(0, len(context), chunk):
            comp.raw(paragraph_break)
            comp.raw(" ".join(context[i : i + chunk]))
    if distractors:
        comp.raw(paragraph_break if sc.layout != "bulletin" else " ")
        comp.raw(" ".join(distractors))
    if closer:
        comp.raw(paragraph_break + closer)
    if outro:
        comp.raw(paragraph_break + outro)

    # Ensure short bulletins meet a modest length floor without shifting
    # earlier evidence offsets (padding is always appended).
    _BULLETIN_PAD = [
        "Regional planners continue to monitor lead-time and allocation updates across the network.",
        "This note is circulated for operational awareness and does not replace contractual notices.",
        "Further updates will be issued if the underlying conditions change.",
    ]
    if sc.layout == "bulletin":
        pad_i = 0
        while len(comp.text.split()) < 35 and pad_i < len(_BULLETIN_PAD):
            comp.raw(" " + _BULLETIN_PAD[pad_i])
            pad_i += 1

    text = comp.text.rstrip()  # rstrip only: leading offsets must stay stable

    document = Document(
        document_id=sc.doc_id,
        document_type=sc.document_type,
        title=sc.title,
        publication_date=sc.publication_date,
        source_name=sc.source_name,
        text=text,
    )

    bundle = _annotate(sc, document, units, attrs_by_key, facility_city)
    return document, bundle


# ---------------------------------------------------------------------------
# Annotation
# ---------------------------------------------------------------------------


def _span_at(text: str, quote: str, start: int) -> EvidenceSpan:
    occurrences = find_exact_occurrences(text, quote)
    for idx, occ in enumerate(occurrences):
        if occ.start == start:
            return span(text, quote, occurrence_index=idx)
    raise ValueError(f"quote not found at offset {start}: {quote!r}")


class _MentionRegistry:
    def __init__(self, text: str, facility_city: dict[str, str]) -> None:
        self.text = text
        self.facility_city = facility_city
        self.mentions: dict[tuple, EntityMention] = {}
        self.identities: dict[str, MentionIdentityGold] = {}
        self.starts: dict[str, set[int]] = {}

    def register(self, ref: EntityRef, frags: list[_Frag]) -> str:
        actual = None
        start = None
        for frag in frags:
            for cand in (ref.surface, T.ucfirst(ref.surface)):
                pos = frag.locate(cand)
                if pos is not None:
                    actual, start = cand, pos
                    break
            if actual:
                break
        if actual is None or start is None:
            raise ValueError(f"surface {ref.surface!r} not found in evidence sentences")
        ident = ref.canonical_id or f"~{ref.underlying_id or ref.surface.lower()}"
        key = (ref.entity_type, ident, actual)
        mention = self.mentions.get(key)
        if mention is None:
            mid = f"M{len(self.mentions) + 1}"
            attrs: dict[str, Any] = {}
            if ref.entity_type == MentionEntityType.ITEM:
                attrs["product_name"] = actual
                if ref.product_code:
                    attrs["product_code"] = ref.product_code
            elif ref.resolution == "ambiguous" and ref.entity_type == MentionEntityType.FACILITY:
                city = self.facility_city.get(ref.underlying_id or "")
                if city and city in ref.surface:
                    attrs["city"] = city
            mention = EntityMention(
                mention_id=mid,
                entity_type=ref.entity_type,
                surface_form=actual,
                evidence_spans=[],
                extracted_attributes=attrs,
            )
            self.mentions[key] = mention
            self.starts[mid] = set()
            self.identities[mid] = _identity_for(mid, ref)
        if start not in self.starts[mention.mention_id]:
            self.starts[mention.mention_id].add(start)
            mention.evidence_spans.append(_span_at(self.text, actual, start))
        return mention.mention_id


def _identity_for(mention_id: str, ref: EntityRef) -> MentionIdentityGold:
    if ref.resolution == "match":
        return identity(mention_id, ref.entity_type, "match", ref.canonical_id)
    if ref.resolution == "ambiguous":
        return identity(
            mention_id,
            ref.entity_type,
            "ambiguous",
            candidates=list(ref.candidate_ids),
            underlying=ref.underlying_id,
        )
    return identity(mention_id, ref.entity_type, "no_match")


def _annotate(
    sc: DocumentScenario,
    document: Document,
    units: list[_Unit],
    attrs_by_key: dict[str, dict[str, Any]],
    facility_city: dict[str, str],
) -> DocumentEvaluationBundle:
    text = document.text
    registry = _MentionRegistry(text, facility_city)
    unit_for_key: dict[str, _Unit] = {}
    for unit in units:
        for key in unit.evidence:
            unit_for_key[key] = unit
    unit_for_event = {u.event_key: u for u in units if u.event_key}

    # Events
    events: list[ExtractedIncident] = []
    event_identities: list[EventIdentityGold] = []
    local_id: dict[str, str] = {}
    for ev in sc.events:
        unit = unit_for_event.get(ev.key)
        if unit is None:
            continue
        lid = ev.key.upper()
        local_id[ev.key] = lid
        claim = unit.frags["claim"]
        event_specs = [a for a in sc.assertions if a.event_key == ev.key]
        names = [a.obj.surface for a in event_specs if a.polarity == Polarity.POSITIVE]
        if ev.incident_type is not None:
            label = T.TYPE_LABELS[ev.incident_type][0]
        else:
            label = "Operational disruption"
        kinds = {a.surface_kind for a in event_specs}
        prefix = "Alleged " if "affects_rejected" in kinds else "Possible " if "affects_possible" in kinds else ""
        description = f"{prefix}{label.lower() if prefix else label} at {_join_names(names)}"
        attr_ev: dict[str, list[EvidenceSpan]] = {"event_type": [], "occurrence_date": [], "reported_status": []}
        cause = unit.cues.get("cause")
        if cause:
            pos = claim.locate(cause)
            if pos is not None:
                attr_ev["event_type"].append(_span_at(text, cause, pos))
        date_text = unit.cues.get("date")
        if date_text and ev.occurrence_date is not None:
            pos = claim.locate(date_text)
            if pos is not None:
                attr_ev["occurrence_date"].append(_span_at(text, date_text, pos))
        status_cue = unit.cues.get("status")
        if status_cue and "status" in unit.frags:
            pos = unit.frags["status"].locate(status_cue)
            if pos is not None:
                attr_ev["reported_status"].append(_span_at(text, status_cue, pos))
        events.append(
            ExtractedIncident(
                local_event_id=lid,
                event_type=ev.incident_type.value if ev.incident_type else None,
                event_type_normalized=ev.incident_type.value if ev.incident_type else None,
                event_description=description,
                occurrence_date=ev.occurrence_date,
                occurrence_date_text=date_text if ev.occurrence_date else None,
                reported_status=ev.status.value if ev.status else None,
                evidence=[_span_at(text, claim.text, claim.start)],
                attribute_evidence={
                    "event_type": attr_ev["event_type"],
                    "occurrence_date": attr_ev["occurrence_date"],
                    "reported_status": attr_ev["reported_status"],
                },
            )
        )
        event_identities.append(
            event_identity(
                document.document_id,
                lid,
                cross_document_group=ev.reference_incident_id,
                notes="reports a reference incident" if ev.reference_incident_id else None,
            )
        )

    # Assertions + mentions
    assertions: list[Assertion] = []
    elig: list[AssertionEligibilityGold] = []
    facts: list[CanonicalFactGold] = []
    for spec in sc.assertions:
        akey = spec.key.upper()
        unit = unit_for_key[spec.key]
        evid_frags = [unit.frags[r] for r in unit.evidence[spec.key]]
        evidence_spans = [_span_at(text, f.text, f.start) for f in evid_frags]
        stance_spans: list[EvidenceSpan] = []
        if spec.key in unit.stance_role:
            sf = unit.frags[unit.stance_role[spec.key]]
            stance_spans = [_span_at(text, sf.text, sf.start)]

        if spec.predicate == Predicate.AFFECTS:
            subject = event_ref(local_id[spec.event_key])
            obj_mid = registry.register(spec.obj, evid_frags)
            obj = mention_ref(MentionEntityType.FACILITY, obj_mid)
            rel_attrs = None
        elif spec.predicate == Predicate.OPERATES:
            sub_mid = registry.register(spec.subject, evid_frags)
            obj_mid = registry.register(spec.obj, evid_frags)
            subject = mention_ref(MentionEntityType.SUPPLIER, sub_mid)
            obj = mention_ref(MentionEntityType.FACILITY, obj_mid)
            rel_attrs = None
        else:
            sub_mid = registry.register(spec.subject, evid_frags)
            obj_mid = registry.register(spec.obj, evid_frags)
            subject = mention_ref(MentionEntityType.FACILITY, sub_mid)
            obj = mention_ref(MentionEntityType.ITEM, obj_mid)
            raw = attrs_by_key[spec.key]
            rel_attrs = {k: v for k, v in raw.items() if v is not None or k == "lead_time_days"}
            rel_attrs = {k: v for k, v in rel_attrs.items() if not (k == "lead_time_days" and v is None)}

        assertions.append(
            make_assertion(
                assertion_id=akey,
                document_id=document.document_id,
                subject=subject,
                predicate=spec.predicate,
                obj=obj,
                polarity=spec.polarity,
                modality=spec.modality,
                temporal_scope=spec.temporal,
                evidence_spans=evidence_spans,
                relationship_attributes=rel_attrs,
                source_stance=spec.stance.value,
                stance_evidence_spans=stance_spans,
                notes=spec.notes,
            )
        )
        elig.append(eligibility(akey, spec.disposition.value, spec.notes))

        kind = spec.fact_kind
        if kind is None:
            continue
        fid = f"F{len(facts) + 1}"
        is_novel = kind == "novel"
        if spec.predicate == Predicate.PRODUCES:
            attrs = attrs_by_key[spec.key]
            facts.append(
                CanonicalFactGold(
                    fact_id=fid,
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=spec.subject.canonical_id,
                    object_canonical_id=spec.obj.canonical_id,
                    relationship_attributes=(
                        {"lead_time_days": attrs["lead_time_days"]}
                        if attrs.get("lead_time_status") == "stated"
                        else {}
                    ),
                    source_assertion_ids=[akey],
                    is_novel=is_novel,
                )
            )
        elif spec.predicate == Predicate.OPERATES:
            facts.append(
                CanonicalFactGold(
                    fact_id=fid,
                    predicate=Predicate.OPERATES,
                    subject_canonical_id=spec.subject.canonical_id,
                    object_canonical_id=spec.obj.canonical_id,
                    source_assertion_ids=[akey],
                    is_novel=False,
                )
            )
        else:
            ev = next(e for e in sc.events if e.key == spec.event_key)
            subject_id = (
                planned_canonical_incident_id(document.document_id, local_id[ev.key])
                if is_novel
                else ev.reference_incident_id
            )
            facts.append(
                CanonicalFactGold(
                    fact_id=fid,
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=subject_id,
                    object_canonical_id=spec.obj.canonical_id,
                    incident_attributes={
                        "type": ev.incident_type.value if ev.incident_type else None,
                        "start_date": ev.occurrence_date.isoformat() if ev.occurrence_date else None,
                        "status": ev.status.value if ev.status else None,
                    },
                    source_assertion_ids=[akey],
                    is_novel=is_novel,
                )
            )

    return bundle_from_parts(
        document_id=document.document_id,
        mentions=list(registry.mentions.values()),
        events=events,
        assertions=assertions,
        identities=list(registry.identities.values()),
        event_identities=event_identities,
        eligibility=elig,
        canonical_facts=facts,
        scenarios=list(sc.scenarios),
        provenance_notes=f"{CORPUS_ID}; templated generation with offset-exact evidence",
    )


# ---------------------------------------------------------------------------
# Validation, stats, review sample
# ---------------------------------------------------------------------------

_FORBIDDEN_TEXT = ("filing id", "scenario", "gold", "documentary_only", "disposition")


def _validate(
    documents: list[Document],
    bundles: list[DocumentEvaluationBundle],
    as_of_date: date,
) -> None:
    ids = [d.document_id for d in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate document ids")
    by_id = {b.extraction.document_id: b for b in bundles}
    for doc in documents:
        if doc.publication_date > as_of_date:
            raise ValueError(f"{doc.document_id} published after as_of_date")
        n_words = len(doc.text.split())
        if doc.document_type.value == "incident_report" and not 150 <= n_words <= MAX_REPORT_WORDS:
            raise ValueError(f"{doc.document_id}: incident report has {n_words} words")
        lowered = (doc.title + " " + doc.text).lower()
        for token in _FORBIDDEN_TEXT:
            if token in lowered:
                raise ValueError(f"{doc.document_id} contains forbidden marker {token!r}")
        bundle = by_id[doc.document_id]
        spans: list[EvidenceSpan] = []
        for m in bundle.extraction.mentions:
            spans += m.evidence_spans
        for e in bundle.extraction.events:
            spans += e.evidence
            spans += e.attribute_evidence.event_type
            spans += e.attribute_evidence.occurrence_date
            spans += e.attribute_evidence.reported_status
        for a in bundle.extraction.assertions:
            spans += a.evidence_spans + a.stance_evidence_spans
        for s in spans:
            issues = validate_evidence_against_text(doc.text, s)
            if issues:
                raise ValueError(f"{doc.document_id}: invalid evidence {s.quote!r}: {issues[0].message}")


_REVIEW_STRATA = [
    "documentary_only_affects",
    "partial_knowledge",
    "documentary_only_produces",
    "unknown_lead_time",
    "corroboration_produces",
    "attribute_conflict",
    "negative",
    "planned_or_conditional",
    "ambiguous_mention",
    "unresolved_mention",
    "distractor",
    "multi_event",
    "multi_assertion",
    "corroboration_affects",
    "ownership_context",
]


def _review_sample(scenarios: list[DocumentScenario], rng: Random, size: int = 14) -> list[str]:
    chosen: list[str] = []
    for tag in _REVIEW_STRATA:
        if len(chosen) >= size:
            break
        candidates = [s.doc_id for s in scenarios if tag in s.scenarios and s.doc_id not in chosen]
        if candidates:
            chosen.append(rng.choice(candidates))
    leftovers = [s.doc_id for s in scenarios if s.doc_id not in chosen]
    rng.shuffle(leftovers)
    while len(chosen) < min(10, len(scenarios)) and leftovers:
        chosen.append(leftovers.pop())
    return sorted(chosen)


def _stats(
    scenarios: list[DocumentScenario],
    documents: list[Document],
    bundles: list[DocumentEvaluationBundle],
    coverage: SourceCoverageManifest,
    as_of_date: date,
) -> dict[str, Any]:
    words = [len(d.text.split()) for d in documents]
    by_layout: dict[str, list[int]] = {}
    for sc, w in zip(scenarios, words):
        by_layout.setdefault(sc.layout, []).append(w)
    dispositions: Counter[str] = Counter()
    predicates: Counter[str] = Counter()
    roles: Counter[str] = Counter()
    n_assertions = 0
    novel_facts = corroboration_facts = 0
    for sc, b in zip(scenarios, bundles):
        for e in b.eligibility:
            dispositions[e.disposition.value] += 1
        for a in b.extraction.assertions:
            predicates[a.predicate.value] += 1
            n_assertions += 1
        for spec in sc.assertions:
            roles[spec.role.value] += 1
        for f in b.canonical_facts:
            if f.is_novel:
                novel_facts += 1
            else:
                corroboration_facts += 1
    covered_incidents = {
        ev.reference_incident_id
        for sc in scenarios
        for ev in sc.events
        if ev.reference_incident_id
    }
    covered_pairs = {
        (s.subject.canonical_id or s.subject.underlying_id, s.obj.canonical_id or s.obj.underlying_id)
        for sc in scenarios
        for s in sc.assertions
        if s.predicate == Predicate.PRODUCES
        and s.subject
        and (s.subject.canonical_id or s.subject.underlying_id)
        and (s.obj.canonical_id or s.obj.underlying_id)
    }
    doc_only_pairs = set(coverage.documentary_only_produces)
    pub_dates = sorted(d.publication_date for d in documents)
    return {
        "corpus_id": CORPUS_ID,
        "n_documents": len(documents),
        "n_assertions": n_assertions,
        "n_multi_assertion_documents": sum(1 for sc in scenarios if sc.multi_assertion),
        "documents_by_type": dict(Counter(d.document_type.value for d in documents)),
        "documents_by_layout": dict(Counter(sc.layout for sc in scenarios)),
        "assertions_by_predicate": dict(predicates),
        "assertions_by_role": dict(roles),
        "dispositions": dict(sorted(dispositions.items())),
        "canonical_facts": {"novel": novel_facts, "corroboration": corroboration_facts},
        "scenario_tag_counts": scenario_counts(scenarios),
        "words": {
            "min": min(words) if words else 0,
            "max": max(words) if words else 0,
            "mean": round(sum(words) / len(words), 1) if words else 0.0,
            "by_layout_mean": {k: round(sum(v) / len(v), 1) for k, v in sorted(by_layout.items())},
            "report_min": min(by_layout.get("report", [0])),
            "report_max": max(by_layout.get("report", [0])),
        },
        "publication_dates": {
            "first": pub_dates[0].isoformat() if pub_dates else None,
            "last": pub_dates[-1].isoformat() if pub_dates else None,
            "as_of_date": as_of_date.isoformat(),
        },
        "coverage": {
            "documentary_only_incidents_covered": len(
                covered_incidents & set(coverage.documentary_only_incident_ids)
            ),
            "documentary_only_incidents_total": len(coverage.documentary_only_incident_ids),
            "documentary_only_produces_covered": len(covered_pairs & doc_only_pairs),
            "documentary_only_produces_total": len(doc_only_pairs),
            "corroboration_produces_covered": len(
                covered_pairs & set(coverage.corroboration_produces)
            ),
            "corroboration_produces_total": len(coverage.corroboration_produces),
        },
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def generate_documentary_corpus(
    *,
    reference: Dataset,
    coverage: SourceCoverageManifest,
    item_aliases: dict[str, list[str]],
    seed: int,
    target_documents: int = 110,
    as_of_date: date = date(2026, 6, 1),
    document_id_prefix: str = "GDOC",
) -> DocumentaryCorpusResult:
    """Generate the documentary corpus and gold annotations for M5.0 Stage A.

    Novel vs. corroboration is derived from ``coverage``: PRODUCES pairs and
    incidents that remain observable in structured sources are corroboration,
    the withheld ones are novel.
    """
    rng = Random(seed)
    scenarios = plan_scenarios(
        reference=reference,
        coverage=coverage,
        rng=rng,
        target_documents=target_documents,
        item_aliases=item_aliases,
        as_of_date=as_of_date,
        document_id_prefix=document_id_prefix,
    )
    facility_city = {f.id: f.city for f in reference.facilities}

    documents: list[Document] = []
    bundles: list[DocumentEvaluationBundle] = []
    for sc in scenarios:
        doc, bundle = _render(sc, seed=seed, facility_city=facility_city)
        documents.append(doc)
        bundles.append(bundle)

    _validate(documents, bundles, as_of_date)
    scenario_by_doc = {sc.doc_id: list(sc.scenarios) for sc in scenarios}
    review = _review_sample(scenarios, Random(f"{seed}:review"))
    stats = _stats(scenarios, documents, bundles, coverage, as_of_date)
    stats["review_sample_size"] = len(review)
    return DocumentaryCorpusResult(
        documents=documents,
        bundles=bundles,
        scenario_by_doc=scenario_by_doc,
        scenarios=scenarios,
        stats=stats,
        review_sample_ids=review,
    )
