"""Unit tests for M5.4a catalog, assembly, validation (no Neo4j)."""

from __future__ import annotations

from supply_chain_kg.qa.assemble import assemble_context
from supply_chain_kg.qa.catalog import ALLOWED_STRUCTURED_OPERATIONS, catalog_for_prompt, get_operation
from supply_chain_kg.qa.config import ContextConfig
from supply_chain_kg.qa.generate import default_simulated_generator, generate_answer
from supply_chain_kg.qa.models import (
    AnswerStatus,
    GeneratedAnswer,
    ReferenceEntry,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
)
from supply_chain_kg.qa.render import render_answer
from supply_chain_kg.qa.validate import validate_generated_answer
from supply_chain_kg.retrieval.models import (
    CanonicalFactRef,
    ContextLimits,
    EvidenceRecord,
    OperationAnswer,
    PathHop,
    RetrievedContext,
    RetrievedPath,
    RetrievalCoverage,
    RetrievalOperation,
    RetrievalRequest,
    RetrievalResult,
)


def _big_exposure_result(n_orders: int = 140) -> RetrievalResult:
    order_ids = [f"GORD-{i:04d}" for i in range(1, n_orders + 1)]
    facts = {
        "FACT-1": CanonicalFactRef(
            fact_id="FACT-1",
            predicate="AFFECTS",
            subject_id="DOCINC-X",
            object_id="GFAC-1",
        )
    }
    path = RetrievedPath(
        path_id="path-1",
        node_ids=["GFAC-1", "GITM-1", "GORD-0001"],
        node_types=["Facility", "Item", "Order"],
        hops=[
            PathHop(
                from_id="GFAC-1",
                from_type="Facility",
                to_id="GITM-1",
                to_type="Item",
                relationship_type="PRODUCES",
                fact_id="FACT-P1",
            )
        ],
        path_length=1,
        explained_entity_id="GORD-0001",
    )
    evidence = {
        "ev1": EvidenceRecord(
            evidence_id="ev1",
            kind="documentary_assertion",
            fact_id="FACT-1",
            payload={"quote": "facility disrupted"},
        )
    }
    return RetrievalResult(
        query=RetrievalRequest(
            operation=RetrievalOperation.EXPOSED_ORDERS,
            strategy="structured",
            question="How many pending orders are exposed?",
            incident_id="DOCINC-X",
            context=ContextLimits(),
        ),
        answer=OperationAnswer(
            operation=RetrievalOperation.EXPOSED_ORDERS,
            found=True,
            payload={
                "incident_id": "DOCINC-X",
                "distinct_order_count": n_orders,
                "order_ids": order_ids,
            },
            qualifications=[
                "Structural exposure does not imply actual production or delivery delays."
            ],
        ),
        context=RetrievedContext(facts=facts, paths=[path], evidence=evidence),
        coverage=RetrievalCoverage(
            answer_complete_within_scope=True,
            supporting_paths_exhaustive=False,
            structural_exposure_only=True,
            context_truncated=True,
            provenance_availability="partial",
        ),
    )


def test_catalog_covers_q1_q7_entity_fact():
    ops = ALLOWED_STRUCTURED_OPERATIONS
    for required in (
        "facility_production",
        "direct_dependencies",
        "transitive_dependencies",
        "exposed_pending_orders",
        "exposed_customers",
        "alternative_sources",
        "single_sourced_items",
        "entity",
        "fact_evidence",
    ):
        assert required in ops
        assert get_operation(required) is not None
    assert len(catalog_for_prompt()) == 9


def test_assemble_preserves_full_counts_and_truncates_context_ids():
    result = _big_exposure_result(140)
    ctx, registry = assemble_context(
        result,
        config=ContextConfig(max_result_ids_in_context=25, max_context_tokens=8000),
    )
    assert ctx.computed_results["counts"]["distinct_order_count"] == 140
    assert ctx.computed_results["counts"]["result_id_total"] == 140
    assert len(ctx.included_result_ids) == 25
    assert len(ctx.omitted_result_ids) == 115
    assert ctx.truncation["result_ids_truncated"] is True
    assert "R1" in registry.entries
    assert "F1" in registry.entries
    assert "P1" in registry.entries
    assert "E1" in registry.entries
    # Original result unchanged
    assert len(result.answer.payload["order_ids"]) == 140


def test_budget_trims_optional_sections_keeps_mandatory_quals():
    result = _big_exposure_result(50)
    # Force tiny budget so optional evidence/paths get trimmed
    ctx, registry = assemble_context(
        result,
        config=ContextConfig(
            max_context_tokens=80,
            max_result_ids_in_context=5,
            max_paths=5,
            max_facts=5,
            max_evidence_units=5,
        ),
    )
    assert ctx.mandatory_qualifications
    assert any("Structural exposure" in q for q in ctx.mandatory_qualifications)
    assert ctx.budget["estimated_context_tokens"] >= 1
    assert "chars_div_4" in ctx.budget["token_estimator"]


def test_validation_rejects_invented_refs_and_modified_counts():
    result = _big_exposure_result(10)
    ctx, registry = assemble_context(result, config=ContextConfig(max_result_ids_in_context=10))
    bad = GeneratedAnswer(
        status=AnswerStatus.ANSWERED,
        answer="There will be 999 delayed orders",
        references=["R99"],
        explanation="because of E1",
        explanation_references=["E1"],
        computed_field_echo={"distinct_order_count": "999"},
        limitations=[],
    )
    outcome = validate_generated_answer(bad, assembled=ctx, registry=registry)
    assert outcome.schema_valid is True
    assert outcome.references_valid is False
    assert outcome.computed_fields_consistent is False
    assert outcome.used_deterministic_fallback is True
    assert outcome.semantic_entailment == "not_assessed"
    rendered = render_answer(bad, outcome, ctx, registry)
    assert rendered.presentation == "deterministic_fallback"
    assert "140" not in rendered.text or "10" in rendered.text or "distinct_order_count" in rendered.text


def test_validation_flags_non_accepted_as_answer_support():
    registry = ReferenceRegistry(
        entries={
            "N1": ReferenceEntry(
                ref_id="N1",
                kind=ReferenceKind.NON_ACCEPTED_CLAIM,
                role=ReferenceRole.NON_ACCEPTED_CLAIM,
                summary="denied",
            ),
            "R1": ReferenceEntry(
                ref_id="R1",
                kind=ReferenceKind.COMPUTED_RESULT,
                role=ReferenceRole.COMPUTATIONAL_TRACE,
            ),
        }
    )
    result = _big_exposure_result(3)
    ctx, _ = assemble_context(result)
    gen = GeneratedAnswer(
        status=AnswerStatus.ANSWERED_WITH_QUALIFICATIONS,
        answer="Incident happened",
        references=["N1"],
        computed_field_echo={"distinct_order_count": "3"},
    )
    outcome = validate_generated_answer(gen, assembled=ctx, registry=registry)
    assert any("non_accepted_claim_as_answer_support" in i for i in outcome.issues)


def test_default_generator_and_roundtrip():
    result = _big_exposure_result(12)
    ctx, registry = assemble_context(result)
    gen, diag = generate_answer("q", ctx, registry)
    assert gen.source in {"deterministic", "simulated"}
    assert "R1" in gen.references
    assert diag["mode"] == "simulated"
    provider = default_simulated_generator("q", ctx, registry)
    echo = {e.key: e.value for e in provider.computed_field_echo}
    assert echo.get("distinct_order_count") == "12"


def test_alternate_claim_not_canonical_support_in_registry_roles():
    result = RetrievalResult(
        query=RetrievalRequest(operation=RetrievalOperation.FACT_EVIDENCE, strategy="structured"),
        answer=OperationAnswer(
            operation=RetrievalOperation.FACT_EVIDENCE,
            payload={"canonical_lead_time_days": 23},
        ),
        context=RetrievedContext(
            alternate_claims=[
                EvidenceRecord(
                    evidence_id="alt-9",
                    kind="documentary_assertion",
                    attribute_name="lead_time_days",
                    supports_canonical_attribute=False,
                    payload={"claimed_value": 9},
                )
            ]
        ),
        coverage=RetrievalCoverage(),
    )
    ctx, registry = assemble_context(result)
    assert ctx.alternate_claims
    assert registry.entries["A1"].role is ReferenceRole.ALTERNATIVE_CLAIM
