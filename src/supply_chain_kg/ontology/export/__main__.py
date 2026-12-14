"""CLI for read-only RDF export of an accepted canonical snapshot."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT, Settings
from supply_chain_kg.database import neo4j_session
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.ontology.export.extract import extract_canonical_snapshot
from supply_chain_kg.ontology.export.pipeline import (
    assert_reload_equivalent,
    export_snapshot,
    write_export_artifacts,
)
from supply_chain_kg.ontology.export.snapshot import snapshot_from_dataset
from supply_chain_kg.safety import parse_bolt_uri

WORLD_DEFAULTS = {
    "m1": {
        "world_id": "m1",
        "dataset_dir": REPO_ROOT / "data" / "synthetic",
        "source_description": "M1 synthetic canonical graph",
        "construction_policy_version": None,
    },
    "m5-development": {
        "world_id": "m5-development",
        "dataset_dir": REPO_ROOT / "data" / "m5_world" / "development" / "combined_graph",
        "source_description": "M5 development combined accepted graph",
        "construction_policy_version": "m4.1-promotion-1.0.0",
    },
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m supply_chain_kg.ontology.export",
        description="Read-only RDF export of accepted canonical knowledge",
    )
    parser.add_argument("--world", required=True, choices=sorted(WORLD_DEFAULTS))
    parser.add_argument("--uri", required=True, help="Explicit Bolt URI of the source graph")
    parser.add_argument("--user", default="neo4j")
    parser.add_argument("--password", required=True)
    parser.add_argument("--database", default="neo4j")
    parser.add_argument("--snapshot-id", default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument(
        "--allow-development-read",
        action="store_true",
        help="Permit a read-only export from the development port 7687",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    target = parse_bolt_uri(args.uri)
    if target.port == 7687 and not args.allow_development_read:
        print(
            "error: refusing implicit development-database export; "
            "pass --allow-development-read for an explicit read-only export",
            file=sys.stderr,
        )
        return 2

    world = WORLD_DEFAULTS[args.world]
    snapshot_id = args.snapshot_id or f"{world['world_id']}-live"
    settings = Settings(
        neo4j_uri=args.uri,
        neo4j_user=args.user,
        neo4j_password=args.password,
        neo4j_database=args.database,
    )
    reference = snapshot_from_dataset(
        load_dataset(world["dataset_dir"]),
        world_id=world["world_id"],
        snapshot_id=snapshot_id,
        source_description=f"independent structured reference for {args.world}",
    )
    try:
        with neo4j_session(settings) as session:
            snapshot = extract_canonical_snapshot(
                session,
                world_id=world["world_id"],
                snapshot_id=snapshot_id,
                source_description=world["source_description"],
            )
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1

    snapshot.construction_policy_version = world["construction_policy_version"]
    result = export_snapshot(
        snapshot,
        run_smoke=args.smoke,
        reference_snapshot=reference,
    )
    try:
        assert_reload_equivalent(result.accepted_graph)
        result.fidelity["serialization_reload_equivalent"] = True
    except Exception as exc:  # noqa: BLE001
        result.success = False
        result.fidelity["serialization_reload_equivalent"] = False
        result.fidelity["discrepancies"] = list(result.fidelity["discrepancies"]) + [str(exc)]

    write_turtle = args.world == "m1"
    paths = write_export_artifacts(
        result,
        args.out,
        write_turtle=write_turtle,
        write_trig=False,
    )
    summary = {
        "success": result.success,
        "world": args.world,
        "uri": args.uri,
        "snapshot_id": snapshot.snapshot_id,
        "content_digest": result.manifest["content_digest"],
        "paths": paths,
        "fidelity_exact": result.fidelity["exact_set_equality"],
        "smoke_status": None if result.smoke is None else result.smoke["status"],
    }
    print(json.dumps(summary, indent=2))
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
