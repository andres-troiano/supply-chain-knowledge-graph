"""Representative fixture semantic checks (annotation correctness, not promotion code)."""

from __future__ import annotations

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.evaluation.document_corpus.dataset_io import load_and_validate
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.reference_graph import (
    pending_order_exposure,
    single_source_items,
)
from supply_chain_kg.knowledge_extraction.corpus import partition_root
from supply_chain_kg.knowledge_extraction.models import Modality, Polarity, Predicate


def _bundle(doc_id: str):
    return load_annotation_bundle(
        partition_root("fixture") / "annotations" / f"{doc_id}.json"
    )


def test_positive_incident_eligible() -> None:
    bundle = _bundle("FXDOC01")
    a2 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A2")
    assert a2.predicate == Predicate.AFFECTS
    assert a2.polarity == Polarity.POSITIVE
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A2")
    assert elig.disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT


def test_negative_incident_non_materializable() -> None:
    bundle = _bundle("FXDOC02")
    a2 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A2")
    assert a2.polarity == Polarity.NEGATIVE
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A2")
    assert elig.disposition == IntegrationDisposition.NEGATIVE_ASSERTION


def test_historical_incident_eligible() -> None:
    bundle = _bundle("FXDOC05")
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A1")
    assert elig.disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT
    event = bundle.extraction.events[0]
    assert event.reported_status == "resolved"


def test_planned_production_not_current_fact() -> None:
    bundle = _bundle("FXDOC11")
    a3 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A3")
    assert a3.modality == Modality.PLANNED
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A3")
    assert elig.disposition == IntegrationDisposition.PLANNED_OR_CONDITIONAL


def test_existing_production_relationship_corroboration_without_lead_time() -> None:
    bundle = _bundle("FXDOC11")
    a5 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A5")
    assert a5.relationship_attributes.lead_time_status == "missing"
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A5")
    assert elig.disposition == IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION


def test_production_cessation_dual_assertions() -> None:
    bundle = _bundle("FXDOC11")
    a2 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A2")
    a2b = next(a for a in bundle.extraction.assertions if a.assertion_id == "A2b")
    assert a2.polarity == Polarity.POSITIVE
    assert a2.temporal_scope.value == "historical"
    assert a2.relationship_attributes.ceased_as_of == "2023"
    assert a2b.polarity == Polarity.NEGATIVE
    assert a2b.temporal_scope.value == "current_at_publication"


def test_rejected_attributed_ownership_claim() -> None:
    from supply_chain_kg.knowledge_extraction.models import SourceStance

    bundle = _bundle("FXDOC12")
    a1 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A1")
    assert a1.source_stance == SourceStance.REJECTED
    assert a1.attributed_to == "trade directory"
    elig = next(e for e in bundle.eligibility if e.assertion_id == "A1")
    assert elig.disposition == IntegrationDisposition.REJECTED_OR_UNENDORSED


def test_possible_modality_without_condition() -> None:
    from supply_chain_kg.knowledge_extraction.models import SourceStance

    bundle = _bundle("FXDOC18")
    a1 = next(a for a in bundle.extraction.assertions if a.assertion_id == "A1")
    assert a1.modality == Modality.POSSIBLE
    assert a1.source_stance == SourceStance.REPORTED


def test_novel_incident_nonempty_pending_exposure() -> None:
    base = load_and_validate(partition_root("fixture") / "base_graph")
    final = load_and_validate(partition_root("fixture") / "expected_final_graph")
    novel_inc = next(i.id for i in final.incidents if i.id not in {x.id for x in base.incidents})
    # Prefer the Gothenburg flooding incident from FXDOC01
    from supply_chain_kg.knowledge_extraction.models import planned_canonical_incident_id

    flood_id = planned_canonical_incident_id("FXDOC01", "EV1")
    exposed = pending_order_exposure(final, flood_id)
    assert flood_id == novel_inc or flood_id in {i.id for i in final.incidents}
    assert "ORD-002" in exposed


def test_new_production_changes_single_source() -> None:
    base = load_and_validate(partition_root("fixture") / "base_graph")
    final = load_and_validate(partition_root("fixture") / "expected_final_graph")
    base_single = set(single_source_items(base))
    final_single = set(single_source_items(final))
    # ITM-004 is single-source in M1 (FAC-005 only); FXDOC09 adds FAC-002
    assert "ITM-004" in base_single
    assert "ITM-004" not in final_single
