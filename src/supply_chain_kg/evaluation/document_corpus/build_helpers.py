"""Shared helpers for authoring and writing M3.1 corpus artifacts."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from supply_chain_kg.evaluation.document_corpus.annotations import (
    AssertionEligibilityGold,
    CanonicalFactGold,
    DocumentEvaluationBundle,
    DocumentExtractionGold,
    EventIdentityGold,
    ItemAliasCatalog,
    ItemAliasEntry,
    MentionIdentityGold,
    NegativeCandidateAssertion,
    PartitionGraphBundle,
)
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.knowledge_extraction.corpus import (
    DocumentManifestEntry,
    PartitionManifest,
)
from supply_chain_kg.knowledge_extraction.evidence import make_span
from supply_chain_kg.knowledge_extraction.models import (
    Assertion,
    Document,
    DocumentType,
    EntityMention,
    EvidenceSpan,
    ExtractedIncident,
    LocalEventReference,
    MentionEntityType,
    MentionReference,
    Modality,
    Polarity,
    Predicate,
    TemporalScope,
    planned_canonical_incident_id,
)
from supply_chain_kg.models import (
    Dataset,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ProducesRecord,
)


def span(text: str, quote: str, *, occurrence_index: int = 0) -> EvidenceSpan:
    return make_span(text, quote, occurrence_index=occurrence_index)


def mention_ref(entity_type: MentionEntityType, mention_id: str) -> MentionReference:
    return MentionReference(entity_type=entity_type, mention_id=mention_id)


def event_ref(local_event_id: str) -> LocalEventReference:
    return LocalEventReference(local_event_id=local_event_id)


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(payload, "model_dump"):
        data = payload.model_dump(mode="json")
    else:
        data = payload
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_partition_artifacts(
    *,
    partition_dir: Path,
    partition: str,
    corpus_version: str,
    annotation_version: str,
    benchmark_as_of_date: str,
    base_dataset_version: str,
    generation_seed: int | None,
    documents: list[Document],
    bundles: list[DocumentEvaluationBundle],
    base_graph: Dataset,
    final_graph: Dataset,
    item_catalog: ItemAliasCatalog,
    graph_bundle: PartitionGraphBundle,
    scenario_by_doc: dict[str, list[str]],
    notes: str | None = None,
) -> PartitionManifest:
    docs_dir = partition_dir / "documents"
    ann_dir = partition_dir / "annotations"
    docs_dir.mkdir(parents=True, exist_ok=True)
    ann_dir.mkdir(parents=True, exist_ok=True)

    # Clear previous artifacts for deterministic rebuild
    for path in docs_dir.glob("*.json"):
        path.unlink()
    for path in ann_dir.glob("*.json"):
        path.unlink()

    entries: list[DocumentManifestEntry] = []
    by_id = {b.extraction.document_id: b for b in bundles}
    for document in documents:
        dump_json(docs_dir / f"{document.document_id}.json", document)
        bundle = by_id[document.document_id]
        dump_json(ann_dir / f"{document.document_id}.json", bundle)
        entries.append(
            DocumentManifestEntry(
                document_id=document.document_id,
                relative_path=f"documents/{document.document_id}.json",
                document_type=document.document_type,
                content_hash=document.content_hash or "",
                scenarios=scenario_by_doc.get(document.document_id, []),
            )
        )

    write_dataset(base_graph, partition_dir / "base_graph")
    write_dataset(final_graph, partition_dir / "expected_final_graph")
    dump_json(partition_dir / "item_catalog.json", item_catalog)
    dump_json(partition_dir / "graph_bundle.json", graph_bundle)

    manifest = PartitionManifest(
        partition=partition,
        corpus_version=corpus_version,
        generation_seed=generation_seed,
        benchmark_as_of_date=benchmark_as_of_date,
        base_dataset_version=base_dataset_version,
        annotation_version=annotation_version,
        documents=entries,
        notes=notes,
    )
    dump_json(partition_dir / "manifest.json", manifest)
    return manifest


def clone_dataset(dataset: Dataset) -> Dataset:
    return Dataset.model_validate(deepcopy(dataset.model_dump(mode="json")))


def add_incident(
    dataset: Dataset,
    *,
    incident_id: str,
    incident_type: IncidentType,
    start_date: date,
    status: IncidentStatus,
    facility_ids: Iterable[str],
) -> Dataset:
    ds = clone_dataset(dataset)
    ds.incidents.append(
        IncidentRecord(
            id=incident_id,
            type=incident_type,
            start_date=start_date,
            status=status,
        )
    )
    for fid in facility_ids:
        ds.incident_facilities.append(
            IncidentFacilityRecord(incident_id=incident_id, facility_id=fid)
        )
    return ds


def add_produces(
    dataset: Dataset,
    *,
    facility_id: str,
    item_id: str,
    lead_time_days: int,
) -> Dataset:
    ds = clone_dataset(dataset)
    ds.produces.append(
        ProducesRecord(
            facility_id=facility_id,
            item_id=item_id,
            lead_time_days=lead_time_days,
        )
    )
    return ds


def default_item_catalog(partition: str, dataset: Dataset, *, ambiguous: dict[str, list[str]] | None = None) -> ItemAliasCatalog:
    entries: list[ItemAliasEntry] = []
    for item in dataset.items:
        aliases: list[str] = []
        # Stable, non-leaky aliases derived from catalog names only
        if " " in item.name:
            aliases.append(item.name.split()[-1])
        if item.name.endswith(" Kit"):
            aliases.append(item.name.replace(" Kit", ""))
        entries.append(
            ItemAliasEntry(
                item_id=item.id,
                canonical_name=item.name,
                item_code=item.id,
                aliases=aliases,
            )
        )
    return ItemAliasCatalog(
        catalog_version="m3.1-item-catalog-1.0.0",
        partition=partition,
        entries=entries,
        ambiguous_aliases=ambiguous or {},
        notes="Visible catalog aliases only; held-out mention gold is separate.",
    )


def make_assertion(
    *,
    assertion_id: str,
    document_id: str,
    subject,
    predicate: Predicate,
    obj,
    polarity: Polarity,
    modality: Modality,
    temporal_scope: TemporalScope,
    evidence_spans: list[EvidenceSpan],
    relationship_attributes: dict[str, Any] | None = None,
    source_stance: str = "endorsed",
    attributed_to: str | None = None,
    stance_evidence_spans: list[EvidenceSpan] | None = None,
    notes: str | None = None,
) -> Assertion:
    from supply_chain_kg.knowledge_extraction.models import SourceStance

    return Assertion(
        assertion_id=assertion_id,
        document_id=document_id,
        subject_reference=subject,
        predicate=predicate,
        object_reference=obj,
        polarity=polarity,
        modality=modality,
        temporal_scope=temporal_scope,
        source_stance=SourceStance(source_stance),
        attributed_to=attributed_to,
        relationship_attributes=relationship_attributes,
        evidence_spans=evidence_spans,
        stance_evidence_spans=stance_evidence_spans or [],
        notes=notes,
    )


def bundle_from_parts(
    *,
    document_id: str,
    mentions: list[EntityMention],
    events: list[ExtractedIncident],
    assertions: list[Assertion],
    identities: list[MentionIdentityGold],
    event_identities: list[EventIdentityGold],
    eligibility: list[AssertionEligibilityGold],
    canonical_facts: list[CanonicalFactGold],
    scenarios: list[str],
    provenance_method: str = "scenario_authored",
    review_status: str = "programmatically_validated",
    negative_candidates: list[NegativeCandidateAssertion] | None = None,
    provenance_notes: str | None = None,
) -> DocumentEvaluationBundle:
    from supply_chain_kg.evaluation.document_corpus.annotations import AnnotationProvenance

    extraction = DocumentExtractionGold(
        document_id=document_id,
        mentions=mentions,
        events=events,
        assertions=assertions,
        provenance=AnnotationProvenance(
            authoring_method=provenance_method,  # type: ignore[arg-type]
            review_status=review_status,  # type: ignore[arg-type]
            notes=provenance_notes,
        ),
        scenarios=scenarios,
    )
    return DocumentEvaluationBundle(
        extraction=extraction,
        identities=identities,
        event_identities=event_identities,
        eligibility=eligibility,
        canonical_facts=canonical_facts,
        negative_candidates=negative_candidates or [],
    )


def identity(
    mention_id: str,
    entity_type: MentionEntityType,
    status: str,
    canonical_id: str | None = None,
    candidates: list[str] | None = None,
    underlying: str | None = None,
    notes: str | None = None,
) -> MentionIdentityGold:
    from supply_chain_kg.evaluation.document_corpus.annotations import IdentityStatus

    return MentionIdentityGold(
        mention_id=mention_id,
        entity_type=entity_type,
        identity_status=IdentityStatus(status),
        canonical_id=canonical_id,
        candidate_canonical_ids=candidates or [],
        underlying_identity=underlying,
        notes=notes,
    )


def eligibility(assertion_id: str, disposition: str, notes: str | None = None) -> AssertionEligibilityGold:
    from supply_chain_kg.evaluation.document_corpus.annotations import IntegrationDisposition

    return AssertionEligibilityGold(
        assertion_id=assertion_id,
        disposition=IntegrationDisposition(disposition),
        notes=notes,
    )


def event_identity(document_id: str, local_event_id: str, **kwargs: Any) -> EventIdentityGold:
    return EventIdentityGold(
        local_event_id=local_event_id,
        planned_canonical_incident_id=planned_canonical_incident_id(document_id, local_event_id),
        **kwargs,
    )
