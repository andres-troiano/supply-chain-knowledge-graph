"""Corpus integrity tests for frozen M3.1 artifacts."""

from __future__ import annotations

from supply_chain_kg.evaluation.document_corpus.dataset_io import (
    load_and_validate,
    produces_keys,
)
from supply_chain_kg.evaluation.document_corpus.statistics import corpus_statistics
from supply_chain_kg.evaluation.document_corpus.validation import (
    load_annotation_bundle,
    validate_corpus,
    validate_partition,
)
from supply_chain_kg.knowledge_extraction.corpus import (
    DOCUMENTS_ROOT,
    load_corpus_manifest,
    load_partition_documents,
    load_partition_manifest,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.models import content_hash_for_text
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.config import REPO_ROOT


def test_corpus_manifest_and_partitions_exist() -> None:
    manifest = load_corpus_manifest()
    assert set(manifest.partitions) == {"fixture", "development", "heldout_test"}
    assert len(manifest.partitions["fixture"].documents) >= 15
    assert len(manifest.partitions["development"].documents) >= 30
    assert len(manifest.partitions["heldout_test"].documents) >= 60


def test_document_content_hashes() -> None:
    for partition in ("fixture", "development", "heldout_test"):
        for doc in load_partition_documents(partition):
            assert doc.content_hash == content_hash_for_text(doc.text)


def test_partition_validation() -> None:
    for partition in ("fixture", "development", "heldout_test"):
        result = validate_partition(partition)
        assert result.ok, [e.message for e in result.errors]


def test_full_corpus_validation() -> None:
    result = validate_corpus()
    assert result.ok, [e.message for e in result.errors]


def test_partition_identity_separation() -> None:
    dev = load_and_validate(partition_root("development") / "base_graph")
    held = load_and_validate(partition_root("heldout_test") / "base_graph")
    assert all(s.id.startswith("M3D") for s in dev.suppliers)
    assert all(s.id.startswith("M3T") for s in held.suppliers)
    assert {s.id for s in dev.suppliers}.isdisjoint({s.id for s in held.suppliers})


def test_deterministic_corpus_loading() -> None:
    a = [d.document_id for d in load_partition_documents("fixture")]
    b = [d.document_id for d in load_partition_documents("fixture")]
    assert a == b


def test_base_and_final_graph_validity() -> None:
    for partition in ("fixture", "development", "heldout_test"):
        load_and_validate(partition_root(partition) / "base_graph")
        load_and_validate(partition_root(partition) / "expected_final_graph")


def test_novel_fact_separation_fixture() -> None:
    base = load_and_validate(partition_root("fixture") / "base_graph")
    final = load_and_validate(partition_root("fixture") / "expected_final_graph")
    assert produces_keys(final) - produces_keys(base)
    assert {i.id for i in final.incidents} - {i.id for i in base.incidents}


def test_m1_dataset_preserved() -> None:
    m1 = load_dataset(REPO_ROOT / "data" / "synthetic")
    fixture_base = load_and_validate(partition_root("fixture") / "base_graph")
    assert {s.id for s in m1.suppliers} == {s.id for s in fixture_base.suppliers}
    assert {f.id for f in m1.facilities} == {f.id for f in fixture_base.facilities}
    assert produces_keys(m1) == produces_keys(fixture_base)


def test_unknown_and_ambiguous_annotations_present() -> None:
    statuses = set()
    for path in (partition_root("fixture") / "annotations").glob("*.json"):
        bundle = load_annotation_bundle(path)
        for ident in bundle.identities:
            statuses.add(ident.identity_status.value)
    assert "no_match" in statuses
    assert "ambiguous" in statuses


def test_duplicate_documents_absent() -> None:
    hashes = []
    for partition in ("fixture", "development", "heldout_test"):
        for doc in load_partition_documents(partition):
            hashes.append(doc.content_hash)
    assert len(hashes) == len(set(hashes))


def test_statistics_match_artifact_counts() -> None:
    stats = corpus_statistics()
    assert stats["total_documents"] == sum(
        len(load_partition_manifest(p).documents)
        for p in ("fixture", "development", "heldout_test")
    )
    assert (DOCUMENTS_ROOT / "corpus_statistics.json").exists()
