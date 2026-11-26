"""Unit tests for interpretation, relevance selection, and epistemic seed mapping."""

from __future__ import annotations

from supply_chain_kg.semantic.index import build_assertion_units
from supply_chain_kg.semantic.interpret import interpret_explicit, interpret_from_provider_payload
from supply_chain_kg.semantic.models import (
    IndexCollection,
    ScoredCandidate,
    SeedType,
    StructuralOperation,
)
from supply_chain_kg.semantic.relevance import apply_relevance_selection, apply_similarity_only
from supply_chain_kg.semantic.seed_mapping import map_candidates_to_seeds


def _assertion_candidate(uid: str, meta: dict) -> ScoredCandidate:
    return ScoredCandidate(
        unit_id=f"assertion:{uid}",
        collection=IndexCollection.ASSERTIONS,
        score=0.9,
        rank=1,
        embedding_text="x",
        metadata={"assertion_uid": uid, **meta},
        selected=True,
    )


def test_explicit_and_simulated_interpretation():
    exp = interpret_explicit(
        "Which plants had storms?",
        semantic_subquery="storm disruption facilities",
        requested_seed_type=SeedType.INCIDENT,
        structural_operation=StructuralOperation.EXPOSED_ORDERS,
        constraints=["pending_orders_only"],
    )
    assert exp.structural_operation is StructuralOperation.EXPOSED_ORDERS
    sim = interpret_from_provider_payload(
        "q",
        {
            "semantic_subquery": "flood claims",
            "requested_seed_type": "Incident",
            "structural_operation": "not_a_real_op",
            "unsupported_constraints": ["needs_capacity"],
            "notes": ["simulated"],
        },
    )
    assert any("unsupported_structural_operation" in c for c in sim.unsupported_constraints)
    assert "needs_capacity" in sim.unsupported_constraints


def test_relevance_rejects_invented_ids():
    cands = {
        "assertions": [
            _assertion_candidate(
                "GDOC013:A1",
                {"disposition": "eligible_novel_fact", "support_role": "supports"},
            )
        ]
    }
    apply_similarity_only(cands)
    out = apply_relevance_selection(
        cands,
        payload={
            "status": "selected",
            "relevant_unit_ids": ["assertion:GDOC013:A1", "assertion:FAKE:A1"],
        },
    )
    assert out["status"] == "rejected_invented_identities"
    assert "assertion:FAKE:A1" in out["invented_rejected"]


def test_epistemic_mapping_representative_assertions():
    units, _ = build_assertion_units()
    by_uid = {u.metadata["assertion_uid"]: u for u in units}

    def cand(uid: str) -> ScoredCandidate:
        u = by_uid[uid]
        return ScoredCandidate(
            unit_id=u.unit_id,
            collection=IndexCollection.ASSERTIONS,
            score=0.95,
            rank=1,
            embedding_text=u.embedding_text,
            metadata=dict(u.metadata),
            selected=True,
        )

    # Accepted AFFECTS → incident seed for exposure
    m = map_candidates_to_seeds(
        [cand("GDOC013:A1")],
        operation=StructuralOperation.EXPOSED_ORDERS,
    )
    assert len(m.seeds) == 1
    assert m.seeds[0].entity_type == "Incident"
    assert m.seeds[0].entity_id.startswith("DOCINC-GDOC013")
    assert m.seeds[0].matched_fact_ids

    # Negative PRODUCES → excluded, no facility seed
    m2 = map_candidates_to_seeds(
        [cand("GDOC016:A1")],
        operation=StructuralOperation.FACILITY_PRODUCTION,
    )
    assert m2.seeds == []
    assert any(c.assertion_uid == "GDOC016:A1" for c in m2.excluded_claims)

    # Denied flood → excluded
    m3 = map_candidates_to_seeds(
        [cand("GDOC071:A1")],
        operation=StructuralOperation.EXPOSED_ORDERS,
    )
    assert m3.seeds == []
    assert any("rejected" in (c.reason or "") or c.disposition == "rejected_or_unendorsed" for c in m3.excluded_claims)

    # Attribute conflict → excluded from positive expansion
    m4 = map_candidates_to_seeds(
        [cand("GDOC011:A1")],
        operation=StructuralOperation.FACILITY_PRODUCTION,
    )
    assert m4.seeds == []
    assert any(c.disposition == "attribute_conflict" for c in m4.excluded_claims)

    # Unresolved facility → excluded
    m5 = map_candidates_to_seeds(
        [cand("GDOC003:A1")],
        operation=StructuralOperation.FACILITY_PRODUCTION,
    )
    assert m5.seeds == []
    assert any(c.disposition == "unresolved_entity" for c in m5.excluded_claims)

    # Corroboration PRODUCES → facility seed with matched fact scope note
    m6 = map_candidates_to_seeds(
        [cand("GDOC010:A1")],
        operation=StructuralOperation.FACILITY_PRODUCTION,
    )
    assert len(m6.seeds) == 1
    assert m6.seeds[0].entity_id == "GFAC-000402"
    assert any("produces_scope_preserved" in n for n in m6.notes)


def test_claim_retrieval_keeps_non_accepted_without_expansion_seeds():
    units, _ = build_assertion_units()
    u = next(x for x in units if x.metadata["assertion_uid"] == "GDOC016:A1")
    cand = ScoredCandidate(
        unit_id=u.unit_id,
        collection=IndexCollection.ASSERTIONS,
        score=0.9,
        rank=1,
        embedding_text=u.embedding_text,
        metadata=dict(u.metadata),
        selected=True,
    )
    m = map_candidates_to_seeds([cand], operation=StructuralOperation.CLAIM_RETRIEVAL)
    assert m.matched_assertions
    assert m.excluded_claims
    assert m.seeds == []
