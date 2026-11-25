"""Controlled provenance merge tests for M5.0 Stage A (no L2, no Neo4j required)."""

from __future__ import annotations

from supply_chain_kg.evaluation.generator import generate_world
from supply_chain_kg.evaluation.m5_world.config import M5_DEV_CONFIG
from supply_chain_kg.evaluation.m5_world.coverage import (
    apply_source_coverage,
    build_source_coverage,
)
from supply_chain_kg.evaluation.m5_world.provenance_prep import (
    provenance_bundle_summary,
)
from supply_chain_kg.evaluation.m5_world.reconstruct import (
    build_structured_provenance_bundle,
    reconstruct_m5_structured,
)
from supply_chain_kg.provenance.documentary import merge_provenance_bundles
from supply_chain_kg.provenance.models import (
    ProvAssertionRecord,
    ProvDecisionRecord,
    ProvDocumentRecord,
    ProvenanceBundle,
)


def test_structured_provenance_from_m5_reconstruction():
    world = generate_world(M5_DEV_CONFIG)
    coverage = build_source_coverage(world, seed=5, n_doc_only_produces=5, n_doc_only_incidents=4)
    observable = apply_source_coverage(world, coverage)
    result, cfg, _topo = reconstruct_m5_structured(observable)
    assert cfg.configuration_id == "E3_multi_attribute_frozen_dev"
    bundle = build_structured_provenance_bundle(result, observable)
    summary = provenance_bundle_summary(bundle)
    assert summary["source_records"] > 0
    assert summary["facts"] > 0
    # Quarantined records must not appear as support (builder contract)
    assert summary["assertions"] == 0


def test_merge_preserves_structured_and_adds_documentary():
    world = generate_world(M5_DEV_CONFIG)
    coverage = build_source_coverage(world, seed=6, n_doc_only_produces=5, n_doc_only_incidents=4)
    observable = apply_source_coverage(world, coverage)
    result, _cfg, _topo = reconstruct_m5_structured(observable)
    structured = build_structured_provenance_bundle(result, observable)

    # Minimal mock documentary bundle (controlled; not L2 output)
    documentary = ProvenanceBundle(
        documents=[
            ProvDocumentRecord(
                document_id="MOCKDOC1",
                content_hash="abc",
                title="Mock",
                publication_date="2026-03-01",
                text="mock",
                source_type="risk_bulletin",
            )
        ],
        assertions=[
            ProvAssertionRecord(
                assertion_uid="MOCKDOC1:A1",
                document_id="MOCKDOC1",
                local_assertion_id="A1",
                predicate="PRODUCES",
                polarity="positive",
                modality="asserted",
                temporal_scope="current_at_publication",
                source_stance="endorsed",
                attributed_to=None,
                subject_ref_json="{}",
                object_ref_json="{}",
                relationship_attributes_json="{}",
                evidence_spans_json="[]",
            )
        ],
        decisions=[
            ProvDecisionRecord(
                decision_uid="DEC-MOCKDOC1:A1",
                candidate_id="MOCKDOC1:A1",
                assertion_uid="MOCKDOC1:A1",
                document_id="MOCKDOC1",
                predicate="PRODUCES",
                disposition="eligible_novel_fact",
                reason_codes_json="[]",
                support_role="supports",
                materialization_status="accepted",
                eligible_for_materialization=True,
                policy_version="m4.1-promotion-1.0.0",
                fact_id=None,
            )
        ],
        metadata={"path": "mock_documentary"},
    )
    merged = merge_provenance_bundles(structured, documentary)
    assert len(merged.source_records) == len(structured.source_records)
    assert len(merged.documents) == 1
    assert len(merged.assertions) == 1
    assert len(merged.facts) >= len(structured.facts)
