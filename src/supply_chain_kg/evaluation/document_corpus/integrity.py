"""Deterministic corpus integrity hashing and freeze protection."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from supply_chain_kg.evaluation.document_corpus import (
    ANNOTATION_VERSION,
    BENCHMARK_AS_OF_DATE,
    CORPUS_VERSION,
)
from supply_chain_kg.knowledge_extraction.corpus import PARTITION_NAMES, partition_root


FREEZE_FILENAME = "FREEZE.json"
INTEGRITY_FILENAME = "integrity_manifest.json"


def canonical_json_bytes(payload: Any) -> bytes:
    """Deterministic JSON serialization for hashing."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_json_file(path: Path) -> str:
    """Hash after canonical re-serialization so formatting noise is ignored."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    return sha256_bytes(canonical_json_bytes(payload))


def hash_directory_csv_set(data_dir: Path) -> str:
    """Hash all CSV files in a dataset directory in sorted order."""
    parts: list[bytes] = []
    for path in sorted(data_dir.glob("*.csv")):
        parts.append(path.name.encode("utf-8"))
        parts.append(b"\0")
        parts.append(path.read_bytes())
        parts.append(b"\0")
    return sha256_bytes(b"".join(parts))


@dataclass
class ArtifactDigest:
    relative_path: str
    content_sha256: str
    kind: str


def collect_partition_digests(partition: str, *, root: Path | None = None) -> list[ArtifactDigest]:
    p_root = partition_root(partition, root)
    digests: list[ArtifactDigest] = []

    for path in sorted((p_root / "documents").glob("*.json")):
        digests.append(
            ArtifactDigest(
                relative_path=str(path.relative_to(p_root.parent)),
                content_sha256=sha256_json_file(path),
                kind="document",
            )
        )
    for path in sorted((p_root / "annotations").glob("*.json")):
        digests.append(
            ArtifactDigest(
                relative_path=str(path.relative_to(p_root.parent)),
                content_sha256=sha256_json_file(path),
                kind="annotation",
            )
        )
    for name, kind in [
        ("item_catalog.json", "item_catalog"),
        ("graph_bundle.json", "graph_bundle"),
        ("manifest.json", "partition_manifest"),
    ]:
        path = p_root / name
        if path.exists():
            digests.append(
                ArtifactDigest(
                    relative_path=str(path.relative_to(p_root.parent)),
                    content_sha256=sha256_json_file(path),
                    kind=kind,
                )
            )
    for graph_name, kind in [
        ("base_graph", "base_graph"),
        ("expected_final_graph", "expected_final_graph"),
    ]:
        graph_dir = p_root / graph_name
        if graph_dir.is_dir():
            digests.append(
                ArtifactDigest(
                    relative_path=str(graph_dir.relative_to(p_root.parent)),
                    content_sha256=hash_directory_csv_set(graph_dir),
                    kind=kind,
                )
            )
    return digests


def build_integrity_manifest(*, root: Path) -> dict[str, Any]:
    artifacts: list[dict[str, str]] = []
    for partition in PARTITION_NAMES:
        for digest in collect_partition_digests(partition, root=root):
            artifacts.append(
                {
                    "relative_path": digest.relative_path,
                    "content_sha256": digest.content_sha256,
                    "kind": digest.kind,
                    "partition": partition,
                }
            )
    corpus_manifest = root / "corpus_manifest.json"
    if corpus_manifest.exists():
        artifacts.append(
            {
                "relative_path": "corpus_manifest.json",
                "content_sha256": sha256_json_file(corpus_manifest),
                "kind": "corpus_manifest",
                "partition": "",
            }
        )
    artifacts_sorted = sorted(artifacts, key=lambda a: a["relative_path"])
    aggregate = sha256_bytes(
        canonical_json_bytes(
            [{"p": a["relative_path"], "h": a["content_sha256"]} for a in artifacts_sorted]
        )
    )
    return {
        "corpus_version": CORPUS_VERSION,
        "annotation_version": ANNOTATION_VERSION,
        "benchmark_as_of_date": BENCHMARK_AS_OF_DATE,
        "aggregate_sha256": aggregate,
        "artifacts": artifacts_sorted,
    }


def write_integrity_manifest(root: Path) -> dict[str, Any]:
    manifest = build_integrity_manifest(root=root)
    (root / INTEGRITY_FILENAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def verify_integrity_manifest(root: Path) -> list[str]:
    path = root / INTEGRITY_FILENAME
    if not path.exists():
        return [f"missing {INTEGRITY_FILENAME}"]
    expected = json.loads(path.read_text(encoding="utf-8"))
    actual = build_integrity_manifest(root=root)
    errors: list[str] = []
    if expected.get("aggregate_sha256") != actual["aggregate_sha256"]:
        errors.append("aggregate_sha256 mismatch")
    exp_map = {a["relative_path"]: a["content_sha256"] for a in expected.get("artifacts", [])}
    act_map = {a["relative_path"]: a["content_sha256"] for a in actual["artifacts"]}
    for key in sorted(set(exp_map) | set(act_map)):
        if key not in exp_map:
            errors.append(f"unexpected artifact: {key}")
        elif key not in act_map:
            errors.append(f"missing artifact: {key}")
        elif exp_map[key] != act_map[key]:
            errors.append(f"hash mismatch: {key}")
    return errors


def is_frozen(root: Path) -> bool:
    return (root / FREEZE_FILENAME).exists()


def read_freeze(root: Path) -> dict[str, Any] | None:
    path = root / FREEZE_FILENAME
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_freeze_marker(
    root: Path,
    *,
    integrity_aggregate: str,
    notes: str | None = None,
) -> dict[str, Any]:
    payload = {
        "frozen": True,
        "corpus_version": CORPUS_VERSION,
        "annotation_version": ANNOTATION_VERSION,
        "benchmark_as_of_date": BENCHMARK_AS_OF_DATE,
        "integrity_aggregate_sha256": integrity_aggregate,
        "notes": notes
        or (
            "Held-out partition is frozen for M3.2/M3.3 development. "
            "Do not inspect individual held-out documents for prompt/rule tuning. "
            "This is procedural experimental isolation, not access-control security."
        ),
    }
    (root / FREEZE_FILENAME).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


class FrozenCorpusError(RuntimeError):
    """Raised when a build would overwrite a frozen corpus."""


def assert_writable_for_build(root: Path, *, allow_replace_frozen: bool = False) -> None:
    if is_frozen(root) and not allow_replace_frozen:
        raise FrozenCorpusError(
            f"Refusing to overwrite frozen corpus at {root}. "
            "Build into a separate directory, or pass an explicit replace flag "
            "that preserves the previous version first."
        )
