"""Build the M6.0 independent evaluation dataset (Stage A, offline).

Usage:
    uv run --locked python -m supply_chain_kg.evaluation.m6_world.build [--root PATH]

No paid LLM or embedding calls. Does not modify the frozen M5 world.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from supply_chain_kg.evaluation.m5_world.build import (
    build_m5_world,
    check_historical_integrity,
    verify_reproducibility,
)
from supply_chain_kg.evaluation.m6_world.config import M6_WORLD_SPEC, default_m6_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build M6.0 Stage A evaluation dataset")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--verify-repro", action="store_true")
    args = parser.parse_args(argv)
    root = (args.root or default_m6_root()).resolve()
    if root.name == "m5_world":
        raise SystemExit(
            f"Refusing to build M6 world into M5 path {root}. Use data/m6_world."
        )

    freeze_path = root / "FREEZE.json"
    if freeze_path.exists() and not args.force:
        summary = {
            "ok": True,
            "root": str(root),
            "skipped_rebuild": True,
            "reason": "already_frozen_use_force_to_rebuild",
            "aggregate_sha256": json.loads(freeze_path.read_text(encoding="utf-8")).get(
                "aggregate_sha256"
            ),
        }
    else:
        summary = build_m5_world(root=root, force=args.force, spec=M6_WORLD_SPEC)
    print(json.dumps(summary, indent=2))
    hist = check_historical_integrity()
    print(json.dumps({"historical_integrity": hist}, indent=2))
    if args.verify_repro:
        if not freeze_path.exists():
            print(json.dumps({"reproducibility": {"ok": False, "reason": "missing_freeze"}}))
            return 1
        repro = verify_reproducibility(root=root, spec=M6_WORLD_SPEC)
        print(json.dumps({"reproducibility": repro}, indent=2))
        if not repro.get("document_hashes_match") or not repro.get("coverage_match"):
            return 1
        if repro.get("identity_mappings_match") is False:
            return 1
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
