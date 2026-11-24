"""Corpus statistics computed from stored artifacts (not hardcoded tables)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.document_corpus.annotations import (
    DocumentEvaluationBundle,
    IdentityStatus,
    IntegrationDisposition,
)
from supply_chain_kg.evaluation.document_corpus.dataset_io import dataset_counts, load_and_validate
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.knowledge_extraction.corpus import (
    PARTITION_NAMES,
    load_partition_documents,
    load_partition_manifest,
    partition_root,
)


def partition_statistics(partition: str, *, root: Path | None = None) -> dict[str, Any]:
    docs = load_partition_documents(partition, root=root)
    manifest = load_partition_manifest(partition, root=root)
    p_root = partition_root(partition, root)
    bundles: list[DocumentEvaluationBundle] = []
    for path in sorted((p_root / "annotations").glob("*.json")):
        bundles.append(load_annotation_bundle(path))

    lengths = [len(d.text) for d in docs]
    by_family = Counter(d.document_type.value for d in docs)
    mention_types = Counter()
    identity_status = Counter()
    predicates = Counter()
    polarity = Counter()
    modality = Counter()
    temporal = Counter()
    stance = Counter()
    dispositions = Counter()
    scenarios = Counter()
    n_events = 0
    n_assertions = 0
    n_multi_span = 0
    n_multi_event_docs = 0
    n_multi_assertion_docs = 0
    n_empty_assertion_docs = 0
    n_missing_attr = 0
    n_ownership_conflict = 0
    n_novel = 0
    n_corroboration = 0
    n_non_materializable = 0

    corroboration_set = {
        IntegrationDisposition.ELIGIBLE_CORROBORATION,
        IntegrationDisposition.ELIGIBLE_RELATIONSHIP_CORROBORATION,
        IntegrationDisposition.ELIGIBLE_ATTRIBUTE_CORROBORATION,
    }
    eligible_set = {IntegrationDisposition.ELIGIBLE_NOVEL_FACT} | corroboration_set

    for bundle in bundles:
        if not bundle.extraction.assertions:
            n_empty_assertion_docs += 1
        if len(bundle.extraction.assertions) > 1:
            n_multi_assertion_docs += 1
        if len(bundle.extraction.events) > 1:
            n_multi_event_docs += 1
        n_events += len(bundle.extraction.events)
        n_assertions += len(bundle.extraction.assertions)
        for mention in bundle.extraction.mentions:
            mention_types[mention.entity_type.value] += 1
        for ident in bundle.identities:
            identity_status[ident.identity_status.value] += 1
        for assertion in bundle.extraction.assertions:
            predicates[assertion.predicate.value] += 1
            polarity[assertion.polarity.value] += 1
            modality[assertion.modality.value] += 1
            temporal[assertion.temporal_scope.value] += 1
            stance[assertion.source_stance.value] += 1
            if len(assertion.evidence_spans) > 1:
                n_multi_span += 1
        for elig in bundle.eligibility:
            dispositions[elig.disposition.value] += 1
            if elig.disposition == IntegrationDisposition.MISSING_REQUIRED_ATTRIBUTE:
                n_missing_attr += 1
            if elig.disposition == IntegrationDisposition.CONFLICTING_WITH_AUTHORITATIVE_SOURCE:
                n_ownership_conflict += 1
            if elig.disposition == IntegrationDisposition.ELIGIBLE_NOVEL_FACT:
                n_novel += 1
            elif elig.disposition in corroboration_set:
                n_corroboration += 1
            elif elig.disposition not in eligible_set:
                n_non_materializable += 1
        for scenario in bundle.extraction.scenarios:
            scenarios[scenario] += 1

    base = load_and_validate(p_root / "base_graph")
    final = load_and_validate(p_root / "expected_final_graph")

    return {
        "partition": partition,
        "corpus_version": manifest.corpus_version,
        "benchmark_as_of_date": manifest.benchmark_as_of_date,
        "document_count": len(docs),
        "documents_by_family": dict(by_family),
        "document_length": {
            "min": min(lengths) if lengths else 0,
            "max": max(lengths) if lengths else 0,
            "mean": (sum(lengths) / len(lengths)) if lengths else 0.0,
            "median": sorted(lengths)[len(lengths) // 2] if lengths else 0,
        },
        "mention_counts_by_type": dict(mention_types),
        "identity_status_counts": dict(identity_status),
        "incident_event_count": n_events,
        "assertion_count": n_assertions,
        "assertions_by_predicate": dict(predicates),
        "polarity_distribution": dict(polarity),
        "modality_distribution": dict(modality),
        "temporal_scope_distribution": dict(temporal),
        "source_stance_distribution": dict(stance),
        "multi_span_assertion_count": n_multi_span,
        "multi_assertion_document_count": n_multi_assertion_docs,
        "multi_event_document_count": n_multi_event_docs,
        "documents_without_in_scope_assertions": n_empty_assertion_docs,
        "missing_required_attribute_assertions": n_missing_attr,
        "ownership_contradiction_assertions": n_ownership_conflict,
        "eligible_novel_fact_assertions": n_novel,
        "corroborating_assertions": n_corroboration,
        "non_materializable_assertions": n_non_materializable,
        "disposition_distribution": dict(dispositions),
        "scenario_coverage": dict(scenarios),
        "scenario_count_unique": len(scenarios),
        "base_graph_counts": dataset_counts(base),
        "final_graph_counts": dataset_counts(final),
        "manifest_document_count": len(manifest.documents),
    }


def corpus_statistics(*, root: Path | None = None) -> dict[str, Any]:
    partitions = {
        name: partition_statistics(name, root=root) for name in PARTITION_NAMES
    }
    all_scenarios: set[str] = set()
    for stats in partitions.values():
        all_scenarios.update(stats["scenario_coverage"].keys())
    return {
        "partitions": partitions,
        "total_documents": sum(p["document_count"] for p in partitions.values()),
        "scenarios_covered_anywhere": sorted(all_scenarios),
        "scenarios_covered_count": len(all_scenarios),
    }


def write_statistics_report(path: Path, *, root: Path | None = None) -> dict[str, Any]:
    stats = corpus_statistics(root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return stats
