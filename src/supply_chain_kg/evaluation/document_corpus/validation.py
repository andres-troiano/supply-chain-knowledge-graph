"""Corpus integrity validation for M3.1 document partitions."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from supply_chain_kg.evaluation.document_corpus.annotations import (
    DocumentEvaluationBundle,
    ItemAliasCatalog,
    PartitionGraphBundle,
)
from supply_chain_kg.evaluation.document_corpus.dataset_io import (
    assert_required_csv_layout,
    incident_keys,
    load_and_validate,
    produces_keys,
)
from supply_chain_kg.knowledge_extraction.corpus import (
    PARTITION_NAMES,
    load_document,
    load_partition_manifest,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.evidence import validate_evidence_against_text
from supply_chain_kg.knowledge_extraction.models import content_hash_for_text
from supply_chain_kg.models import Dataset


@dataclass
class CorpusIssue:
    code: str
    message: str
    partition: str | None = None
    document_id: str | None = None


@dataclass
class CorpusValidationResult:
    errors: list[CorpusIssue] = field(default_factory=list)
    warnings: list[CorpusIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_invalid(self) -> None:
        if self.errors:
            details = "\n".join(
                f"- [{issue.code}] {issue.message}" for issue in self.errors
            )
            raise ValueError(f"Corpus validation failed:\n{details}")


def load_annotation_bundle(path: Path) -> DocumentEvaluationBundle:
    return DocumentEvaluationBundle.model_validate_json(path.read_text(encoding="utf-8"))


def validate_partition(partition: str, *, root: Path | None = None) -> CorpusValidationResult:
    result = CorpusValidationResult()
    p_root = partition_root(partition, root)
    if not p_root.is_dir():
        result.errors.append(
            CorpusIssue("missing_partition", f"missing partition directory: {p_root}", partition)
        )
        return result

    try:
        manifest = load_partition_manifest(partition, root=root)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(
            CorpusIssue("manifest_invalid", f"cannot load manifest: {exc}", partition)
        )
        return result

    docs_dir = p_root / "documents"
    ann_dir = p_root / "annotations"
    base_dir = p_root / "base_graph"
    final_dir = p_root / "expected_final_graph"

    documents = {}
    for path in sorted(docs_dir.glob("*.json")):
        try:
            doc = load_document(path)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                CorpusIssue("document_invalid", str(exc), partition, path.stem)
            )
            continue
        documents[doc.document_id] = doc
        if doc.content_hash != content_hash_for_text(doc.text):
            result.errors.append(
                CorpusIssue(
                    "content_hash_mismatch",
                    f"hash mismatch for {doc.document_id}",
                    partition,
                    doc.document_id,
                )
            )

    manifest_ids = {e.document_id for e in manifest.documents}
    if manifest_ids != set(documents):
        result.errors.append(
            CorpusIssue(
                "manifest_document_mismatch",
                f"manifest ids {sorted(manifest_ids)} vs files {sorted(documents)}",
                partition,
            )
        )

    for entry in manifest.documents:
        doc = documents.get(entry.document_id)
        if doc is None:
            continue
        if entry.content_hash != doc.content_hash:
            result.errors.append(
                CorpusIssue(
                    "manifest_hash_mismatch",
                    f"manifest hash mismatch for {entry.document_id}",
                    partition,
                    entry.document_id,
                )
            )

    bundles: dict[str, DocumentEvaluationBundle] = {}
    for path in sorted(ann_dir.glob("*.json")):
        try:
            bundle = load_annotation_bundle(path)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                CorpusIssue("annotation_invalid", str(exc), partition, path.stem)
            )
            continue
        bundles[bundle.extraction.document_id] = bundle

    if set(bundles) != set(documents):
        result.errors.append(
            CorpusIssue(
                "annotation_document_mismatch",
                "annotation set does not match document set",
                partition,
            )
        )

    for doc_id, bundle in bundles.items():
        doc = documents.get(doc_id)
        if doc is None:
            continue
        _validate_bundle_evidence(result, partition, doc, bundle)

    # Graphs
    try:
        assert_required_csv_layout(base_dir)
        base = load_and_validate(base_dir)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(
            CorpusIssue("base_graph_invalid", str(exc), partition)
        )
        base = None
    try:
        assert_required_csv_layout(final_dir)
        final = load_and_validate(final_dir)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(
            CorpusIssue("final_graph_invalid", str(exc), partition)
        )
        final = None

    if base is not None and final is not None:
        _validate_novelty(result, partition, base, final, bundles)

    # Item catalog
    catalog_path = p_root / "item_catalog.json"
    if catalog_path.exists():
        try:
            ItemAliasCatalog.model_validate_json(catalog_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                CorpusIssue("item_catalog_invalid", str(exc), partition)
            )
    else:
        result.errors.append(
            CorpusIssue("missing_item_catalog", "item_catalog.json missing", partition)
        )

    graph_meta_path = p_root / "graph_bundle.json"
    if graph_meta_path.exists():
        try:
            PartitionGraphBundle.model_validate_json(
                graph_meta_path.read_text(encoding="utf-8")
            )
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                CorpusIssue("graph_bundle_invalid", str(exc), partition)
            )

    # Exact duplicate document texts within partition
    by_hash: dict[str, list[str]] = defaultdict(list)
    for doc in documents.values():
        by_hash[doc.content_hash or ""].append(doc.document_id)
    for digest, ids in by_hash.items():
        if digest and len(ids) > 1:
            result.errors.append(
                CorpusIssue(
                    "duplicate_document_text",
                    f"identical content_hash shared by {ids}",
                    partition,
                )
            )

    return result


def _validate_bundle_evidence(
    result: CorpusValidationResult,
    partition: str,
    doc,
    bundle: DocumentEvaluationBundle,
) -> None:
    text = doc.text
    for mention in bundle.extraction.mentions:
        for span in mention.evidence_spans:
            for issue in validate_evidence_against_text(text, span):
                result.errors.append(
                    CorpusIssue(
                        f"mention_evidence_{issue.code}",
                        f"{mention.mention_id}: {issue.message}",
                        partition,
                        doc.document_id,
                    )
                )
    for event in bundle.extraction.events:
        for span in event.evidence:
            for issue in validate_evidence_against_text(text, span):
                result.errors.append(
                    CorpusIssue(
                        f"event_evidence_{issue.code}",
                        f"{event.local_event_id}: {issue.message}",
                        partition,
                        doc.document_id,
                    )
                )
    for assertion in bundle.extraction.assertions:
        for span in assertion.evidence_spans:
            for issue in validate_evidence_against_text(text, span):
                result.errors.append(
                    CorpusIssue(
                        f"assertion_evidence_{issue.code}",
                        f"{assertion.assertion_id}: {issue.message}",
                        partition,
                        doc.document_id,
                    )
                )


def _validate_novelty(
    result: CorpusValidationResult,
    partition: str,
    base: Dataset,
    final: Dataset,
    bundles: dict[str, DocumentEvaluationBundle],
) -> None:
    base_prod = produces_keys(base)
    final_prod = produces_keys(final)
    base_inc = incident_keys(base)
    final_inc = incident_keys(final)

    novel_prod = final_prod - base_prod
    novel_inc = final_inc - base_inc
    if not novel_prod and not novel_inc:
        result.warnings.append(
            CorpusIssue(
                "no_novel_facts",
                "expected final graph has no novel produces/incidents vs base",
                partition,
            )
        )

    for doc_id, bundle in bundles.items():
        for fact in bundle.canonical_facts:
            if not fact.is_novel:
                continue
            if fact.predicate.value == "PRODUCES":
                key = (fact.subject_canonical_id, fact.object_canonical_id)
                if key in base_prod:
                    result.errors.append(
                        CorpusIssue(
                            "novel_fact_already_in_base",
                            f"{fact.fact_id} PRODUCES {key} already in base graph",
                            partition,
                            doc_id,
                        )
                    )
                if key not in final_prod:
                    result.errors.append(
                        CorpusIssue(
                            "novel_fact_missing_from_final",
                            f"{fact.fact_id} PRODUCES {key} missing from expected final",
                            partition,
                            doc_id,
                        )
                    )
            if fact.predicate.value == "AFFECTS":
                # Incident node must be novel when fact is novel
                if fact.subject_canonical_id in base_inc:
                    result.errors.append(
                        CorpusIssue(
                            "novel_incident_already_in_base",
                            f"{fact.fact_id} incident {fact.subject_canonical_id} in base",
                            partition,
                            doc_id,
                        )
                    )


def validate_corpus(*, root: Path | None = None) -> CorpusValidationResult:
    result = CorpusValidationResult()
    partition_id_prefixes: dict[str, set[str]] = {}
    all_hashes: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for partition in PARTITION_NAMES:
        part_result = validate_partition(partition, root=root)
        result.errors.extend(part_result.errors)
        result.warnings.extend(part_result.warnings)
        p_root = partition_root(partition, root)
        docs_dir = p_root / "documents"
        if docs_dir.is_dir():
            prefixes: set[str] = set()
            for path in docs_dir.glob("*.json"):
                doc = json.loads(path.read_text(encoding="utf-8"))
                doc_id = doc.get("document_id", "")
                prefixes.add(doc_id.split("-")[0] if "-" in doc_id else doc_id)
                digest = doc.get("content_hash")
                if digest:
                    all_hashes[digest].append((partition, doc_id))
            partition_id_prefixes[partition] = prefixes

    # Cross-partition exact duplicates
    for digest, locs in all_hashes.items():
        parts = {p for p, _ in locs}
        if len(parts) > 1:
            result.errors.append(
                CorpusIssue(
                    "cross_partition_duplicate_text",
                    f"identical text across partitions: {locs}",
                )
            )

    # Canonical identity namespace separation for generated partitions
    for partition in ("development", "heldout_test"):
        base_dir = partition_root(partition, root) / "base_graph"
        if not base_dir.exists():
            continue
        try:
            base = load_and_validate(base_dir)
        except Exception:
            continue
        ids = [s.id for s in base.suppliers] + [f.id for f in base.facilities]
        if partition == "development" and ids and not all(
            i.startswith("M3D") for i in ids
        ):
            result.warnings.append(
                CorpusIssue(
                    "dev_id_prefix",
                    "development canonical ids are expected to use M3D prefix",
                    partition,
                )
            )
        if partition == "heldout_test" and ids and not all(
            i.startswith("M3T") for i in ids
        ):
            result.warnings.append(
                CorpusIssue(
                    "test_id_prefix",
                    "held-out canonical ids are expected to use M3T prefix",
                    partition,
                )
            )

    # Fixture should preserve M1-style ids
    fixture_base = partition_root("fixture", root) / "base_graph"
    if fixture_base.exists():
        try:
            base = load_and_validate(fixture_base)
            if not any(s.id.startswith("SUP-") for s in base.suppliers):
                result.warnings.append(
                    CorpusIssue(
                        "fixture_m1_ids",
                        "fixture base graph does not appear to reuse M1 SUP- ids",
                        "fixture",
                    )
                )
        except Exception:
            pass

    _ = Counter  # kept for potential extensions / clarity
    return result
