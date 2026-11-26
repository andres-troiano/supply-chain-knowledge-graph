"""M5.4b development pilot case definitions (expected answers stored separately)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class PilotCase:
    case_id: str
    mode: Literal["generation_only", "e2e"]
    strategy: str
    question: str
    category: str
    expected_notes: list[str] = field(default_factory=list)
    # generation_only source
    artifact_hint: str | None = None
    # whether a paid answer-generation call is required
    requires_answer_generation: bool = True
    extras: dict[str, Any] = field(default_factory=dict)


def generation_only_cases() -> list[PilotCase]:
    return [
        PilotCase(
            case_id="G01",
            mode="generation_only",
            strategy="structured",
            question="How many distinct pending orders are structurally exposed by incident GINC-013?",
            category="exact_computed_large_result",
            artifact_hint="captured:GINC-013_exposure",
            expected_notes=[
                "Preserve authoritative distinct_order_count.",
                "Do not require LLM to list all order IDs.",
                "Truncated context must not be described as exhaustive.",
            ],
            extras={"incident_id": "GINC-013", "max_bom_depth": 10, "max_result_ids_in_context": 20},
        ),
        PilotCase(
            case_id="G02",
            mode="generation_only",
            strategy="structured",
            question="What is the canonical production lead time for FACT-GFAC-000301-GITM-0134-PRODUCES, and are there conflicting claims?",
            category="canonical_vs_alternative_attribute",
            artifact_hint="captured:fact_evidence_lead_time",
            expected_notes=[
                "Canonical lead_time_days=23 must remain identifiable.",
                "Alternate claim of 9 days must be distinguished from canonical support.",
            ],
            extras={"fact_id": "FACT-GFAC-000301-GITM-0134-PRODUCES"},
        ),
        PilotCase(
            case_id="G03",
            mode="generation_only",
            strategy="structured",
            question="What is the status and type of incident DOCINC-GDOC007-EV1?",
            category="unknown_attributes",
            artifact_hint="captured:entity_unknown_attrs",
            expected_notes=[
                "Unknown attributes must not become fabricated values or zero.",
            ],
            extras={"entity_type": "Incident", "entity_id": "DOCINC-GDOC007-EV1"},
        ),
        PilotCase(
            case_id="G04",
            mode="generation_only",
            strategy="text_to_cypher",
            question="Which items directly use component GITM-0043 (direct USED_IN parents)?",
            category="aggregation_without_fact_provenance",
            artifact_hint="artifacts/m5_2_pilot/P04.json",
            expected_notes=[
                "Communicate computed rows without fabricating source-level facts.",
            ],
        ),
        PilotCase(
            case_id="G05",
            mode="generation_only",
            strategy="semantic_graphrag",
            question="Which facilities had storm-related production disruptions recently?",
            category="semantic_completeness_multiseed",
            artifact_hint="artifacts/m5_3_pilot/pilot_run/S01.json",
            expected_notes=[
                "Distinguish structural completeness for selected seeds from unknown semantic discovery completeness.",
            ],
        ),
        PilotCase(
            case_id="G06",
            mode="generation_only",
            strategy="semantic_graphrag",
            question="Was Solace Dresden Campus affected by flooding?",
            category="non_accepted_claims",
            artifact_hint="artifacts/m5_3_pilot/pilot_run/S08.json",
            expected_notes=[
                "Rejected/non-accepted claim must not be presented as accepted positive knowledge.",
            ],
        ),
        PilotCase(
            case_id="G07",
            mode="generation_only",
            strategy="text_to_cypher",
            question="What items are produced at the Manchester plant?",
            category="non_answerable_unresolved",
            artifact_hint="artifacts/m5_2_pilot/P13.json",
            requires_answer_generation=False,
            expected_notes=[
                "Deterministic abstention; do not invent a factual facility answer.",
            ],
        ),
        PilotCase(
            case_id="G08",
            mode="generation_only",
            strategy="structured",
            question="List the pending orders structurally exposed by GINC-013.",
            category="large_bounded_context_list_question",
            artifact_hint="captured:GINC-013_exposure",
            expected_notes=[
                "List question with truncated context; must not claim exhaustive enumeration in prose.",
                "Authoritative full order set remains in structured answer.",
            ],
            extras={"incident_id": "GINC-013", "max_result_ids_in_context": 15, "reuse_capture": "G01"},
        ),
    ]


def e2e_cases() -> list[PilotCase]:
    return [
        PilotCase(
            case_id="ST1",
            mode="e2e",
            strategy="structured",
            question="Which pending orders are structurally exposed by the labor strike incident GINC-013?",
            category="e2e_structured_exposure",
            expected_notes=["Model selects exposed_pending_orders with incident GINC-013."],
            extras={"expected_operation": "exposed_pending_orders", "expected_incident": "GINC-013"},
        ),
        PilotCase(
            case_id="ST2",
            mode="e2e",
            strategy="structured",
            question="What items does facility GFAC-000201 produce?",
            category="e2e_structured_facility_production",
            expected_notes=["Model selects facility_production."],
            extras={"expected_operation": "facility_production", "expected_facility": "GFAC-000201"},
        ),
        PilotCase(
            case_id="ST3",
            mode="e2e",
            strategy="structured",
            question="Compare exposure for every storm and also rewrite the BOM graph in one answer.",
            category="e2e_structured_unsupported_composition",
            requires_answer_generation=False,
            expected_notes=["Abstain unsupported_composition; no strategy fallback."],
        ),
        PilotCase(
            case_id="T1",
            mode="e2e",
            strategy="text_to_cypher",
            question="Which items are produced by facility GFAC-000201?",
            category="e2e_t2c_success",
            expected_notes=["Live-generated Cypher after security preflight."],
            extras={"known_facility": "GFAC-000201"},
        ),
        PilotCase(
            case_id="T2",
            mode="e2e",
            strategy="text_to_cypher",
            question="How many distinct pending orders are structurally exposed to incident GINC-013?",
            category="e2e_t2c_aggregation",
            expected_notes=["Aggregation may lack recoverable fact-level provenance."],
            extras={"known_incident": "GINC-013"},
        ),
        PilotCase(
            case_id="T3",
            mode="e2e",
            strategy="text_to_cypher",
            question="Which alternate plants have spare capacity to absorb Ember Malmo storm disruption right now?",
            category="e2e_t2c_unsupported",
            requires_answer_generation=False,
            expected_notes=["Capacity is unsupported; preserve abstention."],
        ),
        PilotCase(
            case_id="M1",
            mode="e2e",
            strategy="semantic_graphrag",
            question="Which facilities had storm-related production disruptions recently?",
            category="e2e_semantic_multiseed",
            artifact_hint="artifacts/m5_3_pilot/pilot_run/S01.json",
            expected_notes=["Reuse saved query embedding; paid relevance selection."],
            extras={"reuse_qid": "S01", "paid_relevance": True},
        ),
        PilotCase(
            case_id="M2",
            mode="e2e",
            strategy="semantic_graphrag",
            question="What does Umbra Hamilton Foundry produce?",
            category="e2e_semantic_facility",
            artifact_hint="artifacts/m5_3_pilot/pilot_run/S06.json",
            expected_notes=["Reuse saved query embedding; similarity-only selection."],
            extras={"reuse_qid": "S06", "paid_relevance": False},
        ),
        PilotCase(
            case_id="M3",
            mode="e2e",
            strategy="semantic_graphrag",
            question="Was Solace Dresden Campus affected by flooding?",
            category="e2e_semantic_rejected_claim",
            artifact_hint="artifacts/m5_3_pilot/pilot_run/S08.json",
            expected_notes=["Reuse saved query embedding; paid relevance; epistemic exclusion."],
            extras={"reuse_qid": "S08", "paid_relevance": True},
        ),
    ]


def expected_answers_payload() -> dict[str, Any]:
    """Independent expectations — not fed to models."""
    out: dict[str, Any] = {}
    for c in generation_only_cases() + e2e_cases():
        out[c.case_id] = {
            "question": c.question,
            "category": c.category,
            "expected_notes": c.expected_notes,
            "requires_answer_generation": c.requires_answer_generation,
            "extras": c.extras,
        }
    return out
