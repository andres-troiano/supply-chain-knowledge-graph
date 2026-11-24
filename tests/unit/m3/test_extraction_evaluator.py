"""Unit tests for extraction evaluation metrics and alignment."""

from __future__ import annotations

from datetime import date

from supply_chain_kg.evaluation.document_corpus.annotations import (
    AnnotationProvenance,
    DocumentExtractionGold,
)
from supply_chain_kg.evaluation.extraction.alignment import align_events
from supply_chain_kg.evaluation.extraction.metrics import (
    Counts,
    evaluate_document_extraction,
    prf,
)
from supply_chain_kg.evaluation.extraction.oracle import OracleExtractor
from supply_chain_kg.knowledge_extraction.corpus import partition_root
from supply_chain_kg.knowledge_extraction.evidence import make_span
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    DocumentType,
    EntityMention,
    EventAttributeEvidence,
    EvidenceSpan,
    ExtractedIncident,
    LocalEventReference,
    MentionEntityType,
    MentionReference,
    Modality,
    OperatesAttributes,
    Polarity,
    Predicate,
    ProducesAttributes,
    SourceStance,
    TemporalScope,
)


def _gold(
    *,
    document_id: str = "EV01",
    mentions: list[EntityMention] | None = None,
    events: list[ExtractedIncident] | None = None,
    assertions: list[Assertion] | None = None,
) -> DocumentExtractionGold:
    return DocumentExtractionGold(
        document_id=document_id,
        mentions=mentions or [],
        events=events or [],
        assertions=assertions or [],
        provenance=AnnotationProvenance(
            authoring_method="manual",
            review_status="author_inspected",
        ),
    )


def _mention(mid: str, etype: MentionEntityType, surface: str, text: str) -> EntityMention:
    span = make_span(text, surface)
    return EntityMention(
        mention_id=mid,
        entity_type=etype,
        surface_form=surface,
        evidence_spans=[span],
    )


def _operates_assertion(
    aid: str,
    doc_id: str,
    sup_id: str,
    fac_id: str,
    text: str,
    *,
    modality: Modality = Modality.ASSERTED,
) -> Assertion:
    quote = text.strip()
    span = make_span(text, quote) if quote in text else EvidenceSpan(quote=quote, start=0, end=len(quote))
    return Assertion(
        assertion_id=aid,
        document_id=doc_id,
        subject_reference=MentionReference(
            entity_type=MentionEntityType.SUPPLIER, mention_id=sup_id
        ),
        predicate=Predicate.OPERATES,
        object_reference=MentionReference(
            entity_type=MentionEntityType.FACILITY, mention_id=fac_id
        ),
        polarity=Polarity.POSITIVE,
        modality=modality,
        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
        source_stance=SourceStance.ENDORSED,
        relationship_attributes=OperatesAttributes(),
        evidence_spans=[span],
    )


def test_prf_helper_matches_counts() -> None:
    c = prf(2, 1, 3)
    assert c.tp == 2 and c.fp == 1 and c.fn == 3
    assert c.f1 == 2 * 2 / (2 * 2 + 1 + 3)  # 4/8 = 0.5


def test_oracle_fixture_doc_near_perfect() -> None:
    docs = [
        d
        for d in __import__(
            "supply_chain_kg.knowledge_extraction.corpus", fromlist=["load_partition_documents"]
        ).load_partition_documents("fixture")
        if d.document_id == "FXDOC01"
    ]
    assert docs
    doc = docs[0]
    extractor = OracleExtractor(
        annotation_path=partition_root("fixture") / "annotations" / "FXDOC01.json"
    )
    result = extractor.extract(doc)
    assert result.grounded is not None
    from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle

    gold = load_annotation_bundle(
        partition_root("fixture") / "annotations" / "FXDOC01.json"
    ).extraction
    metrics = evaluate_document_extraction(
        document_id=doc.document_id,
        gold=gold,
        predicted_mentions=result.grounded.mentions,
        predicted_events=result.grounded.events,
        predicted_assertions=result.grounded.assertions,
        availability="available",
        grounding=result.grounded,
    )
    assert (metrics.mention_relaxed.f1 or 0) >= 0.95
    assert (metrics.relation.f1 or 0) >= 0.95
    assert (metrics.qualified_assertion.f1 or 0) >= 0.95


def test_reordering_predictions_unchanged_metrics() -> None:
    text = "Alpha Co. operates Beta Plant."
    gold = _gold(
        mentions=[
            _mention("GM1", MentionEntityType.SUPPLIER, "Alpha Co.", text),
            _mention("GM2", MentionEntityType.FACILITY, "Beta Plant", text),
        ],
        assertions=[_operates_assertion("GA1", "EV01", "GM1", "GM2", text)],
    )
    preds = gold.mentions
    metrics_a = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=list(reversed(preds)),
        predicted_events=[],
        predicted_assertions=gold.assertions,
        availability="available",
    )
    metrics_b = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=preds,
        predicted_events=[],
        predicted_assertions=gold.assertions,
        availability="available",
    )
    assert metrics_a.mention_relaxed == metrics_b.mention_relaxed
    assert metrics_a.relation == metrics_b.relation


def test_event_alignment_ignores_attribute_evidence_spans() -> None:
    """Spurious attribute quotes must not align unrelated predicted events."""
    text = (
        "An earthquake struck the Osaka region on 2026-01-19. "
        "Cascade Osaka Plant was confirmed affected, with operations halted. "
        "Forge Turin Plant, located in Turin, remained fully operational."
    )
    gold_event = ExtractedIncident(
        local_event_id="EV1",
        event_type="natural_disaster",
        event_description="Earthquake in Osaka region",
        evidence=[make_span(text, "An earthquake struck the Osaka region on 2026-01-19.")],
    )
    pred_quake = ExtractedIncident(
        local_event_id="EV1",
        event_type="earthquake",
        event_description="Earthquake in the Osaka region",
        evidence=[make_span(text, "An earthquake struck the Osaka region on 2026-01-19.")],
    )
    pred_unaffected = ExtractedIncident(
        local_event_id="EV3",
        event_type="operational_status",
        event_description="Forge Turin Plant remained fully operational",
        evidence=[
            make_span(text, "Forge Turin Plant, located in Turin, remained fully operational.")
        ],
        attribute_evidence=EventAttributeEvidence(
            occurrence_date=[
                make_span(text, "An earthquake struck the Osaka region on 2026-01-19.")
            ],
        ),
    )
    aligned = align_events([pred_quake, pred_unaffected], [gold_event])
    assert aligned.pred_to_gold.get("EV1") == "EV1"
    assert "EV3" not in aligned.pred_to_gold


def test_repeated_identical_surfaces_require_span_overlap() -> None:
    """Identical surface forms at disjoint offsets must not auto-align."""
    text = (
        "Acme site in the north continued operations. "
        "Separately, Acme site in the south halted shipments."
    )
    g1 = EntityMention(
        mention_id="G1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site",
        evidence_spans=[make_span(text, "Acme site")],  # first occurrence
    )
    # Second gold occurrence: manually place at second offset
    second_start = text.find("Acme site", g1.evidence_spans[0].end)
    g2 = EntityMention(
        mention_id="G2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site",
        evidence_spans=[
            EvidenceSpan(
                quote="Acme site",
                start=second_start,
                end=second_start + len("Acme site"),
            )
        ],
    )
    # Prediction only covers the first occurrence
    p1 = EntityMention(
        mention_id="P1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site",
        evidence_spans=[make_span(text, "Acme site")],
    )
    # Spurious second prediction with same surface but overlapping neither gold correctly
    # — place it on a non-overlapping window that does not cover G2
    wrong = EntityMention(
        mention_id="P2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site",
        evidence_spans=[
            EvidenceSpan(quote="Acme site", start=0, end=len("Acme site"))  # same as first
        ],
    )
    from supply_chain_kg.evaluation.extraction.alignment import align_mentions

    aligned = align_mentions([p1, wrong], [g1, g2])
    # At most one prediction can claim G1; G2 must remain unmatched without overlap
    assert "G2" not in aligned.pred_to_gold_relaxed.values()
    assert len(aligned.relaxed_pairs) == 1


def test_cross_type_contextual_ref_is_not_coreference() -> None:
    """Same-document contextual refs across types are not automatic coreference."""
    text = "Harbor Components LLC operates Salem Manufacturing Plant."
    supplier = EntityMention(
        mention_id="M1",
        entity_type=MentionEntityType.SUPPLIER,
        surface_form="Harbor Components LLC",
        evidence_spans=[make_span(text, "Harbor Components LLC")],
        contextual_references=["M2"],  # points at facility — not coref
    )
    facility = EntityMention(
        mention_id="M2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Salem Manufacturing Plant",
        evidence_spans=[make_span(text, "Salem Manufacturing Plant")],
    )
    from supply_chain_kg.evaluation.extraction.alignment import align_mentions

    aligned = align_mentions([supplier, facility], [supplier, facility])
    assert aligned.gold_to_local_entity["M1"] != aligned.gold_to_local_entity["M2"]


def test_same_type_contextual_ref_clusters_as_coreference() -> None:
    text = "Salem Manufacturing Plant expanded. The plant hired staff."
    m1 = EntityMention(
        mention_id="M1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Salem Manufacturing Plant",
        evidence_spans=[make_span(text, "Salem Manufacturing Plant")],
    )
    m2 = EntityMention(
        mention_id="M2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="The plant",
        evidence_spans=[make_span(text, "The plant")],
        contextual_references=["M1"],
    )
    from supply_chain_kg.evaluation.extraction.alignment import align_mentions

    aligned = align_mentions([m1, m2], [m1, m2])
    assert aligned.gold_to_local_entity["M1"] == aligned.gold_to_local_entity["M2"]


def test_exact_surface_relaxed_despite_broad_evidence_span() -> None:
    """Broader evidence passages must not block same-surface relaxed alignment."""
    text = "Alpha Works manufactures widgets at Alpha Works today."
    gold_m = EntityMention(
        mention_id="G1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Alpha Works",
        evidence_spans=[make_span(text, "Alpha Works")],
    )
    pred_m = EntityMention(
        mention_id="P1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Alpha Works",
        evidence_spans=[make_span(text, "Alpha Works manufactures widgets at Alpha Works today.")],
    )
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=_gold(mentions=[gold_m]),
        predicted_mentions=[pred_m],
        predicted_events=[],
        predicted_assertions=[],
        availability="available",
    )
    assert metrics.mention_relaxed.tp == 1
    assert metrics.mention_relaxed.fp == 0
    assert metrics.mention_relaxed.fn == 0
    assert metrics.mention_strict.tp == 0


def test_two_preds_one_gold_mention_max_one_tp() -> None:
    text = "Shared name Acme appears twice: Acme site and Acme site duplicate."
    gold = _gold(
        mentions=[_mention("G1", MentionEntityType.FACILITY, "Acme site", text)],
    )
    p1 = EntityMention(
        mention_id="P1",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site",
        evidence_spans=[make_span(text, "Acme site")],
    )
    p2 = EntityMention(
        mention_id="P2",
        entity_type=MentionEntityType.FACILITY,
        surface_form="Acme site duplicate",
        evidence_spans=[make_span(text, "Acme site duplicate")],
    )
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=[p1, p2],
        predicted_events=[],
        predicted_assertions=[],
        availability="available",
    )
    assert metrics.mention_relaxed.tp == 1
    assert metrics.mention_relaxed.fp == 1
    assert metrics.mention_relaxed.fn == 0


def test_duplicate_predictions_do_not_inflate_recall() -> None:
    text = "Only one Harbor Depot is mentioned: Harbor Depot."
    gold = _gold(
        mentions=[_mention("G1", MentionEntityType.FACILITY, "Harbor Depot", text)],
    )
    dup = _mention("P1", MentionEntityType.FACILITY, "Harbor Depot", text)
    dup2 = _mention("P2", MentionEntityType.FACILITY, "Harbor Depot", text)
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=[dup, dup2],
        predicted_events=[],
        predicted_assertions=[],
        availability="available",
    )
    assert metrics.mention_relaxed.tp == 1
    assert metrics.mention_relaxed.fp == 1
    assert metrics.mention_relaxed.fn == 0
    assert metrics.mention_relaxed.recall == 1.0


def test_incorrect_modality_splits_qualified_not_relation() -> None:
    text = "Gamma LLC operates Delta Works."
    gold = _gold(
        mentions=[
            _mention("GM1", MentionEntityType.SUPPLIER, "Gamma LLC", text),
            _mention("GM2", MentionEntityType.FACILITY, "Delta Works", text),
        ],
        assertions=[
            _operates_assertion("GA1", "EV01", "GM1", "GM2", text, modality=Modality.ASSERTED)
        ],
    )
    pred = _operates_assertion("PA1", "EV01", "PM1", "PM2", text, modality=Modality.POSSIBLE)
    pred = pred.model_copy(
        update={
            "subject_reference": MentionReference(
                entity_type=MentionEntityType.SUPPLIER, mention_id="PM1"
            ),
            "object_reference": MentionReference(
                entity_type=MentionEntityType.FACILITY, mention_id="PM2"
            ),
        }
    )
    pred_mentions = [
        _mention("PM1", MentionEntityType.SUPPLIER, "Gamma LLC", text),
        _mention("PM2", MentionEntityType.FACILITY, "Delta Works", text),
    ]
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=pred_mentions,
        predicted_events=[],
        predicted_assertions=[pred],
        availability="available",
    )
    assert metrics.relation.tp == 1
    assert metrics.qualified_assertion.tp == 0
    assert metrics.qualified_assertion.fp == 1


def test_two_incidents_same_facility_align_via_evidence() -> None:
    text = (
        "Incident A: flood at Northgate Plant on 1 January 2026. "
        "Incident B: unrelated outage also mentioning Northgate Plant."
    )
    ev_span_a = make_span(text, "flood at Northgate Plant on 1 January 2026")
    ev_span_b = make_span(text, "unrelated outage also mentioning Northgate Plant")
    gold_events = [
        ExtractedIncident(
            local_event_id="GE1",
            event_type="Flood",
            event_description="flood at Northgate Plant",
            evidence=[ev_span_a],
        ),
        ExtractedIncident(
            local_event_id="GE2",
            event_type="PowerOutage",
            event_description="unrelated outage also mentioning Northgate Plant",
            evidence=[ev_span_b],
        ),
    ]
    pred_events = [
        ExtractedIncident(
            local_event_id="PE1",
            event_type="Storm",
            event_description="flood at Northgate Plant on 1 January 2026",
            evidence=[ev_span_a],
        ),
        ExtractedIncident(
            local_event_id="PE2",
            event_type="Storm",
            event_description="unrelated outage also mentioning Northgate Plant",
            evidence=[ev_span_b],
        ),
    ]
    align = align_events(pred_events, gold_events)
    assert len(align.pairs) == 2
    assert set(align.pred_to_gold.values()) == {"GE1", "GE2"}


def test_operational_failure_counts_gold_as_fn() -> None:
    gold = _gold(
        mentions=[_mention("G1", MentionEntityType.ITEM, "Widget", "Widget only")],
        assertions=[],
    )
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=[],
        predicted_events=[],
        predicted_assertions=[],
        availability="operational_failure",
    )
    assert metrics.mention_relaxed == Counts(fn=1)
    assert metrics.relation.fn == 0


def test_empty_document_consistent() -> None:
    gold = _gold()
    metrics = evaluate_document_extraction(
        document_id="EV01",
        gold=gold,
        predicted_mentions=[],
        predicted_events=[],
        predicted_assertions=[],
        availability="empty_success",
    )
    assert metrics.mention_relaxed == Counts()
    assert metrics.relation == Counts()
    assert metrics.qualified_assertion == Counts()