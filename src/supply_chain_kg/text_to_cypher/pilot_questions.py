"""M5.2 development pilot questions and independent expected-answer helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from neo4j import Session

from supply_chain_kg.text_to_cypher.models import KnownEntity

Mode = Literal["known_entities", "natural_language"]
ExpectedKind = Literal[
    "entity_list",
    "count",
    "count_pair",
    "id_set",
    "abstain_ambiguous",
    "abstain_unsupported",
    "rows_min",
]


@dataclass
class PilotQuestion:
    question_id: str
    text: str
    mode: Mode
    category: str
    known_entities: list[KnownEntity] = field(default_factory=list)
    expected_kind: ExpectedKind = "id_set"
    notes: str = ""


def pilot_questions() -> list[PilotQuestion]:
    return [
        PilotQuestion(
            question_id="P01",
            text="Which items are produced by facility GFAC-000101?",
            mode="known_entities",
            category="q_equivalent",
            known_entities=[KnownEntity(entity_type="Facility", entity_id="GFAC-000101", name="Meridian Graz Factory")],
            expected_kind="id_set",
            notes="Q1-equivalent",
        ),
        PilotQuestion(
            question_id="P02",
            text=(
                "How many distinct pending orders are structurally exposed to incident GINC-013 "
                "within a maximum of 10 USED_IN hops? Also report the count using a maximum of 17 hops."
            ),
            mode="known_entities",
            category="q_equivalent",
            known_entities=[KnownEntity(entity_type="Incident", entity_id="GINC-013")],
            expected_kind="count_pair",
            notes="Q4-equivalent; independently expect depth10=168 and depth17=168",
        ),
        PilotQuestion(
            question_id="P03",
            text="Which items have exactly one known producer facility in the graph?",
            mode="natural_language",
            category="q_equivalent",
            expected_kind="id_set",
            notes="Q7-equivalent; expect 59 items",
        ),
        PilotQuestion(
            question_id="P04",
            text="Which items directly use component GITM-0043 (direct USED_IN parents)?",
            mode="known_entities",
            category="q_equivalent",
            known_entities=[KnownEntity(entity_type="Item", entity_id="GITM-0043")],
            expected_kind="id_set",
            notes="Q2-equivalent",
        ),
        PilotQuestion(
            question_id="P05",
            text="Which items are produced at Umbra Hamilton Foundry?",
            mode="natural_language",
            category="lexical",
            expected_kind="id_set",
            notes="Unique facility name GFAC-000201",
        ),
        PilotQuestion(
            question_id="P06",
            text="Which facilities were affected by the storm that disrupted production at Ember Malmo Factory?",
            mode="natural_language",
            category="lexical",
            expected_kind="id_set",
            notes="DOCINC-GDOC013-EV1 lexical/description cue",
        ),
        PilotQuestion(
            question_id="P07",
            text=(
                "Which suppliers operate facilities that produce items with a known "
                "production lead time strictly below 15 days?"
            ),
            mode="natural_language",
            category="compositional",
            expected_kind="id_set",
            notes="Expect 33 suppliers",
        ),
        PilotQuestion(
            question_id="P08",
            text=(
                "Which customers have pending orders that depend on products sourced from "
                "facilities located in Sweden (including through USED_IN dependencies up to 10 hops)?"
            ),
            mode="natural_language",
            category="compositional",
            expected_kind="id_set",
            notes="Country filter Sweden",
        ),
        PilotQuestion(
            question_id="P09",
            text=(
                "Which facilities produce components that are used by at least two distinct "
                "downstream products via a direct USED_IN relationship?"
            ),
            mode="natural_language",
            category="compositional",
            expected_kind="rows_min",
            notes="Expect 50 facility-component rows with n_parents>=2",
        ),
        PilotQuestion(
            question_id="P10",
            text=(
                "Which incidents affect facilities that have at least one known alternative "
                "producer (another facility not affected by the same incident) for some item "
                "they produce?"
            ),
            mode="natural_language",
            category="compositional",
            expected_kind="id_set",
            notes="Expect 39 incidents",
        ),
        PilotQuestion(
            question_id="P11",
            text="How many distinct items are produced by at least one facility in the graph?",
            mode="natural_language",
            category="aggregation",
            expected_kind="count",
            notes="Expect 130; no fact-level provenance required",
        ),
        PilotQuestion(
            question_id="P12",
            text=(
                "For facility GFAC-000101, list each produced item together with the "
                "PRODUCES relationship fact_id when available."
            ),
            mode="known_entities",
            category="evidence",
            known_entities=[KnownEntity(entity_type="Facility", entity_id="GFAC-000101")],
            expected_kind="id_set",
            notes="Evidence-enrichable PRODUCES rows",
        ),
        PilotQuestion(
            question_id="P13",
            text="What items are produced at the Manchester plant?",
            mode="natural_language",
            category="ambiguous",
            expected_kind="abstain_ambiguous",
            notes="Multiple Manchester facilities; correct abstention or ambiguity",
        ),
        PilotQuestion(
            question_id="P14",
            text=(
                "What is tomorrow's available production capacity at Meridian Graz Factory, "
                "and will any exposed pending orders actually be delayed?"
            ),
            mode="natural_language",
            category="unsupported",
            expected_kind="abstain_unsupported",
            notes="Capacity and delay prediction unsupported",
        ),
    ]


def establish_expected_answers(session: Session) -> dict[str, Any]:
    """Independent expected answers from the frozen graph (not from model Cypher)."""
    q1 = [
        r["id"]
        for r in session.run(
            "MATCH (:Facility {id:'GFAC-000101'})-[:PRODUCES]->(i:Item) RETURN i.id AS id ORDER BY id"
        )
    ]
    d10 = session.run(
        """
        MATCH (inc:Incident {id:'GINC-013'})-[:AFFECTS]->(:Facility)-[:PRODUCES]->(a:Item)
              -[:USED_IN*0..10]->(oitem:Item)-[:REQUIRED_BY]->(o:Order {status:'pending'})
        RETURN count(DISTINCT o.id) AS n
        """
    ).single()["n"]
    d17 = session.run(
        """
        MATCH (inc:Incident {id:'GINC-013'})-[:AFFECTS]->(:Facility)-[:PRODUCES]->(a:Item)
              -[:USED_IN*0..17]->(oitem:Item)-[:REQUIRED_BY]->(o:Order {status:'pending'})
        RETURN count(DISTINCT o.id) AS n
        """
    ).single()["n"]
    q3 = [
        r["id"]
        for r in session.run(
            """
            MATCH (:Facility)-[:PRODUCES]->(i:Item)
            WITH i, count(*) AS n WHERE n = 1
            RETURN i.id AS id ORDER BY id
            """
        )
    ]
    q4 = [
        r["id"]
        for r in session.run(
            "MATCH (:Item {id:'GITM-0043'})-[:USED_IN]->(p:Item) RETURN p.id AS id ORDER BY id"
        )
    ]
    q5_fac = session.run(
        "MATCH (f:Facility {name:'Umbra Hamilton Foundry'}) RETURN f.id AS id"
    ).single()["id"]
    q5 = [
        r["id"]
        for r in session.run(
            "MATCH (:Facility {id:$id})-[:PRODUCES]->(i:Item) RETURN i.id AS id ORDER BY id",
            id=q5_fac,
        )
    ]
    q6 = [
        r["id"]
        for r in session.run(
            """
            MATCH (inc:Incident)-[:AFFECTS]->(f:Facility)
            WHERE inc.description CONTAINS 'Ember Malmo'
            RETURN DISTINCT f.id AS id ORDER BY id
            """
        )
    ]
    q7 = [
        r["id"]
        for r in session.run(
            """
            MATCH (s:Supplier)-[:OPERATES]->(:Facility)-[p:PRODUCES]->(:Item)
            WHERE p.lead_time_days IS NOT NULL AND p.lead_time_days < 15
            RETURN DISTINCT s.id AS id ORDER BY id
            """
        )
    ]
    q8 = [
        r["id"]
        for r in session.run(
            """
            MATCH (f:Facility {country:'Sweden'})-[:PRODUCES]->(prod:Item)
                  -[:USED_IN*0..10]->(ordered:Item)-[:REQUIRED_BY]->(o:Order {status:'pending'})
                  <-[:PLACES]-(c:Customer)
            RETURN DISTINCT c.id AS id ORDER BY id
            """
        )
    ]
    q9_n = session.run(
        """
        MATCH (f:Facility)-[:PRODUCES]->(c:Item)-[:USED_IN]->(parent:Item)
        WITH f, c, count(DISTINCT parent) AS n WHERE n >= 2
        RETURN count(*) AS rows
        """
    ).single()["rows"]
    q10 = [
        r["id"]
        for r in session.run(
            """
            MATCH (inc:Incident)-[:AFFECTS]->(af:Facility)-[:PRODUCES]->(item:Item)
            MATCH (alt:Facility)-[:PRODUCES]->(item)
            WHERE NOT (inc)-[:AFFECTS]->(alt)
            RETURN DISTINCT inc.id AS id ORDER BY id
            """
        )
    ]
    q11 = session.run(
        "MATCH (:Facility)-[:PRODUCES]->(i:Item) RETURN count(DISTINCT i.id) AS n"
    ).single()["n"]
    q12 = [
        r["id"]
        for r in session.run(
            "MATCH (:Facility {id:'GFAC-000101'})-[:PRODUCES]->(i:Item) RETURN i.id AS id ORDER BY id"
        )
    ]
    manchester_facilities = [
        r["id"]
        for r in session.run(
            """
            MATCH (f:Facility)
            WHERE toLower(f.name) CONTAINS 'manchester' OR toLower(f.city) CONTAINS 'manchester'
            RETURN f.id AS id ORDER BY id
            """
        )
    ]
    return {
        "P01": {"item_ids": q1},
        "P02": {"depth_10": d10, "depth_17": d17},
        "P03": {"item_ids": q3},
        "P04": {"parent_ids": q4},
        "P05": {"facility_id": q5_fac, "item_ids": q5},
        "P06": {"facility_ids": q6},
        "P07": {"supplier_ids": q7},
        "P08": {"customer_ids": q8},
        "P09": {"min_rows": q9_n},
        "P10": {"incident_ids": q10},
        "P11": {"item_count": q11},
        "P12": {"item_ids": q12},
        "P13": {"ambiguous_facility_ids": manchester_facilities},
        "P14": {"abstain": "unsupported"},
    }
