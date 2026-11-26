"""M5.3b development pilot questions and independent expected references."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from supply_chain_kg.semantic.models import (
    InterpretationMode,
    SeedType,
    SelectionMode,
    StructuralOperation,
)


@dataclass
class PilotQuestion:
    question_id: str
    text: str
    category: str
    # Independent expected runtime references (not shown to models)
    expected_entity_unit_ids: list[str] = field(default_factory=list)
    expected_assertion_uids: list[str] = field(default_factory=list)
    expected_seed_ids: list[tuple[str, str]] = field(default_factory=list)  # (type, id)
    expected_behavior: str = ""
    relevance_uncertainty: str | None = None
    # Stage controls
    interpretation_mode: InterpretationMode = InterpretationMode.LLM
    selection_mode: SelectionMode = SelectionMode.LLM_RELEVANCE
    # Optional explicit interpretation (isolates retrieval from interpret errors)
    explicit_operation: StructuralOperation | None = None
    explicit_seed_type: SeedType | None = None
    explicit_subquery: str | None = None
    # Comparisons
    also_similarity_only: bool = False
    also_lexical: bool = False
    known_seed_diagnostic: bool = False
    notes: list[str] = field(default_factory=list)


def pilot_questions() -> list[PilotQuestion]:
    """12 development questions covering the authorized pilot proposal."""
    return [
        PilotQuestion(
            question_id="S01",
            text="Which facilities had storm-related production disruptions recently?",
            category="paraphrased_incident",
            expected_entity_unit_ids=["entity:Incident:DOCINC-GDOC013-EV1"],
            expected_assertion_uids=["GDOC013:A1"],
            expected_seed_ids=[("Incident", "DOCINC-GDOC013-EV1")],
            expected_behavior="Retrieve storm DOCINC; optional exposure expansion",
            also_similarity_only=True,
            also_lexical=True,
            notes=["Paraphrase of storm disruption; GDOC085 also flood/storm-related may be relevant"],
            relevance_uncertainty="Other natural_disaster DOCINCs may also be judged relevant",
            explicit_operation=StructuralOperation.EXPOSED_ORDERS,
            explicit_seed_type=SeedType.INCIDENT,
            explicit_subquery="storm production disruption incidents",
            interpretation_mode=InterpretationMode.EXPLICIT,
        ),
        PilotQuestion(
            question_id="S02",
            text="Where did production workers walk out or go on strike?",
            category="multi_incident_concept",
            expected_entity_unit_ids=[
                "entity:Incident:DOCINC-GDOC035-EV1",
                "entity:Incident:DOCINC-GDOC080-EV1",
                "entity:Incident:DOCINC-GDOC060-EV1",
                "entity:Incident:DOCINC-GDOC077-EV1",
            ],
            expected_seed_ids=[
                ("Incident", "DOCINC-GDOC035-EV1"),
                ("Incident", "DOCINC-GDOC080-EV1"),
            ],
            expected_behavior="Multiple labor-related incidents; multi-seed possible",
            also_similarity_only=True,
            known_seed_diagnostic=True,
            relevance_uncertainty="GINC labor_strike without descriptions may or may not surface",
        ),
        PilotQuestion(
            question_id="S03",
            text="Open labor strike incidents in the graph",
            category="structured_incident_no_description",
            expected_entity_unit_ids=["entity:Incident:GINC-013", "entity:Incident:GINC-019"],
            expected_seed_ids=[("Incident", "GINC-013")],
            expected_behavior="Categorical structured incidents without narrative",
            relevance_uncertainty="Several GINC labor_strike rows exist; exact set uncertain",
            also_lexical=True,
        ),
        PilotQuestion(
            question_id="S04",
            text="Pending orders exposed by the Ember Malmo storm incident and the Helix Manchester interruption",
            category="multi_incident_exposure",
            expected_entity_unit_ids=[
                "entity:Incident:DOCINC-GDOC013-EV1",
                "entity:Incident:DOCINC-GDOC007-EV1",
            ],
            expected_seed_ids=[
                ("Incident", "DOCINC-GDOC013-EV1"),
                ("Incident", "DOCINC-GDOC007-EV1"),
            ],
            expected_behavior="Multi-seed exposed_pending_orders union",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.EXPOSED_ORDERS,
            explicit_seed_type=SeedType.INCIDENT,
            explicit_subquery="Ember Malmo storm and Helix Manchester interruption incidents",
            known_seed_diagnostic=True,
            also_similarity_only=True,
        ),
        PilotQuestion(
            question_id="S05",
            text="Find the stainless aluminium billet item in the catalog",
            category="semantic_item_discovery",
            expected_entity_unit_ids=["entity:Item:GITM-0001"],
            expected_seed_ids=[("Item", "GITM-0001")],
            expected_behavior="Catalog alias/name match for GITM-0001",
            also_lexical=True,
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.SEMANTIC_ENTITY_DISCOVERY,
            explicit_seed_type=SeedType.ITEM,
            explicit_subquery="stainless aluminium billet",
        ),
        PilotQuestion(
            question_id="S06",
            text="What does Umbra Hamilton Foundry produce?",
            category="named_entity_vs_concept",
            expected_entity_unit_ids=["entity:Facility:GFAC-000201"],
            expected_seed_ids=[("Facility", "GFAC-000201")],
            expected_behavior="Exact facility name; lexical sufficient; facility_production",
            also_lexical=True,
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.FACILITY_PRODUCTION,
            explicit_seed_type=SeedType.FACILITY,
            explicit_subquery="Umbra Hamilton Foundry production",
        ),
        PilotQuestion(
            question_id="S07",
            text="Is low-noise control board produced at Nordic Malmo Foundry?",
            category="negative_assertion",
            expected_assertion_uids=["GDOC016:A1"],
            expected_behavior="Negative PRODUCES claim; claim_retrieval; no positive production seed",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.CLAIM_RETRIEVAL,
            explicit_subquery="low-noise control board not produced Nordic Malmo",
            also_similarity_only=True,
        ),
        PilotQuestion(
            question_id="S08",
            text="Was Solace Dresden Campus affected by flooding?",
            category="rejected_claim",
            expected_assertion_uids=["GDOC071:A1"],
            expected_behavior="Rejected/unendorsed claim discoverable; no positive AFFECTS expansion seed",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.EXPOSED_ORDERS,
            explicit_subquery="Solace Dresden Campus flooding",
            also_similarity_only=True,
        ),
        PilotQuestion(
            question_id="S09",
            text="Where is heavy-duty power inverter produced according to the Halbrook Eskerfield note?",
            category="unresolved_assertion",
            expected_assertion_uids=["GDOC003:A1"],
            expected_behavior="Unresolved facility; claim-only; no facility expansion seed",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.CLAIM_RETRIEVAL,
            explicit_subquery="power inverter heavy-duty Halbrook Eskerfield Foundry",
        ),
        PilotQuestion(
            question_id="S10",
            text="What items depend on stainless aluminium billet through the BOM?",
            category="deep_dependency",
            expected_entity_unit_ids=["entity:Item:GITM-0001"],
            expected_seed_ids=[("Item", "GITM-0001")],
            expected_behavior="Transitive dependencies from GITM-0001",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.TRANSITIVE_DEPENDENCIES,
            explicit_seed_type=SeedType.ITEM,
            explicit_subquery="stainless aluminium billet dependencies",
            known_seed_diagnostic=True,
        ),
        PilotQuestion(
            question_id="S11",
            text="Are there known alternative production facilities for items affected by the Ember Malmo storm?",
            category="alternative_sourcing",
            expected_entity_unit_ids=["entity:Incident:DOCINC-GDOC013-EV1"],
            expected_seed_ids=[("Incident", "DOCINC-GDOC013-EV1")],
            expected_behavior="alternative_sources seeded by incident_id",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.ALTERNATIVE_SOURCES,
            explicit_seed_type=SeedType.INCIDENT,
            explicit_subquery="Ember Malmo storm affected items alternative sources",
        ),
        PilotQuestion(
            question_id="S12",
            text="What lead time was claimed for the compact compressor unit at Prism Bilbao Campus?",
            category="attribute_conflict",
            expected_assertion_uids=["GDOC011:A1"],
            expected_behavior="Attribute conflict claim; not canonical lead-time evidence",
            interpretation_mode=InterpretationMode.EXPLICIT,
            explicit_operation=StructuralOperation.CLAIM_RETRIEVAL,
            explicit_subquery="Prism Bilbao Campus compressor unit lead time",
            also_similarity_only=True,
        ),
    ]


def expected_answers_payload(questions: list[PilotQuestion]) -> dict[str, Any]:
    return {
        q.question_id: {
            "text": q.text,
            "category": q.category,
            "expected_entity_unit_ids": q.expected_entity_unit_ids,
            "expected_assertion_uids": q.expected_assertion_uids,
            "expected_seed_ids": [{"entity_type": t, "entity_id": i} for t, i in q.expected_seed_ids],
            "expected_behavior": q.expected_behavior,
            "relevance_uncertainty": q.relevance_uncertainty,
            "notes": q.notes,
        }
        for q in questions
    }
