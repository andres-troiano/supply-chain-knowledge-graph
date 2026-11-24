"""M3.4 end-to-end evaluation CLI.

Paid extraction and held-out execution are separately gated.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.e2e.protocol import (
    assert_paid_allowed,
    assert_partition_allowed,
    effective_authorization,
    load_protocol,
    protocol_hash,
    verify_frozen_configs,
)
from supply_chain_kg.evaluation.e2e.runner import estimate_heldout_cost, run_primary_benchmark
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT


def _print(payload: Any) -> None:
    print(json.dumps(payload, indent=2, default=str))


def cmd_verify_protocol(_args: argparse.Namespace) -> int:
    proto = load_protocol()
    errors = verify_frozen_configs(proto)
    auth = effective_authorization(proto)
    _print(
        {
            "ok": not errors,
            "protocol_sha256": protocol_hash(),
            "protocol_version": proto["protocol_version"],
            "phase": proto.get("phase"),
            "protocol_manifest_heldout_flag": proto.get("heldout_execution_authorized"),
            "protocol_manifest_paid_flag": proto.get("paid_api_authorized"),
            "heldout_execution_authorized": auth["heldout_execution_authorized"],
            "paid_api_authorized": auth["paid_api_authorized"],
            "authorization_source": auth["authorization_source"],
            "errors": errors,
            "x4_included": proto["experimental_matrix"]["X4"].get("included"),
        }
    )
    return 0 if not errors else 1


def cmd_estimate_heldout(_args: argparse.Namespace) -> int:
    _print(estimate_heldout_cost())
    return 0


def cmd_run_offline(args: argparse.Namespace) -> int:
    proto = load_protocol()
    assert_partition_allowed(args.partition, proto)
    if args.partition == "heldout_test":
        # Double gate: authorization record + CLI flag
        if not args.allow_heldout_eval:
            raise SystemExit(
                "Refusing held-out: pass --allow-heldout-eval only after owner authorization."
            )
        auth = effective_authorization(proto)
        if not auth["heldout_execution_authorized"]:
            raise SystemExit(
                "Refusing held-out: Phase B authorization file is missing or inactive."
            )

    result = run_primary_benchmark(
        args.partition,
        include_x4=not args.skip_x4,
        run_ablations=not args.skip_ablations,
        run_domain=not args.skip_domain,
        run_propagation=not args.skip_propagation,
        run_review_export=not args.skip_review,
    )
    _print(
        {
            "ok": True,
            "partition": args.partition,
            "protocol_sha256": protocol_hash(),
            "summary": result["summary"],
            "artifact_root": str(REPO_ROOT / "m3_benchmark_output"),
        }
    )
    return 0


def cmd_reproduce_development(args: argparse.Namespace) -> int:
    """Phase A development verification entry point."""
    result = run_primary_benchmark("development")
    # Compare novel edge counts to M3.3 closure
    expected = {
        "X0": {"tp": 17, "fp": 0, "fn": 1},
        "X1": {"tp": 0, "fp": 2, "fn": 18},
        "X2": {"tp": 8, "fp": 0, "fn": 10},
        "X3": {"tp": 15, "fp": 0, "fn": 3},
    }
    comparisons = {}
    for m, exp in expected.items():
        got = result["summary"]["novel_fact_summary"][m]["ref_a"]
        comparisons[m] = {
            "expected": exp,
            "observed": {"tp": got["tp"], "fp": got["fp"], "fn": got["fn"], "f1": got["f1"]},
            "match": got["tp"] == exp["tp"] and got["fp"] == exp["fp"] and got["fn"] == exp["fn"],
        }
    _print(
        {
            "ok": all(v["match"] for v in comparisons.values()),
            "protocol_sha256": protocol_hash(),
            "development_regression": comparisons,
            "downstream_ref_a_x2": result["summary"]["downstream_summary_ref_a"]["X2"],
        }
    )
    return 0 if all(v["match"] for v in comparisons.values()) else 2


def cmd_heldout_preflight(args: argparse.Namespace) -> int:
    proto = load_protocol()
    errors = verify_frozen_configs(proto)
    auth = effective_authorization(proto)
    cost = estimate_heldout_cost()
    ready = (
        not errors
        and auth["heldout_execution_authorized"] is True
        and (args.allow_paid_api is False or auth["paid_api_authorized"] is True)
        and cost.get("within_ceiling", False)
        and cost.get("worst_case_within_ceiling", cost.get("within_ceiling", False))
    )
    _print(
        {
            "ready": ready,
            "protocol_sha256": protocol_hash(),
            "config_errors": errors,
            "authorization_source": auth["authorization_source"],
            "heldout_execution_authorized": auth["heldout_execution_authorized"],
            "paid_api_authorized": auth["paid_api_authorized"],
            "cost_estimate": cost,
            "commands_after_authorization": [
                "uv run --locked supply-chain-kg-e2e verify-protocol",
                "uv run --locked supply-chain-kg-extract run --partition heldout_test --method L2 "
                "--mode paid --allow-paid-api --allow-heldout-eval --run-name l2_heldout_m34",
                "uv run --locked supply-chain-kg-e2e run-offline --partition heldout_test --allow-heldout-eval",
            ],
            "note": "Authorization is stored separately from the immutable protocol manifest.",
        }
    )
    return 0 if ready else 1


def cmd_refuse_paid(_args: argparse.Namespace) -> int:
    try:
        assert_paid_allowed()
    except PermissionError as exc:
        _print({"ok": True, "refused": True, "message": str(exc)})
        return 0
    _print({"ok": False, "refused": False, "message": "paid unexpectedly authorized"})
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="supply-chain-kg-e2e",
        description="M3.4 end-to-end evaluation (held-out and paid API gated)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    v = sub.add_parser("verify-protocol", help="Verify frozen protocol and config hashes")
    v.set_defaults(func=cmd_verify_protocol)

    e = sub.add_parser("estimate-heldout", help="Conservative held-out cost estimate")
    e.set_defaults(func=cmd_estimate_heldout)

    r = sub.add_parser("run-offline", help="Offline primary benchmark (replay / oracle / rules)")
    r.add_argument("--partition", choices=["fixture", "development", "heldout_test"], required=True)
    r.add_argument("--allow-heldout-eval", action="store_true")
    r.add_argument("--skip-x4", action="store_true")
    r.add_argument("--skip-ablations", action="store_true")
    r.add_argument("--skip-domain", action="store_true")
    r.add_argument("--skip-propagation", action="store_true")
    r.add_argument("--skip-review", action="store_true")
    r.set_defaults(func=cmd_run_offline)

    d = sub.add_parser("reproduce-development", help="Phase A development regression vs M3.3")
    d.set_defaults(func=cmd_reproduce_development)

    h = sub.add_parser("heldout-preflight", help="Fail-closed preflight for Phase B")
    h.add_argument("--allow-paid-api", action="store_true")
    h.set_defaults(func=cmd_heldout_preflight)

    rp = sub.add_parser("refuse-paid-check", help="Confirm paid API is refused by default")
    rp.set_defaults(func=cmd_refuse_paid)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
