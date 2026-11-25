"""Stable identifiers for reified facts, assertions, and attribute facts."""

from __future__ import annotations

from supply_chain_kg.knowledge_extraction.models import Predicate


def relational_fact_id(predicate: str | Predicate, subject_id: str, object_id: str) -> str:
    """Deterministic fact id shared by M2 structured and M3 documentary paths.

    Compatible with existing M3 accepted-fact ids for AFFECTS and PRODUCES:
    - AFFECTS: ``FACT-{incident}-{facility}``
    - PRODUCES: ``FACT-{facility}-{item}-PRODUCES``
    Other predicates use an explicit suffix to avoid collisions.
    """
    pred = predicate.value if isinstance(predicate, Predicate) else str(predicate)
    pred = pred.upper()
    if pred == "AFFECTS":
        return f"FACT-{subject_id}-{object_id}"
    if pred == "PRODUCES":
        return f"FACT-{subject_id}-{object_id}-PRODUCES"
    if pred == "OPERATES":
        return f"FACT-{subject_id}-{object_id}-OPERATES"
    if pred == "USED_IN":
        return f"FACT-{subject_id}-{object_id}-USED_IN"
    if pred == "REQUIRED_BY":
        return f"FACT-{subject_id}-{object_id}-REQUIRED_BY"
    if pred == "PLACES":
        return f"FACT-{subject_id}-{object_id}-PLACES"
    raise ValueError(f"unsupported predicate for fact identity: {pred}")


def assertion_uid(document_id: str, assertion_id: str) -> str:
    """Globally unambiguous assertion identity (document-local assertion_id)."""
    return f"{document_id}:{assertion_id}"


def decision_uid(candidate_id: str) -> str:
    """Construction decision identity — one per candidate evaluation under a policy run.

    Scope: candidate_id is ``{document_id}:{assertion_id}`` for the current
    construction pipeline. Alternative extractors or policy versions that reuse
    the same candidate_id without changing content are treated as the same
    decision for idempotent upsert; incompatible content under the same id is
    rejected at write time.

    Authorized M4.3 status updates use ``status_update_decision_uid`` instead.
    """
    return f"DEC-{candidate_id}"


def attribute_fact_id(owner_kind: str, owner_id: str, attribute_name: str, value: str) -> str:
    """Identity of a typed attribute value on an entity or relational fact."""
    safe_value = value.replace(" ", "_")
    return f"ATTR-{owner_kind}-{owner_id}-{attribute_name}-{safe_value}"


def source_record_uid(
    source_system: str,
    record_type: str,
    record_key: str,
    *,
    dataset_id: str = "default",
) -> str:
    return f"SRC-{dataset_id}-{source_system}-{record_type}-{record_key}"
