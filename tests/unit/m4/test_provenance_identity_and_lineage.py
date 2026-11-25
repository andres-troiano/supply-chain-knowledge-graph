"""M4.2 fact identity and M2 lineage micro-extension tests."""

from __future__ import annotations

from supply_chain_kg.evaluation.m1_fixture import (
    build_m1_ground_truth,
    build_m1_heterogeneous_sources,
)
from supply_chain_kg.evaluation.oracle import resolve_with_oracle
from supply_chain_kg.integration.adapters import extract_matching_records
from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
from supply_chain_kg.provenance.identity import assertion_uid, relational_fact_id
from supply_chain_kg.provenance.structured import build_structured_provenance


def test_fact_ids_compatible_with_m3() -> None:
    assert relational_fact_id("AFFECTS", "INC-1", "FAC-1") == "FACT-INC-1-FAC-1"
    assert (
        relational_fact_id("PRODUCES", "FAC-1", "ITM-1") == "FACT-FAC-1-ITM-1-PRODUCES"
    )
    assert assertion_uid("DOC1", "A1") == "DOC1:A1"


def test_produces_lineage_includes_item_code() -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    produces = [e for e in result.lineage if e.relationship_type == "PRODUCES"]
    assert produces
    assert all(":" in e.source_record_id for e in produces)
    assert all(e.object_canonical_id for e in produces)
    assert all(e.record_type == "sourcing" for e in produces)
    multi = [e for e in produces if e.source_record_id.startswith("PS-77101:")]
    assert len(multi) >= 2
    keys = {e.source_record_id for e in multi}
    assert len(keys) == len(multi)


def test_affects_lineage_includes_location() -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    affects = [e for e in result.lineage if e.relationship_type == "AFFECTS"]
    assert affects
    assert all(":" in e.source_record_id for e in affects)
    inc3 = [e for e in affects if e.source_record_id.startswith("INC-003:")]
    assert len(inc3) == 2
    assert {e.object_canonical_id for e in inc3} == {"FAC-001", "FAC-002"}


def test_erp_relationship_lineage_present() -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    types = {e.relationship_type for e in result.lineage if e.relationship_type}
    assert {"OPERATES", "USED_IN", "REQUIRED_BY", "PLACES", "PRODUCES", "AFFECTS"} <= types


def test_structured_bundle_does_not_include_quarantined_as_support() -> None:
    sources = build_m1_heterogeneous_sources()
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    # Force a quarantined-looking entry by ensuring accepted lineage only is used.
    prov = build_structured_provenance(result, sources, resolution=bundle)
    assert prov.facts
    assert all(link.role == "supports" for link in prov.support_links)
    # Multi-item site contributes distinct source records
    sourcing = [s for s in prov.source_records if s.record_type == "sourcing"]
    assert any(s.record_key.startswith("PS-77101:") for s in sourcing)
