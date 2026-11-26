"""Conservative deterministic validation of generated answers."""

from __future__ import annotations

import time
from typing import Any

from supply_chain_kg.qa.models import (
    AnswerStatus,
    AssembledContext,
    GeneratedAnswer,
    ReferenceKind,
    ReferenceRegistry,
    ReferenceRole,
    ValidationOutcome,
)


_ALLOWED_STATUSES = {s.value for s in AnswerStatus}


def validate_generated_answer(
    generation: GeneratedAnswer,
    *,
    assembled: AssembledContext,
    registry: ReferenceRegistry,
) -> ValidationOutcome:
    t0 = time.perf_counter()
    issues: list[str] = []
    notes: list[str] = [
        "Validation checks schema/references/computed echoes/mandatory quals.",
        "semantic_entailment=not_assessed: valid references do not prove NL statements are supported.",
    ]

    # Status
    status_val = (
        generation.status.value
        if hasattr(generation.status, "value")
        else str(generation.status)
    )
    schema_valid = True
    if status_val not in _ALLOWED_STATUSES:
        schema_valid = False
        issues.append(f"invalid_status:{status_val}")

    # References exist
    refs = list(generation.references or []) + list(generation.explanation_references or [])
    references_valid = True
    for rid in refs:
        if rid not in registry.entries:
            references_valid = False
            issues.append(f"invented_reference:{rid}")

    # Role consistency for explicitly typed associations: alternate refs must not be sole answer refs for canonical claims
    for rid in generation.references or []:
        entry = registry.get(rid)
        if entry is None:
            continue
        if entry.kind is ReferenceKind.ALTERNATE_CLAIM and entry.role is ReferenceRole.ALTERNATIVE_CLAIM:
            # Allowed in explanation; flag if used as primary answer support without canonical ref
            if not any(
                (registry.get(r) and registry.get(r).kind in {ReferenceKind.COMPUTED_RESULT, ReferenceKind.FACT, ReferenceKind.EVIDENCE})
                for r in (generation.references or [])
            ):
                issues.append(f"alternate_claim_as_sole_answer_support:{rid}")
                references_valid = False
        if entry.kind is ReferenceKind.NON_ACCEPTED_CLAIM:
            issues.append(f"non_accepted_claim_as_answer_support:{rid}")
            references_valid = False

    # Computed field consistency (only for echoed typed fields we control)
    computed_fields_consistent = True
    authoritative = (assembled.computed_results or {}).get("counts") or {}
    for key, echoed in (generation.computed_field_echo or {}).items():
        if key in authoritative and str(authoritative[key]) != str(echoed):
            computed_fields_consistent = False
            issues.append(f"computed_field_mismatch:{key}:auth={authoritative[key]}:echo={echoed}")

    # Truncation disclosure
    trunc = assembled.truncation or {}
    truncation_disclosed = True
    if trunc.get("result_ids_truncated") or trunc.get("budget_limitation"):
        blob = " ".join(
            [
                generation.answer or "",
                generation.explanation or "",
                " ".join(generation.limitations or []),
            ]
        ).lower()
        markers = ("truncat", "omitted", "not exhaustive", "partial list", "budget")
        if not any(m in blob for m in markers):
            # Also OK if mandatory quals mention truncation
            mq = " ".join(assembled.mandatory_qualifications or []).lower()
            if not any(m in mq for m in ("truncat", "omitted", "exhaustive", "budget")):
                truncation_disclosed = False
                issues.append("truncation_not_disclosed")

    # Mandatory qualifications: check final generation text OR limitations list;
    # renderer will still inject them. Here we record whether generation preserved them.
    mandatory_qualifications_preserved = True
    gen_blob = " ".join(
        [generation.answer or "", generation.explanation or "", " ".join(generation.limitations or [])]
    )
    for q in assembled.mandatory_qualifications or []:
        # Soft check: first 40 chars of qualification or key phrase
        needle = q[:48]
        if needle and needle not in gen_blob and q not in (generation.limitations or []):
            mandatory_qualifications_preserved = False
            issues.append(f"missing_mandatory_qualification_in_generation:{needle}")

    # Status vs retrieval answerability
    status_consistent_with_retrieval = True
    ans = assembled.answerability or {}
    if ans.get("execution_outcome") in {"failed", "error", "rejected"}:
        if status_val not in {
            AnswerStatus.RETRIEVAL_FAILED.value,
            AnswerStatus.ABSTAINED_UNSUPPORTED.value,
            AnswerStatus.GENERATION_INVALID.value,
        }:
            # Generation answering after failed retrieval
            if status_val in {AnswerStatus.ANSWERED.value, AnswerStatus.ANSWERED_WITH_QUALIFICATIONS.value}:
                status_consistent_with_retrieval = False
                issues.append("answered_despite_retrieval_failure")
    if ans.get("empty_result_set") and status_val == AnswerStatus.ANSWERED.value:
        # Prefer empty_result or qualifications
        status_consistent_with_retrieval = False
        issues.append("answered_without_empty_or_qualification_on_empty_set")

    valid = (
        schema_valid
        and references_valid
        and computed_fields_consistent
        and status_consistent_with_retrieval
    )
    outcome = ValidationOutcome(
        schema_valid=schema_valid,
        references_valid=references_valid,
        computed_fields_consistent=computed_fields_consistent,
        mandatory_qualifications_preserved=mandatory_qualifications_preserved,
        status_consistent_with_retrieval=status_consistent_with_retrieval,
        truncation_disclosed=truncation_disclosed,
        used_generated_answer=valid,
        used_deterministic_fallback=not valid,
        semantic_entailment="not_assessed",
        issues=issues,
        notes=notes
        + [f"validation_ms={round((time.perf_counter() - t0) * 1000, 3)}"],
    )
    return outcome
