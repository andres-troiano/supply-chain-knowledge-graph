"""End-to-end knowledge construction pipeline (in-memory by default)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Literal

from supply_chain_kg.knowledge_construction.candidates import build_candidates_for_document
from supply_chain_kg.knowledge_construction.catalogs import (
    existing_incident_ids,
    existing_operates_index,
    existing_produces_index,
    load_item_catalog,
    load_partition_base_dataset,
    master_candidates_from_dataset,
)
from supply_chain_kg.knowledge_construction.conflicts import (
    apply_conflict_markers,
    detect_batch_conflicts,
)
from supply_chain_kg.knowledge_construction.dataset_build import (
    apply_delta,
    collect_accepted_facts,
    validate_reconstructed,
)
from supply_chain_kg.knowledge_construction.linking import (
    M33_E3_CONFIGURATION,
    M33_E4_CONFIGURATION,
    resolve_local_entities,
)
from supply_chain_kg.knowledge_construction.local_grouping import (
    group_document_mentions,
    independent_groups,
)
from supply_chain_kg.knowledge_construction.models import (
    BENCHMARK_AS_OF_DATE,
    ITEM_LINKING_VERSION_1_0_0,
    ConstructionRunResult,
    ResolutionStatus,
)
from supply_chain_kg.knowledge_construction.promotion import (
    M4_1_PROMOTION_CONTROLS,
    PromotionControls,
    evaluate_candidate,
)
from supply_chain_kg.knowledge_extraction.interface import ExtractionResult, KnowledgeExtractor
from supply_chain_kg.knowledge_extraction.models import Document, MentionEntityType
from supply_chain_kg.models import Dataset

LinkingMode = Literal["runtime", "oracle", "none", "hybrid"]
GroupingMode = Literal["grouped", "independent"]


@dataclass
class ConstructionConfig:
    configuration_id: str = "m3.3-construction-1.0.0"
    linking_configuration_id: str = M33_E3_CONFIGURATION.configuration_id
    linking_mode: LinkingMode = "runtime"
    grouping_mode: GroupingMode = "grouped"
    as_of_date: date = BENCHMARK_AS_OF_DATE
    matching_configuration: Any = None  # MatchingConfiguration | None
    # M4.1 default: descriptive incompleteness does not block acceptance.
    # M3.4 matrix / ablations continue to pass FROZEN_PROMOTION_CONTROLS explicitly.
    promotion_controls: PromotionControls = field(default_factory=lambda: M4_1_PROMOTION_CONTROLS)
    # When True, skip M1 validation (analytical partial-knowledge graphs only).
    analytical_mode: bool = False
    # Default preserves construction-config ≤1.1.0 historical item linking.
    item_linking_version: str = ITEM_LINKING_VERSION_1_0_0


def construct_partition(
    *,
    partition: str,
    documents: list[Document],
    extract_fn: Callable[[Document], ExtractionResult],
    config: ConstructionConfig,
    oracle_identity_fn: Callable[[str], dict[str, tuple[str, ResolutionStatus]]] | None = None,
    root: Path | None = None,
    collect_accepted_fn: Callable | None = None,
    apply_delta_fn: Callable | None = None,
) -> tuple[ConstructionRunResult, Dataset | Any, list[str]]:
    """Run construction over a partition. Returns (result, reconstructed, validation_errors)."""
    base = load_partition_base_dataset(partition, root=root)
    catalog = master_candidates_from_dataset(base)
    items = load_item_catalog(partition, root=root)
    produces_idx = existing_produces_index(base)
    operates_idx = existing_operates_index(base)
    incident_ids = existing_incident_ids(base)

    match_cfg = config.matching_configuration or M33_E3_CONFIGURATION
    controls = config.promotion_controls or M4_1_PROMOTION_CONTROLS

    all_groups = []
    all_resolutions = []
    all_candidates = []

    # Process documents independently for grouping/linking; conflicts across batch later.
    doc_results: list[tuple[Document, ExtractionResult]] = []
    for doc in sorted(documents, key=lambda d: d.document_id):
        result = extract_fn(doc)
        doc_results.append((doc, result))

    for doc, result in doc_results:
        if result.grounded is None:
            continue
        mentions = [
            m
            for m in result.grounded.mentions
            if m.entity_type != MentionEntityType.INCIDENT
        ]
        if config.grouping_mode == "independent":
            groups = independent_groups(doc.document_id, mentions)
        else:
            groups = group_document_mentions(doc.document_id, mentions)
            # Drop incident-typed if any slipped through
            groups = [g for g in groups if g.entity_type.lower() != "incident"]

        # runtime and hybrid run E3; oracle-only skips runtime resolutions.
        if config.linking_mode in {"runtime", "hybrid"}:
            resolutions = resolve_local_entities(groups, catalog, configuration=match_cfg)
        else:
            resolutions = []

        oracle_ids = None
        if oracle_identity_fn is not None and config.linking_mode in {"oracle", "hybrid"}:
            oracle_ids = oracle_identity_fn(doc.document_id)
        elif config.linking_mode == "oracle":
            raise ValueError("oracle linking mode requires oracle_identity_fn")

        candidates = build_candidates_for_document(
            doc,
            result,
            groups,
            resolutions,
            item_catalog=items,
            existing_incident_ids=incident_ids,
            oracle_identities=oracle_ids,
            item_linking_version=config.item_linking_version,
        )

        all_groups.extend(groups)
        all_resolutions.extend(resolutions)
        all_candidates.extend(candidates)

    # Order-independent conflict detection on full batch
    conflicts = detect_batch_conflicts(all_candidates)
    conflict_map = apply_conflict_markers(all_candidates, conflicts)

    # Promote each candidate
    for c in all_candidates:
        decision = evaluate_candidate(
            c,
            base_produces=produces_idx,
            base_operates=operates_idx,
            existing_incident_ids=incident_ids,
            batch_conflict_group_id=conflict_map.get(c.candidate_id),
            as_of=config.as_of_date,
            controls=controls,
        )
        c.promotion = decision
        c.validation_outcomes = decision.validation_outcomes

    accept_fn = collect_accepted_fn or collect_accepted_facts
    accepted, corroborations = accept_fn(all_candidates)

    delta_fn = apply_delta_fn or apply_delta
    reconstructed = delta_fn(base, accepted)
    if config.analytical_mode:
        errors: list[str] = ["analytical_mode: not eligible for canonical Neo4j materialization"]
    else:
        errors = validate_reconstructed(reconstructed)

    run = ConstructionRunResult(
        run_id=config.configuration_id,
        partition=partition,
        configuration_id=config.configuration_id,
        extraction_method="provided",
        linking_method=config.linking_mode,
        policy_version=controls.policy_version,
        as_of_date=config.as_of_date,
        document_ids=[d.document_id for d in documents],
        local_entities=all_groups,
        entity_resolutions=all_resolutions,
        candidates=all_candidates,
        conflict_groups=conflicts,
        accepted_facts=accepted,
        corroborations=corroborations,
        withheld_candidates=[
            c.candidate_id
            for c in all_candidates
            if c.materialization_status == "withheld"
        ],
        metadata={
            "grouping_mode": config.grouping_mode,
            "linking_configuration_id": match_cfg.configuration_id,
            "validation_error_count": len(errors),
            "analytical_mode": config.analytical_mode,
            "promotion_controls": {
                "enforce_modality": controls.enforce_modality,
                "enforce_stance": controls.enforce_stance,
                "enforce_assertion_temporal": controls.enforce_assertion_temporal,
                "enforce_identity_abstention": controls.enforce_identity_abstention,
                "enforce_polarity": controls.enforce_polarity,
                "require_incident_type": controls.require_incident_type,
                "require_incident_start_date": controls.require_incident_start_date,
                "require_incident_status": controls.require_incident_status,
                "require_produces_lead_time": controls.require_produces_lead_time,
            },
            "base_incident_count": len(base.incidents),
            "base_produces_count": len(base.produces),
            "base_affects_count": len(base.incident_facilities),
            "reconstructed_incident_count": (
                len(reconstructed.incidents)
                if hasattr(reconstructed, "incidents")
                else None
            ),
            "reconstructed_produces_count": (
                len(reconstructed.produces)
                if hasattr(reconstructed, "produces")
                else None
            ),
            "reconstructed_affects_count": (
                len(reconstructed.incident_facilities)
                if hasattr(reconstructed, "incident_facilities")
                else None
            ),
        },
    )
    return run, reconstructed, errors


def extract_with_extractor(extractor: KnowledgeExtractor) -> Callable[[Document], ExtractionResult]:
    return extractor.extract
