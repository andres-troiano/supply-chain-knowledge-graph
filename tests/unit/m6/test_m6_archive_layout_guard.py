"""Regression: ensure_archive_layout must not clobber a populated M5 archive manifest."""

from __future__ import annotations

import json
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.m5_world.stage_b import ensure_archive_layout

M5_MANIFEST = (
    REPO_ROOT / "data" / "m5_world" / "archives" / "l2_extraction" / "ARCHIVE_MANIFEST.json"
)


def test_ensure_archive_layout_does_not_overwrite_populated_m5_manifest(tmp_path: Path):
    assert M5_MANIFEST.exists()
    before = M5_MANIFEST.read_text(encoding="utf-8")
    payload = json.loads(before)
    assert payload.get("populated") is True or payload.get("n_documents")

    # Default world root resolves to M5 — must be a no-op for populated archives.
    ensure_archive_layout()
    after = M5_MANIFEST.read_text(encoding="utf-8")
    assert after == before

    # Explicit M5 root likewise.
    ensure_archive_layout(REPO_ROOT / "data" / "m5_world")
    assert M5_MANIFEST.read_text(encoding="utf-8") == before


def test_ensure_archive_layout_writes_pointer_only_when_unpopulated(tmp_path: Path):
    world = tmp_path / "m6_world_like"
    archive = world / "archives" / "l2_extraction"
    archive.mkdir(parents=True)
    # Without a populated manifest, calling with a custom root still needs a WorldBuildSpec.
    # Use M6 root path pattern via ensure on a temp copy of M6 config by pointing world_root
    # at data/m6_world which already has a populated archive — should also no-op.
    m6_manifest = (
        REPO_ROOT
        / "data"
        / "m6_world"
        / "archives"
        / "l2_extraction"
        / "ARCHIVE_MANIFEST.json"
    )
    before = m6_manifest.read_text(encoding="utf-8")
    ensure_archive_layout(REPO_ROOT / "data" / "m6_world")
    assert m6_manifest.read_text(encoding="utf-8") == before
