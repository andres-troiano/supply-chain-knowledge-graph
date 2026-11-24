"""Batch-level conflict detection (order-independent)."""

from __future__ import annotations

from collections import defaultdict

from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition
from supply_chain_kg.knowledge_construction.models import (
    CanonicalCandidateAssertion,
    ConflictGroup,
)
from supply_chain_kg.knowledge_extraction.models import Predicate


def fact_key(candidate: CanonicalCandidateAssertion) -> str | None:
    """Canonical fact identity key when both endpoints are known."""
    subj = candidate.subject.canonical_id
    obj = candidate.object.canonical_id
    if candidate.predicate == Predicate.AFFECTS:
        # Incident id may be assigned even when facility unresolved
        if not subj:
            return None
        return f"AFFECTS|{subj}|{obj or '?'}"
    if not subj or not obj:
        return None
    return f"{candidate.predicate.value}|{subj}|{obj}"


def detect_batch_conflicts(
    candidates: list[CanonicalCandidateAssertion],
) -> list[ConflictGroup]:
    """Detect incompatible eligible-looking candidates for the same novel fact."""
    groups: dict[str, list[CanonicalCandidateAssertion]] = defaultdict(list)
    for c in candidates:
        key = fact_key(c)
        if key is None:
            continue
        # Only consider positive endorsed asserted current-ish claims for conflict
        if c.predicate == Predicate.PRODUCES:
            groups[key].append(c)
        elif c.predicate == Predicate.AFFECTS:
            groups[key].append(c)

    conflicts: list[ConflictGroup] = []
    conflict_idx = 0
    for key, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        if members[0].predicate == Predicate.PRODUCES:
            conflict = _produces_conflicts(key, members, conflict_idx)
            if conflict:
                conflicts.append(conflict)
                conflict_idx += 1
        elif members[0].predicate == Predicate.AFFECTS:
            conflict = _affects_conflicts(key, members, conflict_idx)
            if conflict:
                conflicts.append(conflict)
                conflict_idx += 1
    return conflicts


def _produces_conflicts(
    key: str,
    members: list[CanonicalCandidateAssertion],
    idx: int,
) -> ConflictGroup | None:
    # Conflicting explicit lead times among positive endorsed asserted current claims
    lead_times: dict[int, list[str]] = defaultdict(list)
    positives = []
    negatives = []
    for m in members:
        if m.polarity.value == "negative" and m.source_stance.value == "endorsed":
            if m.temporal_scope.value == "current_at_publication":
                negatives.append(m)
        if (
            m.polarity.value == "positive"
            and m.modality.value == "asserted"
            and m.source_stance.value == "endorsed"
            and m.temporal_scope.value == "current_at_publication"
        ):
            positives.append(m)
            lt = (m.relationship_attributes or {}).get("lead_time_days")
            if isinstance(lt, int):
                lead_times[lt].append(m.candidate_id)

    if positives and negatives:
        return ConflictGroup(
            conflict_group_id=f"CFG{idx+1}",
            fact_key=key,
            candidate_ids=[m.candidate_id for m in positives + negatives],
            reason="contradictory_current_positive_and_negative",
            details={"positive": len(positives), "negative": len(negatives)},
        )
    if len(lead_times) > 1:
        return ConflictGroup(
            conflict_group_id=f"CFG{idx+1}",
            fact_key=key,
            candidate_ids=[cid for ids in lead_times.values() for cid in ids],
            reason="conflicting_lead_times",
            details={"lead_times": {str(k): v for k, v in lead_times.items()}},
        )
    return None


def _affects_conflicts(
    key: str,
    members: list[CanonicalCandidateAssertion],
    idx: int,
) -> ConflictGroup | None:
    # Conflicting incident-level attributes for same proposed incident id
    types = set()
    statuses = set()
    dates = set()
    for m in members:
        attrs = m.incident_attributes or {}
        if attrs.get("type"):
            types.add(attrs["type"])
        if attrs.get("status"):
            statuses.add(attrs["status"])
        if attrs.get("start_date"):
            dates.add(str(attrs["start_date"]))
    if len(types) > 1 or len(statuses) > 1 or len(dates) > 1:
        return ConflictGroup(
            conflict_group_id=f"CFG{idx+1}",
            fact_key=key,
            candidate_ids=[m.candidate_id for m in members],
            reason="conflicting_incident_attributes",
            details={"types": sorted(types), "statuses": sorted(statuses), "dates": sorted(dates)},
        )
    return None


def apply_conflict_markers(
    candidates: list[CanonicalCandidateAssertion],
    conflicts: list[ConflictGroup],
) -> dict[str, str]:
    """Return candidate_id → conflict_group_id for members of conflict groups."""
    mapping: dict[str, str] = {}
    for g in conflicts:
        for cid in g.candidate_ids:
            mapping[cid] = g.conflict_group_id
    for c in candidates:
        if c.candidate_id in mapping:
            c.conflict_group_ids.append(mapping[c.candidate_id])
    return mapping
