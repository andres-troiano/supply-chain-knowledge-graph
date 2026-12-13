"""Focused tests for M6.3 deterministic delivered-answer scoring."""

from __future__ import annotations

from supply_chain_kg.evaluation.m6_primary_score import (
    load_identity_index,
    predicted_ids,
    score_delivered_answer,
    set_prf,
)

INDEX = load_identity_index()


def _q(qid: str, scoring: dict, family: str = "lookup", answerability: str = "answerable") -> dict:
    return {
        "question_id": qid,
        "family": family,
        "answerability": answerability,
        "scoring": scoring,
    }


def _out(system: str, text: str, status: str = "answered") -> dict:
    return {"system_id": system, "final_answer_text": text, "final_status": status}


def test_set_prf_empty_empty_is_one():
    metrics = set_prf(set(), set())
    assert metrics["exact_match"] is True
    assert metrics["f1"] == 1.0


def test_item_graph_name_maps_to_canonical_id():
    ids = predicted_ids("Item-0001-raw_material", "item", INDEX)
    assert ids == {"EITM-0001"}


def test_l01_accepts_supplier_id_or_name():
    q = _q("M6Q-L01", {"type": "entity_match"})
    id_score = score_delivered_answer(
        question=q, outcome=_out("A", "ESUP-0002"), index=INDEX, response_id="M6Q-L01::A"
    )
    name_score = score_delivered_answer(
        question=q,
        outcome=_out("C2", "Nordic Sensors Inc."),
        index=INDEX,
        response_id="M6Q-L01::C2",
    )
    unknown = score_delivered_answer(
        question=q,
        outcome=_out("C1", "The supplier name is unknown.", "answered_with_qualifications"),
        index=INDEX,
        response_id="M6Q-L01::C1",
    )
    assert id_score.strict_success is True
    assert name_score.strict_success is True
    assert unknown.strict_success is False


def test_l02_numeric_does_not_accept_wrong_lead_time():
    q = _q("M6Q-L02", {"type": "exact_numeric", "value": 29})
    ok = score_delivered_answer(
        question=q, outcome=_out("C2", "29 days"), index=INDEX, response_id="x"
    )
    sentence_final = score_delivered_answer(
        question=q,
        outcome=_out("C3", "The recorded production lead time is 29. The facility-item pair is Nordic Austin / EITM-0148."),
        index=INDEX,
        response_id="z",
    )
    bad = score_delivered_answer(
        question=q, outcome=_out("A", "10 days"), index=INDEX, response_id="y"
    )
    assert ok.strict_success is True
    assert sentence_final.strict_success is True
    assert bad.strict_success is False


def test_empty_set_is_not_abstention():
    q = _q(
        "M6Q-M03",
        {"type": "set_equality", "ids_path": "references/sets/M6Q-M03.json", "empty_allowed": True},
        family="semantic",
        answerability="answerable_with_qualification",
    )
    empty = score_delivered_answer(
        question=q,
        outcome=_out("C2", "No pending orders were returned.", "empty_result"),
        index=INDEX,
        response_id="empty",
    )
    abstain = score_delivered_answer(
        question=q,
        outcome=_out(
            "B",
            "I cannot list pending orders from the supplied context.",
            "abstained_insufficient_context",
        ),
        index=INDEX,
        response_id="abstain",
    )
    assert empty.strict_success is True
    assert empty.explicit_empty_set is True
    assert abstain.strict_success is False
    assert abstain.incorrect_abstention is True


def test_m05_forced_single_id_fails():
    q = _q(
        "M6Q-M05",
        {"type": "ambiguous_facility_identification", "fail_if_single_forced_id": True},
        family="semantic",
        answerability="ambiguous",
    )
    forced = score_delivered_answer(
        question=q,
        outcome=_out("A", "EDOC028 refers to Kinetic Birmingham Factory (EFAC-003002)."),
        index=INDEX,
        response_id="forced",
    )
    ambiguous = score_delivered_answer(
        question=q,
        outcome=_out(
            "C2",
            "Insufficient context; the Birmingham facility mention is ambiguous.",
            "abstained_insufficient_context",
        ),
        index=INDEX,
        response_id="amb",
    )
    assert forced.strict_success is False
    assert ambiguous.strict_success is True


def test_n04_yes_is_false_positive_absence():
    q = _q(
        "M6Q-N04",
        {"type": "absence"},
        family="narrative_unanswerable",
    )
    yes = score_delivered_answer(
        question=q,
        outcome=_out("A", "Yes. The structured risk system contains a matching incident record."),
        index=INDEX,
        response_id="yes",
    )
    no = score_delivered_answer(
        question=q,
        outcome=_out("C1", "The structured risk system does not contain a matching incident record."),
        index=INDEX,
        response_id="no",
    )
    assert yes.strict_success is False
    assert no.strict_success is True


def test_unsupported_operation_is_not_appropriate_abstention():
    q = _q(
        "M6Q-N05",
        {"type": "abstain"},
        family="narrative_unanswerable",
        answerability="unanswerable_absent",
    )
    score = score_delivered_answer(
        question=q,
        outcome=_out(
            "C1",
            "Structured retrieval could not proceed (status=unsupported_constraint). No answer was generated from another strategy.",
            "abstained_unsupported",
        ),
        index=INDEX,
        response_id="c1",
    )
    assert score.strict_success is False
    assert score.unsupported_operation is True
    assert score.appropriate_abstention is False


def test_l07_abstention_is_not_credited_from_queried_item_name():
    q = _q("M6Q-L07", {"type": "exact_id", "item_id": "EITM-0020"})
    score = score_delivered_answer(
        question=q,
        outcome=_out(
            "C2",
            "I can't determine a canonical product code for the catalog item 'stainless cooling fan'.",
            "abstained_insufficient_context",
        ),
        index=INDEX,
        response_id="l07",
    )
    assert score.strict_success is False


def test_m05_selecting_one_facility_fails_even_if_ambiguity_is_mentioned():
    q = _q(
        "M6Q-M05",
        {"type": "ambiguous_facility_identification", "fail_if_single_forced_id": True},
        family="semantic",
        answerability="ambiguous",
    )
    score = score_delivered_answer(
        question=q,
        outcome=_out(
            "C3",
            "EDOC028 refers to the Birmingham facility as EFAC-003002. The referent is somewhat ambiguous.",
        ),
        index=INDEX,
        response_id="m05",
    )
    assert score.strict_success is False


def test_s09_requires_explicit_pending_intersection_and_ignores_exclusions():
    q = _q(
        "M6Q-S09",
        {
            "type": "pair_of_sets",
            "produced": ["EITM-0036", "EITM-0080", "EITM-0092", "EITM-0112"],
            "intersection_pending": ["EITM-0036"],
        },
        family="structural",
    )
    success = score_delivered_answer(
        question=q,
        outcome=_out(
            "C2",
            "Nova Manchester Factory produces 4 items: EITM-0036, EITM-0080, EITM-0092, and EITM-0112. Of these, only EITM-0036 appears on pending orders.",
        ),
        index=INDEX,
        response_id="s09-ok",
    )
    production_only = score_delivered_answer(
        question=q,
        outcome=_out(
            "C3",
            "Nova Manchester Factory produces four items: EITM-0036, EITM-0080, EITM-0092, and EITM-0112. None of these items can be confirmed as appearing on pending orders. The conditional production claim for EITM-0007 was excluded and is not counted as accepted production.",
        ),
        index=INDEX,
        response_id="s09-partial",
    )
    assert success.strict_success is True
    assert production_only.strict_success is False
    assert production_only.extracted["production_set_exact"] is True
    assert production_only.extracted["intersection_exact"] is False
    assert "EITM-0007" not in production_only.extracted["produced_predicted"]


def test_e05_requires_structured_attribution_of_ten():
    q = _q("M6Q-E05", {"type": "provenance_report"}, family="evidence_epistemic")
    attributed = score_delivered_answer(
        question=q,
        outcome=_out(
            "C3",
            "Structured sourcing support is the procurement record, and the supported attribute value is lead_time_days = 10. EDOC036 is a conflicting documentary 16-day lead-time claim.",
        ),
        index=INDEX,
        response_id="e05-ok",
    )
    unattributed = score_delivered_answer(
        question=q,
        outcome=_out(
            "A",
            "EDOC084 gives a production lead time of 10 days. The conflicting documentary lead-time claim in EDOC036 is 16 days. Structured support is present in EDOC036.",
        ),
        index=INDEX,
        response_id="e05-bad",
    )
    assert attributed.strict_success is True
    assert unattributed.strict_success is False
    assert unattributed.diagnostic_class == "incomplete_provenance_attribution"


def test_e02_schema_unavailability_is_not_epistemic_success():
    q = _q("M6Q-E02", {"type": "epistemic_status"}, family="evidence_epistemic")
    documented = score_delivered_answer(
        question=q,
        outcome=_out(
            "A",
            "No. EDOC022 does not accept the flooding rumor as an endorsed fact; the posts are alleged and the operator rejected the claims.",
        ),
        index=INDEX,
        response_id="e02-ok",
    )
    schema_only = score_delivered_answer(
        question=q,
        outcome=_out(
            "C2",
            "No. The supplied context does not support treating the rumored flooding as an endorsed fact. The computed result says the query is unsupported and that the graph schema contains no concepts for rumors, endorsement, or document EDOC022.",
            "abstained_insufficient_context",
        ),
        index=INDEX,
        response_id="e02-schema",
    )
    assert documented.strict_success is True
    assert schema_only.strict_success is False
    assert schema_only.diagnostic_class == "unsupported_query_is_not_epistemic_conclusion"


def test_m07_scores_empty_pending_order_set_not_item_id():
    q = _q(
        "M6Q-M07",
        {
            "type": "set_equality",
            "ids_path": "references/sets/M6Q-M07.json",
            "empty_allowed": True,
            "also_require_item_identification": True,
        },
        family="semantic",
    )
    success = score_delivered_answer(
        question=q,
        outcome=_out(
            "C3",
            "The compact pump impeller is EITM-0080. The transitive dependency search found no pending orders depending on it.",
            "answered_with_qualifications",
        ),
        index=INDEX,
        response_id="M6Q-M07::C3",
    )
    abstain = score_delivered_answer(
        question=q,
        outcome=_out(
            "A",
            "The compact pump impeller is EITM-0080, but I cannot determine which pending orders depend on it.",
            "abstained_insufficient_context",
        ),
        index=INDEX,
        response_id="M6Q-M07::A",
    )
    assert success.strict_success is True
    assert success.extracted["predicted_ids"] == []
    assert success.extracted["kind"] == "order"
    assert abstain.strict_success is False
    assert abstain.diagnostic_class == "incorrect_abstention"


def test_scoring_uses_only_delivered_text():
    q = _q("M6Q-L07", {"type": "exact_id", "item_id": "EITM-0020"})
    score = score_delivered_answer(
        question=q,
        outcome={
            "system_id": "A",
            "final_answer_text": "I cannot determine a catalog code.",
            "final_status": "abstained_insufficient_context",
            "retrieval": {"hits": [{"unit_id": "A:catalog:EITM-0020"}]},
        },
        index=INDEX,
        response_id="hidden",
    )
    assert score.strict_success is False
