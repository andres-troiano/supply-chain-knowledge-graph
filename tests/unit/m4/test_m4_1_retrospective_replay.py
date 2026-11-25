"""Targeted post-hoc M4.1 replay of M3.5b D1/D2 diagnostic cases.

Uses archived X2 held-out canonical candidates. Results are diagnostic under
the M4 architecture and do not revise frozen M3 metrics.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.catalogs import (
    existing_incident_ids,
    existing_operates_index,
    existing_produces_index,
    load_partition_base_dataset,
)
from supply_chain_kg.knowledge_construction.dataset_build import apply_delta, collect_accepted_facts
from supply_chain_kg.knowledge_construction.models import CanonicalCandidateAssertion
from supply_chain_kg.knowledge_construction.promotion import (
    FROZEN_PROMOTION_CONTROLS,
    M4_1_PROMOTION_CONTROLS,
    evaluate_candidate,
)
from supply_chain_kg.validation import validate_dataset

REPO = Path(__file__).resolve().parents[3]
CANDIDATES_PATH = (
    REPO / "m3_benchmark_output/graphs/x2/heldout_test/canonical_candidates.jsonl"
)

# D1: four AFFECTS blocked solely by missing incident status (all in Ref A).
D1_CANDIDATE_IDS = {
    "M3TDOC009:A1",
    "M3TDOC021:A1",
    "M3TDOC047:A1",
    "M3TDOC061:A1",
}
# D2: two PRODUCES blocked by missing lead time (source-supported; absent from Ref A).
D2_CANDIDATE_IDS = {
    "M3TDOC014:A1",
    "M3TDOC040:A1",
}


def _load_targets() -> dict[str, CanonicalCandidateAssertion]:
    if not CANDIDATES_PATH.is_file():
        pytest.skip(f"Archived X2 candidates unavailable: {CANDIDATES_PATH}")
    wanted = D1_CANDIDATE_IDS | D2_CANDIDATE_IDS
    found: dict[str, CanonicalCandidateAssertion] = {}
    with CANDIDATES_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            payload = json.loads(line)
            cid = payload.get("candidate_id")
            if cid in wanted:
                # Drop recorded promotion so we re-evaluate under M4.1 / frozen.
                payload = dict(payload)
                payload["promotion"] = None
                payload["materialization_status"] = "pending"
                found[cid] = CanonicalCandidateAssertion.model_validate(payload)
    missing = wanted - set(found)
    if missing:
        pytest.skip(f"Missing archived candidates: {sorted(missing)}")
    return found


@pytest.fixture(scope="module")
def archived_targets() -> dict[str, CanonicalCandidateAssertion]:
    return _load_targets()


@pytest.fixture(scope="module")
def heldout_base():
    return load_partition_base_dataset("heldout_test")


def test_d1_d2_previous_outcomes_match_archive(archived_targets) -> None:
    """Sanity: archived candidates still encode the historical rejection reasons."""
    del archived_targets  # fixture ensures archive is present
    by_id: dict[str, dict] = {}
    with CANDIDATES_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("candidate_id") in (D1_CANDIDATE_IDS | D2_CANDIDATE_IDS):
                by_id[row["candidate_id"]] = row

    for cid in D1_CANDIDATE_IDS:
        promo = by_id[cid]["promotion"]
        assert promo["primary_disposition"] == "missing_required_attribute"
        assert "missing_incident_status" in promo["reason_codes"]
        assert by_id[cid]["materialization_status"] == "withheld"

    for cid in D2_CANDIDATE_IDS:
        promo = by_id[cid]["promotion"]
        assert promo["primary_disposition"] == "missing_required_attribute"
        assert "missing_required_lead_time" in promo["reason_codes"]
        assert by_id[cid]["materialization_status"] == "withheld"


def test_m4_1_accepts_d1_affects_with_unknown_status(archived_targets, heldout_base) -> None:
    produces_idx = existing_produces_index(heldout_base)
    operates_idx = existing_operates_index(heldout_base)
    incident_ids = existing_incident_ids(heldout_base)

    accepted = []
    for cid in sorted(D1_CANDIDATE_IDS):
        cand = archived_targets[cid]
        frozen = evaluate_candidate(
            cand,
            base_produces=produces_idx,
            base_operates=operates_idx,
            existing_incident_ids=incident_ids,
            controls=FROZEN_PROMOTION_CONTROLS,
        )
        assert not frozen.eligible_for_materialization
        assert "missing_incident_status" in frozen.reason_codes

        m41 = evaluate_candidate(
            cand,
            base_produces=produces_idx,
            base_operates=operates_idx,
            existing_incident_ids=incident_ids,
            controls=M4_1_PROMOTION_CONTROLS,
        )
        assert m41.eligible_for_materialization, (cid, m41.reason_codes)
        assert m41.primary_disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT
        cand = cand.model_copy(update={"promotion": m41})
        accepted.append(cand)

    facts, _ = collect_accepted_facts(accepted)
    assert len(facts) == 4
    for fact in facts:
        assert fact.incident_attributes is not None
        assert fact.incident_attributes.get("status") is None
        assert fact.incident_attributes.get("description")

    reconstructed = apply_delta(heldout_base, facts)
    assert validate_dataset(reconstructed).ok
    new_ids = {i.id for i in reconstructed.incidents} - {i.id for i in heldout_base.incidents}
    assert len(new_ids) == 4
    for inc in reconstructed.incidents:
        if inc.id in new_ids:
            assert inc.status is None
            assert inc.description


def test_m4_1_accepts_d2_produces_without_lead_time(archived_targets, heldout_base) -> None:
    produces_idx = existing_produces_index(heldout_base)
    operates_idx = existing_operates_index(heldout_base)
    incident_ids = existing_incident_ids(heldout_base)

    accepted = []
    for cid in sorted(D2_CANDIDATE_IDS):
        cand = archived_targets[cid]
        frozen = evaluate_candidate(
            cand,
            base_produces=produces_idx,
            base_operates=operates_idx,
            existing_incident_ids=incident_ids,
            controls=FROZEN_PROMOTION_CONTROLS,
        )
        assert not frozen.eligible_for_materialization
        assert "missing_required_lead_time" in frozen.reason_codes

        m41 = evaluate_candidate(
            cand,
            base_produces=produces_idx,
            base_operates=operates_idx,
            existing_incident_ids=incident_ids,
            controls=M4_1_PROMOTION_CONTROLS,
        )
        assert m41.eligible_for_materialization, (cid, m41.reason_codes)
        cand = cand.model_copy(update={"promotion": m41})
        accepted.append(cand)

    facts, _ = collect_accepted_facts(accepted)
    assert len(facts) == 2
    for fact in facts:
        assert fact.relationship_attributes.get("lead_time_days") is None

    reconstructed = apply_delta(heldout_base, facts)
    assert validate_dataset(reconstructed).ok
    new_keys = {
        (p.facility_id, p.item_id) for p in reconstructed.produces
    } - {(p.facility_id, p.item_id) for p in heldout_base.produces}
    assert new_keys == {("M3TFAC-0091", "M3TITM-006"), ("M3TFAC-0071", "M3TITM-006")}
    for p in reconstructed.produces:
        if (p.facility_id, p.item_id) in new_keys:
            assert p.lead_time_days is None
