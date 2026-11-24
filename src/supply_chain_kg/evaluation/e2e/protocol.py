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
DEFAULT_AUTHORIZATION_PATH = REPO_ROOT / "configs" / "m3.4_phase_b_authorization.json"
FROZEN_PROTOCOL_SHA256 = (
    "a7b9c87045c7db3f829b084a321ed5e83b122522071d1075b7222361ebbd914d"
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_protocol(path: Path | None = None) -> dict[str, Any]:
    p = path or DEFAULT_PROTOCOL_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def protocol_hash(path: Path | None = None) -> str:
    return sha256_file(path or DEFAULT_PROTOCOL_PATH)


def load_authorization(path: Path | None = None) -> dict[str, Any] | None:
    p = path or DEFAULT_AUTHORIZATION_PATH
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def effective_authorization(protocol: dict[str, Any] | None = None) -> dict[str, bool]:
    """Merge separate Phase B authorization over immutable protocol flags.

    Prefer `configs/m3.4_phase_b_authorization.json` so the frozen protocol
    manifest experimental settings remain byte-identical.
    """
    proto = protocol or load_protocol()
    auth = load_authorization()
    heldout = bool(proto.get("heldout_execution_authorized"))
    paid = bool(proto.get("paid_api_authorized"))
    source = "protocol_manifest"
    if auth and auth.get("status") == "authorized":
        expected = auth.get("frozen_protocol_sha256")
        actual = protocol_hash()
        if expected and expected != actual:
            raise PermissionError(
                f"Authorization file protocol hash mismatch: expected {expected}, actual {actual}"
            )
        heldout = bool(auth.get("heldout_execution_authorized", heldout))
        paid = bool(auth.get("paid_api_authorized", paid))
        source = "phase_b_authorization_file"
    return {
        "heldout_execution_authorized": heldout,
        "paid_api_authorized": paid,
        "authorization_source": source,
    }


def verify_frozen_configs(protocol: dict[str, Any] | None = None) -> list[str]:
    """Return list of verification errors (empty = ok)."""
    proto = protocol or load_protocol()
    errors: list[str] = []

    actual_hash = protocol_hash()
    if actual_hash != FROZEN_PROTOCOL_SHA256:
        errors.append(
            f"protocol_hash_mismatch expected={FROZEN_PROTOCOL_SHA256} actual={actual_hash}"
        )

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

    # Phase A integrity: immutable protocol must not embed held-out authorization.
    if proto.get("heldout_execution_authorized") or proto.get("paid_api_authorized"):
        errors.append(
            "immutable_protocol_must_keep_authorization_false; "
            "use configs/m3.4_phase_b_authorization.json"
        )

    return errors


def assert_partition_allowed(partition: str, protocol: dict[str, Any] | None = None) -> None:
    proto = protocol or load_protocol()
    auth = effective_authorization(proto)
    if partition == "heldout_test" and not auth["heldout_execution_authorized"]:
        raise PermissionError(
            "Held-out evaluation refused: Phase B authorization is not present. "
            "Authorize via configs/m3.4_phase_b_authorization.json."
        )


def assert_paid_allowed(protocol: dict[str, Any] | None = None) -> None:
    proto = protocol or load_protocol()
    auth = effective_authorization(proto)
    if not auth["paid_api_authorized"]:
        raise PermissionError(
            "Paid API execution refused: Phase B paid authorization is not present."
        )
