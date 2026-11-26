"""Deterministic rendering of validated or fallback answers."""

from __future__ import annotations

from supply_chain_kg.qa.models import (
    AnswerStatus,
    AssembledContext,
    GeneratedAnswer,
    ReferenceRegistry,
    RenderedAnswer,
    SelectionStatus,
    StructuredSelectionTrace,
    ValidationOutcome,
)


def render_deterministic_from_retrieval(
    assembled: AssembledContext,
    *,
    status: AnswerStatus = AnswerStatus.ANSWERED_WITH_QUALIFICATIONS,
) -> RenderedAnswer:
    counts = (assembled.computed_results or {}).get("counts") or {}
    op = (assembled.computed_results or {}).get("operation")
    lines = [
        f"Computed retrieval result for operation `{op}`.",
    ]
    if counts:
        lines.append("Authoritative values:")
        for k, v in counts.items():
            lines.append(f"- {k}: {v}")
    if assembled.included_result_ids:
        n_omit = len(assembled.omitted_result_ids)
        preview = ", ".join(assembled.included_result_ids[:20])
        lines.append(f"Included identities (context-bounded): {preview}")
        if n_omit:
            lines.append(
                f"Omitted {n_omit} additional identities from the model context; "
                "the complete structured answer is preserved outside the LLM context. "
                "This list is not presented as exhaustive in the explanation layer."
            )
    if assembled.mandatory_qualifications:
        lines.append("Mandatory qualifications:")
        for q in assembled.mandatory_qualifications:
            lines.append(f"- {q}")
    return RenderedAnswer(
        text="\n".join(lines),
        status=status,
        references_cited=["R1"] if True else [],
        mandatory_qualifications=list(assembled.mandatory_qualifications or []),
        computed_values_injected=dict(counts),
        presentation="deterministic_fallback",
    )


def render_non_answer(
    *,
    status: AnswerStatus,
    message: str,
    qualifications: list[str] | None = None,
) -> RenderedAnswer:
    quals = list(qualifications or [])
    text = message
    if quals:
        text += "\n\nQualifications:\n" + "\n".join(f"- {q}" for q in quals)
    return RenderedAnswer(
        text=text,
        status=status,
        mandatory_qualifications=quals,
        presentation="deterministic_non_answer",
    )


def render_from_selection_failure(trace: StructuredSelectionTrace) -> RenderedAnswer:
    status_map = {
        SelectionStatus.AMBIGUOUS_ENTITY: AnswerStatus.ABSTAINED_AMBIGUOUS,
        SelectionStatus.UNRESOLVED_ENTITY: AnswerStatus.ABSTAINED_UNRESOLVED,
        SelectionStatus.UNSUPPORTED: AnswerStatus.ABSTAINED_UNSUPPORTED,
        SelectionStatus.UNSUPPORTED_COMPOSITION: AnswerStatus.ABSTAINED_UNSUPPORTED,
        SelectionStatus.UNSUPPORTED_CONSTRAINT: AnswerStatus.ABSTAINED_UNSUPPORTED,
        SelectionStatus.INVALID_OPERATION: AnswerStatus.ABSTAINED_UNSUPPORTED,
        SelectionStatus.VALIDATION_REJECTED: AnswerStatus.RETRIEVAL_FAILED,
    }
    st = (
        SelectionStatus(trace.status)
        if not isinstance(trace.status, SelectionStatus)
        else trace.status
    )
    ans_status = status_map.get(st, AnswerStatus.ABSTAINED_UNSUPPORTED)
    msg = (
        f"Structured retrieval could not proceed (status={st.value}). "
        "No answer was generated from another strategy."
    )
    if trace.validation_errors:
        msg += " Validation: " + "; ".join(trace.validation_errors[:8])
    return render_non_answer(status=ans_status, message=msg, qualifications=list(trace.notes or []))


def render_answer(
    generation: GeneratedAnswer | None,
    validation: ValidationOutcome | None,
    assembled: AssembledContext | None,
    registry: ReferenceRegistry | None,
) -> RenderedAnswer:
    if assembled is None:
        return render_non_answer(
            status=AnswerStatus.RETRIEVAL_FAILED,
            message="No assembled context is available.",
        )
    if generation is None or validation is None:
        return render_deterministic_from_retrieval(assembled)

    if validation.used_deterministic_fallback or not validation.used_generated_answer:
        fallback = render_deterministic_from_retrieval(
            assembled,
            status=AnswerStatus.GENERATION_INVALID
            if validation.issues
            else AnswerStatus.ANSWERED_WITH_QUALIFICATIONS,
        )
        # Preserve invalid generation separately; renderer notes fallback
        extra = ""
        if validation.issues:
            extra = "\n\n[Generation rejected; deterministic fallback used. Issues: " + "; ".join(
                validation.issues[:10]
            ) + "]"
        fallback.text = fallback.text + extra
        return fallback

    # Use generation, but always append any missing mandatory qualifications
    quals = list(assembled.mandatory_qualifications or [])
    text_parts = [generation.answer.strip()]
    if generation.explanation:
        text_parts.append(generation.explanation.strip())
    cited = list(dict.fromkeys((generation.references or []) + (generation.explanation_references or [])))
    if cited:
        text_parts.append("References: " + ", ".join(cited))
    missing_quals = [
        q
        for q in quals
        if q not in (generation.limitations or []) and q[:40] not in (generation.answer or "")
    ]
    lims = list(generation.limitations or []) + missing_quals
    if lims:
        text_parts.append("Limitations:\n" + "\n".join(f"- {q}" for q in lims))
    if (assembled.truncation or {}).get("result_ids_truncated"):
        text_parts.append(
            "Note: the complete computed identity set is retained in the structured answer; "
            "only a bounded subset was included in the generation context."
        )
    counts = (assembled.computed_results or {}).get("counts") or {}
    # Inject authoritative counts when echoed incorrectly was already caught; still show auth values
    if counts:
        text_parts.append(
            "Authoritative computed values: "
            + ", ".join(f"{k}={v}" for k, v in counts.items())
        )

    status = generation.status
    return RenderedAnswer(
        text="\n\n".join(p for p in text_parts if p),
        status=status,
        references_cited=cited,
        mandatory_qualifications=quals,
        computed_values_injected=dict(counts),
        presentation="generated",
    )
