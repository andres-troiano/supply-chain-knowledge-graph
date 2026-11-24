"""Build and freeze the M3.1 document corpus artifacts."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.document_corpus import (
    CORPUS_VERSION,
    SNAPSHOT_RELATIVE_PATH,
    SUPERSEDED_CORPUS_VERSION,
)
from supply_chain_kg.evaluation.document_corpus.build_fixture import build_fixture_partition
from supply_chain_kg.evaluation.document_corpus.build_generated import build_generated_partition
from supply_chain_kg.evaluation.document_corpus.integrity import (
    FrozenCorpusError,
    assert_writable_for_build,
    is_frozen,
    write_freeze_marker,
    write_integrity_manifest,
)
from supply_chain_kg.evaluation.document_corpus.statistics import write_statistics_report
from supply_chain_kg.evaluation.document_corpus.validation import validate_corpus
from supply_chain_kg.knowledge_extraction.corpus import (
    CorpusManifest,
    DOCUMENTS_ROOT,
    load_partition_manifest,
)


def build_all(
    *,
    root: Path | None = None,
    validate: bool = True,
    allow_replace_frozen: bool = False,
    freeze: bool = True,
) -> dict:
    root = root or DOCUMENTS_ROOT
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)

    assert_writable_for_build(root, allow_replace_frozen=allow_replace_frozen)

    # If replacing a frozen corpus, preserve a dated backup first.
    if allow_replace_frozen and is_frozen(root):
        backup = (
            REPO_ROOT
            / "data"
            / "documents_snapshots"
            / f"replaced-{CORPUS_VERSION}-backup"
        )
        if backup.exists():
            shutil.rmtree(backup)
        shutil.copytree(root, backup)

    fixture_dir = build_fixture_partition(root / "fixture")
    dev_dir = build_generated_partition(
        partition="development",
        seed=3101,
        prefix="M3D",
        n_documents=36,
        root=root / "development",
    )
    held_dir = build_generated_partition(
        partition="heldout_test",
        seed=3202,
        prefix="M3T",
        n_documents=72,
        root=root / "heldout_test",
    )

    manifests = {
        "fixture": load_partition_manifest("fixture", root=root),
        "development": load_partition_manifest("development", root=root),
        "heldout_test": load_partition_manifest("heldout_test", root=root),
    }
    corpus_manifest = CorpusManifest(corpus_version=CORPUS_VERSION, partitions=manifests)
    (root / "corpus_manifest.json").write_text(
        corpus_manifest.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )

    stats = write_statistics_report(root / "corpus_statistics.json", root=root)
    integrity = write_integrity_manifest(root)

    result = {
        "corpus_version": CORPUS_VERSION,
        "superseded_corpus_version": SUPERSEDED_CORPUS_VERSION,
        "original_snapshot": SNAPSHOT_RELATIVE_PATH,
        "roots": {
            "fixture": str(fixture_dir),
            "development": str(dev_dir),
            "heldout_test": str(held_dir),
        },
        "document_counts": {name: len(m.documents) for name, m in manifests.items()},
        "statistics_path": str(root / "corpus_statistics.json"),
        "integrity_aggregate_sha256": integrity["aggregate_sha256"],
    }

    if validate:
        validation = validate_corpus(root=root)
        result["validation_ok"] = validation.ok
        result["validation_errors"] = [
            {"code": e.code, "message": e.message, "partition": e.partition}
            for e in validation.errors
        ]
        result["validation_warnings"] = [
            {"code": w.code, "message": w.message, "partition": w.partition}
            for w in validation.warnings
        ]
        if not validation.ok:
            raise ValueError(
                "corpus validation failed:\n"
                + "\n".join(f"- [{e.code}] {e.message}" for e in validation.errors)
            )

    if freeze:
        freeze_payload = write_freeze_marker(
            root,
            integrity_aggregate=integrity["aggregate_sha256"],
        )
        result["frozen"] = True
        result["freeze"] = freeze_payload
    else:
        result["frozen"] = False

    result["total_documents"] = stats["total_documents"]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build M3.1 document corpus")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Output documents root (default: data/documents)",
    )
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Build without raising on validation errors",
    )
    parser.add_argument(
        "--no-freeze",
        action="store_true",
        help="Do not write FREEZE.json after a successful build",
    )
    parser.add_argument(
        "--allow-replace-frozen",
        action="store_true",
        help=(
            "Explicitly allow replacing an existing frozen corpus. "
            "A backup copy is written under data/documents_snapshots/ first."
        ),
    )
    args = parser.parse_args(argv)
    try:
        payload = build_all(
            root=args.root,
            validate=not args.skip_validate,
            allow_replace_frozen=args.allow_replace_frozen,
            freeze=not args.no_freeze,
        )
    except FrozenCorpusError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
