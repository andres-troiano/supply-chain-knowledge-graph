"""Load and verify the frozen M3.4 evaluation protocol."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.document_corpus.integrity import verify_integrity_manifest
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT

DEFAULT_PROTOCOL_PATH = REPO_ROOT / "configs" / "m3.4_evaluation_protocol.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_protocol(path: Path | None = None) -> dict[str, Any]:
    p = path or DEFAULT_PROTOCOL_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def protocol_hash(path: Path | None = None) -> str:
    return sha256_file(path or DEFAULT_PROTOCOL_PATH)


def verify_frozen_configs(protocol: dict[str, Any] | None = None) -> list[str]:
    """Return list of verification errors (empty = ok)."""
    proto = protocol or load_protocol()
    errors: list[str] = []

    corpus_errors = verify_integrity_manifest(DOCUMENTS_ROOT)
    if corpus_errors:
        errors.extend([f"corpus:{e}" for e in corpus_errors])

    expected_agg = proto["corpus"]["integrity_aggregate_sha256"]
    integrity = json.loads((DOCUMENTS_ROOT / "integrity_manifest.json").read_text(encoding="utf-8"))
    actual_agg = integrity.get("aggregate_sha256") or integrity.get("integrity_aggregate_sha256")
    if actual_agg != expected_agg:
        errors.append(f"corpus_aggregate_mismatch expected={expected_agg} actual={actual_agg}")

    ext_path = REPO_ROOT / proto["extraction_config"]["path"]
    if not ext_path.exists():
        errors.append(f"missing_extraction_config:{ext_path}")
    else:
        h = sha256_file(ext_path)
        if h != proto["extraction_config"]["sha256"]:
            errors.append(
                f"extraction_config_hash_mismatch expected={proto['extraction_config']['sha256']} actual={h}"
            )

    con_path = REPO_ROOT / proto["construction_config"]["path"]
    if not con_path.exists():
        errors.append(f"missing_construction_config:{con_path}")

    if proto.get("heldout_execution_authorized") and proto.get("phase") == "A":
        errors.append("phase_a_protocol_must_not_authorize_heldout")

    return errors


def assert_partition_allowed(partition: str, protocol: dict[str, Any] | None = None) -> None:
    proto = protocol or load_protocol()
    if partition == "heldout_test" and not proto.get("heldout_execution_authorized"):
        raise PermissionError(
            "Held-out evaluation refused: protocol.heldout_execution_authorized is false. "
            "Phase B requires explicit owner authorization."
        )


def assert_paid_allowed(protocol: dict[str, Any] | None = None) -> None:
    proto = protocol or load_protocol()
    if not proto.get("paid_api_authorized"):
        raise PermissionError(
            "Paid API execution refused: protocol.paid_api_authorized is false."
        )
