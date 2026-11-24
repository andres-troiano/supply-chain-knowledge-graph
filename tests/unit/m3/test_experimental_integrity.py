"""Experimental integrity guards for M3.2 extraction."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from supply_chain_kg.evaluation.document_corpus.integrity import verify_integrity_manifest
from supply_chain_kg.evaluation.extraction.benchmark import _refuse_heldout
from supply_chain_kg.knowledge_extraction.cache import cache_key_material
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, document_input_view
from supply_chain_kg.knowledge_extraction.models import Document, DocumentType
from supply_chain_kg.knowledge_extraction.provider_schema import provider_schema_hash
from supply_chain_kg.knowledge_extraction.prompts.catalog import prompt_material_hash
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT


def test_heldout_run_refused_without_flag() -> None:
    with pytest.raises(SystemExit):
        _refuse_heldout("heldout_test", allow_heldout_eval=False)


def test_heldout_allowed_with_flag() -> None:
    _refuse_heldout("heldout_test", allow_heldout_eval=True)


def test_rules_extractor_does_not_import_evaluation_annotations() -> None:
    from supply_chain_kg.knowledge_extraction.extractors import rules as rules_mod

    source = Path(rules_mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_fragment = "evaluation.document_corpus.annotations"
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and forbidden_fragment in node.module:
            raise AssertionError(f"rules importer references {node.module}")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if forbidden_fragment in alias.name:
                    raise AssertionError(f"rules imports {alias.name}")


def test_cache_key_sensitive_to_document_prompt_model() -> None:
    from datetime import date

    doc_a = Document(
        document_id="C1",
        document_type=DocumentType.INCIDENT_REPORT,
        title="A",
        publication_date=date(2026, 1, 1),
        source_name="s",
        text="Document A text.",
    )
    doc_b = doc_a.model_copy(update={"text": "Document B text."})
    meta_a = document_input_view(doc_a)
    meta_b = document_input_view(doc_b)
    base = dict(
        document_metadata={k: meta_a[k] for k in meta_a if k != "content_hash"},
        model=DEFAULT_MODEL_SNAPSHOT,
        prompt_hash=prompt_material_hash("L1-zero-shot-v1"),
        demos_hash=None,
        schema_hash=provider_schema_hash(),
        inference_config={"reasoning_effort": "none", "max_output_tokens": 4096},
        provider_config={
            "api": "responses.parse",
            "schema_version": "m3.2-provider-schema-1.0.0",
            "structured_output": True,
        },
        sample_id="0",
    )
    key_a = cache_key_material(
        document_text=doc_a.text,
        document_metadata={
            k: meta_a[k]
            for k in (
                "document_id",
                "document_type",
                "title",
                "publication_date",
                "source_name",
                "language",
                "content_hash",
            )
        },
        model=DEFAULT_MODEL_SNAPSHOT,
        prompt_hash=base["prompt_hash"],
        demos_hash=None,
        schema_hash=base["schema_hash"],
        inference_config=base["inference_config"],
        provider_config=base["provider_config"],
        sample_id="0",
    )
    key_b = cache_key_material(
        document_text=doc_b.text,
        document_metadata={
            k: meta_b[k]
            for k in (
                "document_id",
                "document_type",
                "title",
                "publication_date",
                "source_name",
                "language",
                "content_hash",
            )
        },
        model=DEFAULT_MODEL_SNAPSHOT,
        prompt_hash=base["prompt_hash"],
        demos_hash=None,
        schema_hash=base["schema_hash"],
        inference_config=base["inference_config"],
        provider_config=base["provider_config"],
        sample_id="0",
    )
    assert key_a != key_b

    key_other_model = cache_key_material(
        document_text=doc_a.text,
        document_metadata={
            k: meta_a[k]
            for k in (
                "document_id",
                "document_type",
                "title",
                "publication_date",
                "source_name",
                "language",
                "content_hash",
            )
        },
        model="other-model",
        prompt_hash=base["prompt_hash"],
        demos_hash=None,
        schema_hash=base["schema_hash"],
        inference_config=base["inference_config"],
        provider_config=base["provider_config"],
        sample_id="0",
    )
    assert key_a != key_other_model

    key_other_prompt = cache_key_material(
        document_text=doc_a.text,
        document_metadata={
            k: meta_a[k]
            for k in (
                "document_id",
                "document_type",
                "title",
                "publication_date",
                "source_name",
                "language",
                "content_hash",
            )
        },
        model=DEFAULT_MODEL_SNAPSHOT,
        prompt_hash="different-prompt-hash",
        demos_hash=None,
        schema_hash=base["schema_hash"],
        inference_config=base["inference_config"],
        provider_config=base["provider_config"],
        sample_id="0",
    )
    assert key_a != key_other_prompt


def test_corpus_integrity_manifest_verifies() -> None:
    errors = verify_integrity_manifest(DOCUMENTS_ROOT)
    assert errors == [], errors