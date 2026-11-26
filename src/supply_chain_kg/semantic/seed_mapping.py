"""Operation-aware canonical seed mapping with deterministic epistemic filtering."""

from __future__ import annotations

from typing import Any

from supply_chain_kg.semantic.models import (
    CanonicalSeed,
    ExcludedClaim,
    ScoredCandidate,
    SeedMappingResult,
    SeedType,
    StructuralOperation,
)

# Positive expansion requires verified support for an existing canonical fact.
_POSITIVE_SUPPORT_ROLES = frozenset({"supports"})
_POSITIVE_MATERIALIZATION = frozenset({"accepted", "corroboration_only"})

_NEGATIVE_OR_NON_SUPPORT = frozenset(
    {
        "negative_assertion",
        "planned_or_conditional",
        "rejected_or_unendorsed",
        "attribute_conflict",
        "unresolved_entity",
        "ambiguous_entity",
        "possible_only",
        "historical_not_current",
    }
)


def _seed_key(entity_type: str, entity_id: str) -> tuple[str, str]:
    return (entity_type, entity_id)


def _add_seed(
    seeds: dict[tuple[str, str], CanonicalSeed],
    *,
    entity_type: str,
    entity_id: str,
    source: str,
    unit_id: str,
    fact_id: str | None = None,
    predicate: str | None = None,
    assertion_uid: str | None = None,
    note: str | None = None,
) -> None:
    key = _seed_key(entity_type, entity_id)
    seed = seeds.get(key)
    if seed is None:
        seed = CanonicalSeed(
            entity_type=entity_type,
            entity_id=entity_id,
            source=source,  # type: ignore[arg-type]
        )
        seeds[key] = seed
    if unit_id not in seed.matched_unit_ids:
        seed.matched_unit_ids.append(unit_id)
    if fact_id and fact_id not in seed.matched_fact_ids:
        seed.matched_fact_ids.append(fact_id)
    if predicate and predicate not in seed.matched_predicates:
        seed.matched_predicates.append(predicate)
    if assertion_uid and assertion_uid not in seed.matched_assertion_uids:
        seed.matched_assertion_uids.append(assertion_uid)
    if note and note not in seed.notes:
        seed.notes.append(note)


def _compatible_entity_type(op: StructuralOperation, entity_type: str) -> bool:
    if op is StructuralOperation.SEMANTIC_ENTITY_DISCOVERY:
        return True
    if op is StructuralOperation.CLAIM_RETRIEVAL:
        return False  # claim-only; entity hits may still be reported as discovery seeds separately
    if op is StructuralOperation.FACILITY_PRODUCTION:
        return entity_type == "Facility"
    if op in (
        StructuralOperation.DIRECT_DEPENDENCIES,
        StructuralOperation.TRANSITIVE_DEPENDENCIES,
    ):
        return entity_type == "Item"
    if op in (
        StructuralOperation.EXPOSED_ORDERS,
        StructuralOperation.EXPOSED_CUSTOMERS,
        StructuralOperation.ALTERNATIVE_SOURCES,
    ):
        return entity_type == "Incident"
    if op is StructuralOperation.FACT_EVIDENCE:
        return True
    return False


def _seed_type_allows(requested: SeedType, entity_type: str) -> bool:
    if requested is SeedType.ANY:
        return True
    if requested is SeedType.ASSERTION:
        return False
    return requested.value == entity_type


def map_candidates_to_seeds(
    selected: list[ScoredCandidate],
    *,
    operation: StructuralOperation,
    requested_seed_type: SeedType = SeedType.ANY,
    preserve_matched_fact_scope: bool = True,
) -> SeedMappingResult:
    """Map selected candidates to expansion seeds; keep non-accepted claims separate."""
    seeds: dict[tuple[str, str], CanonicalSeed] = {}
    excluded: list[ExcludedClaim] = []
    matched_assertions: list[dict[str, Any]] = []
    unsupported: list[str] = []
    notes: list[str] = [
        "Semantic relevance ≠ epistemic acceptance.",
        "Positive expansion requires support_role=supports and "
        "materialization_status in {accepted, corroboration_only}.",
    ]

    claim_only = operation is StructuralOperation.CLAIM_RETRIEVAL

    for cand in selected:
        meta = cand.metadata
        if cand.collection.value == "entities":
            et = str(meta.get("entity_type") or "")
            eid = str(meta.get("entity_id") or "")
            if not et or not eid:
                continue
            if not _seed_type_allows(requested_seed_type, et):
                notes.append(f"entity_hit_filtered_by_seed_type:{et}:{eid}")
                continue
            if claim_only:
                # Still record as discovery-oriented seed for claim+entity context
                _add_seed(
                    seeds,
                    entity_type=et,
                    entity_id=eid,
                    source="entity_hit",
                    unit_id=cand.unit_id,
                    note="entity_hit_under_claim_retrieval",
                )
                continue
            if not _compatible_entity_type(operation, et):
                unsupported.append(
                    f"entity_type_incompatible_with_operation:{et}:{operation.value}:{eid}"
                )
                continue
            _add_seed(
                seeds,
                entity_type=et,
                entity_id=eid,
                source="entity_hit",
                unit_id=cand.unit_id,
            )
            continue

        # Assertion candidate
        assertion_uid = str(meta.get("assertion_uid") or cand.unit_id.replace("assertion:", "", 1))
        disposition = meta.get("disposition")
        support_role = meta.get("support_role")
        mat_status = meta.get("materialization_status")
        fact_id = meta.get("fact_id")
        predicate = meta.get("predicate")
        subject_id = meta.get("subject_canonical_id")
        object_id = meta.get("object_canonical_id")
        polarity = meta.get("polarity")
        modality = meta.get("modality")

        record = {
            "assertion_uid": assertion_uid,
            "document_id": meta.get("document_id"),
            "predicate": predicate,
            "polarity": polarity,
            "modality": modality,
            "disposition": disposition,
            "support_role": support_role,
            "materialization_status": mat_status,
            "fact_id": fact_id,
            "subject_canonical_id": subject_id,
            "object_canonical_id": object_id,
            "unit_id": cand.unit_id,
            "evidence_quotes": meta.get("evidence_quotes") or [],
        }
        matched_assertions.append(record)

        positive = (
            support_role in _POSITIVE_SUPPORT_ROLES
            and mat_status in _POSITIVE_MATERIALIZATION
            and bool(fact_id)
        )

        if not positive:
            reason = "non_positive_epistemic_state"
            if disposition in _NEGATIVE_OR_NON_SUPPORT:
                reason = f"disposition:{disposition}"
            elif support_role == "negative":
                reason = "support_role:negative"
            elif support_role == "relates_non_supporting":
                reason = "support_role:relates_non_supporting"
            elif support_role == "unresolved":
                reason = "support_role:unresolved"
            elif not fact_id:
                reason = "missing_fact_id"
            elif mat_status == "withheld":
                reason = "materialization_withheld"
            excluded.append(
                ExcludedClaim(
                    assertion_uid=assertion_uid,
                    reason=reason,
                    disposition=str(disposition) if disposition else None,
                    support_role=str(support_role) if support_role else None,
                    materialization_status=str(mat_status) if mat_status else None,
                    fact_id=str(fact_id) if fact_id else None,
                    subject_id=str(subject_id) if subject_id else None,
                    object_id=str(object_id) if object_id else None,
                    metadata={
                        "predicate": predicate,
                        "polarity": polarity,
                        "modality": modality,
                        "unit_id": cand.unit_id,
                        "note": "Retrievable as non-accepted/related context; not a positive expansion seed.",
                    },
                )
            )
            if claim_only:
                continue
            continue

        # Positive mapping — operation-aware endpoint selection (prevent scope drift)
        if claim_only:
            # Do not expand; keep assertion in matched list only
            continue

        if operation is StructuralOperation.FACILITY_PRODUCTION:
            if predicate == "PRODUCES" and subject_id:
                # Preserve matched PRODUCES fact scope: facility seed is OK for facility_production,
                # but matched_fact_ids retain the specific item relationship.
                if preserve_matched_fact_scope and object_id:
                    notes.append(
                        f"produces_scope_preserved:facility={subject_id}:item={object_id}:fact={fact_id}"
                    )
                _add_seed(
                    seeds,
                    entity_type="Facility",
                    entity_id=str(subject_id),
                    source="assertion_mapping",
                    unit_id=cand.unit_id,
                    fact_id=str(fact_id) if fact_id else None,
                    predicate=str(predicate) if predicate else None,
                    assertion_uid=assertion_uid,
                    note="facility_from_produces_assertion",
                )
            elif predicate == "OPERATES" and object_id:
                _add_seed(
                    seeds,
                    entity_type="Facility",
                    entity_id=str(object_id),
                    source="assertion_mapping",
                    unit_id=cand.unit_id,
                    fact_id=str(fact_id) if fact_id else None,
                    predicate=str(predicate) if predicate else None,
                    assertion_uid=assertion_uid,
                )
            else:
                unsupported.append(
                    f"cannot_map_assertion_to_facility_production:{assertion_uid}:{predicate}"
                )

        elif operation in (
            StructuralOperation.DIRECT_DEPENDENCIES,
            StructuralOperation.TRANSITIVE_DEPENDENCIES,
        ):
            if predicate == "PRODUCES" and object_id:
                _add_seed(
                    seeds,
                    entity_type="Item",
                    entity_id=str(object_id),
                    source="assertion_mapping",
                    unit_id=cand.unit_id,
                    fact_id=str(fact_id) if fact_id else None,
                    predicate=str(predicate) if predicate else None,
                    assertion_uid=assertion_uid,
                    note="item_from_produces_assertion",
                )
            else:
                unsupported.append(
                    f"cannot_map_assertion_to_item_deps:{assertion_uid}:{predicate}"
                )

        elif operation in (
            StructuralOperation.EXPOSED_ORDERS,
            StructuralOperation.EXPOSED_CUSTOMERS,
            StructuralOperation.ALTERNATIVE_SOURCES,
        ):
            # Q4/Q5/Q6 seeded by incident_id. Preserve facility-specific matched fact.
            if predicate == "AFFECTS" and subject_id:
                if object_id and preserve_matched_fact_scope:
                    notes.append(
                        f"affects_scope_preserved:incident={subject_id}:facility={object_id}:fact={fact_id}"
                    )
                _add_seed(
                    seeds,
                    entity_type="Incident",
                    entity_id=str(subject_id),
                    source="assertion_mapping",
                    unit_id=cand.unit_id,
                    fact_id=str(fact_id) if fact_id else None,
                    predicate=str(predicate) if predicate else None,
                    assertion_uid=assertion_uid,
                    note="incident_from_affects_assertion",
                )
            else:
                unsupported.append(
                    f"cannot_map_assertion_to_incident_op:{assertion_uid}:{predicate}"
                )

        elif operation is StructuralOperation.FACT_EVIDENCE:
            if fact_id:
                # Seed both endpoints when known for evidence lookup context
                if subject_id:
                    # Infer label coarsely from id prefix
                    et = _guess_type(str(subject_id))
                    if et:
                        _add_seed(
                            seeds,
                            entity_type=et,
                            entity_id=str(subject_id),
                            source="assertion_mapping",
                            unit_id=cand.unit_id,
                            fact_id=str(fact_id),
                            predicate=str(predicate) if predicate else None,
                            assertion_uid=assertion_uid,
                        )
                if object_id:
                    et = _guess_type(str(object_id))
                    if et:
                        _add_seed(
                            seeds,
                            entity_type=et,
                            entity_id=str(object_id),
                            source="assertion_mapping",
                            unit_id=cand.unit_id,
                            fact_id=str(fact_id),
                            predicate=str(predicate) if predicate else None,
                            assertion_uid=assertion_uid,
                        )
            else:
                unsupported.append(f"fact_evidence_missing_fact_id:{assertion_uid}")

        elif operation is StructuralOperation.SEMANTIC_ENTITY_DISCOVERY:
            for eid, guess in ((subject_id, _guess_type), (object_id, _guess_type)):
                if not eid:
                    continue
                et = guess(str(eid))
                if et and _seed_type_allows(requested_seed_type, et):
                    _add_seed(
                        seeds,
                        entity_type=et,
                        entity_id=str(eid),
                        source="assertion_mapping",
                        unit_id=cand.unit_id,
                        fact_id=str(fact_id) if fact_id else None,
                        predicate=str(predicate) if predicate else None,
                        assertion_uid=assertion_uid,
                    )

    # Filter seeds by requested type
    final_seeds = []
    for seed in seeds.values():
        if requested_seed_type is SeedType.ASSERTION:
            continue
        if not _seed_type_allows(requested_seed_type, seed.entity_type):
            continue
        final_seeds.append(seed)
    final_seeds.sort(key=lambda s: (s.entity_type, s.entity_id))

    return SeedMappingResult(
        seeds=final_seeds,
        excluded_claims=excluded,
        matched_assertions=matched_assertions,
        unsupported_cases=unsupported,
        notes=notes,
    )


def _guess_type(entity_id: str) -> str | None:
    if entity_id.startswith("GSUP-"):
        return "Supplier"
    if entity_id.startswith("GFAC-"):
        return "Facility"
    if entity_id.startswith("GITM-"):
        return "Item"
    if entity_id.startswith("GINC-") or entity_id.startswith("DOCINC-"):
        return "Incident"
    if entity_id.startswith("GCUS-"):
        return "Customer"
    if entity_id.startswith("GORD-"):
        return "Order"
    return None
