"""Load document corpora without exposing evaluation-only gold labels."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.knowledge_extraction.models import Document, DocumentType

DOCUMENTS_ROOT = REPO_ROOT / "data" / "documents"
PARTITION_NAMES = ("fixture", "development", "heldout_test")


class DocumentManifestEntry(BaseModel):
    document_id: str
    relative_path: str
    document_type: DocumentType
    content_hash: str
    scenarios: list[str] = Field(default_factory=list)


class PartitionManifest(BaseModel):
    partition: str
    corpus_version: str
    generation_seed: int | None = None
    benchmark_as_of_date: str
    base_dataset_version: str
    annotation_version: str
    documents: list[DocumentManifestEntry]
    notes: str | None = None


class CorpusManifest(BaseModel):
    corpus_version: str
    partitions: dict[str, PartitionManifest]


def partition_root(partition: str, root: Path | None = None) -> Path:
    if partition not in PARTITION_NAMES:
        raise ValueError(f"unknown partition: {partition}")
    base = root or DOCUMENTS_ROOT
    return base / partition


def load_document(path: Path) -> Document:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Document.model_validate(data)


def load_partition_documents(
    partition: str,
    *,
    root: Path | None = None,
) -> list[Document]:
    """Load source documents for a partition (no gold annotations)."""
    p_root = partition_root(partition, root)
    docs_dir = p_root / "documents"
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"missing documents directory: {docs_dir}")
    documents: list[Document] = []
    for path in sorted(docs_dir.glob("*.json")):
        documents.append(load_document(path))
    return documents


def load_partition_manifest(
    partition: str,
    *,
    root: Path | None = None,
) -> PartitionManifest:
    path = partition_root(partition, root) / "manifest.json"
    return PartitionManifest.model_validate_json(path.read_text(encoding="utf-8"))


def load_corpus_manifest(*, root: Path | None = None) -> CorpusManifest:
    base = root or DOCUMENTS_ROOT
    path = base / "corpus_manifest.json"
    return CorpusManifest.model_validate_json(path.read_text(encoding="utf-8"))


def document_input_view(document: Document) -> dict:
    """Extraction-facing view: no partition, gold, or eligibility metadata."""
    return {
        "document_id": document.document_id,
        "document_type": document.document_type.value,
        "title": document.title,
        "publication_date": document.publication_date.isoformat(),
        "source_name": document.source_name,
        "language": document.language,
        "text": document.text,
        "content_hash": document.content_hash,
    }
