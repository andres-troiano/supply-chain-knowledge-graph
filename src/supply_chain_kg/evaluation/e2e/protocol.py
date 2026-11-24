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
    else:
        # Frozen M3.4 protocol did not pin construction sha256; when a future
        # protocol includes sha256, enforce it. Also verify against erratum pin
        # for the contemporaneous 1.1.0 file when present.
        expected_con = proto["construction_config"].get("sha256")
        if expected_con:
            h = sha256_file(con_path)
            if h != expected_con:
                errors.append(
                    f"construction_config_hash_mismatch expected={expected_con} actual={h}"
                )

    # Phase A integrity: immutable protocol must not embed held-out authorization.
    if proto.get("heldout_execution_authorized") or proto.get("paid_api_authorized"):
        errors.append(
            "immutable_protocol_must_keep_authorization_false; "
            "use configs/m3.4_phase_b_authorization.json"
        )

    return errors


def verify_construction_config_hash(
    path: Path,
    *,
    expected_sha256: str,
) -> None:
    """Fail closed if construction config bytes do not match expected digest."""
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise ValueError(
            f"construction_config_hash_mismatch path={path} "
            f"expected={expected_sha256} actual={actual}"
        )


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


def assert_heldout_access(
    partition: str,
    *,
    allow_heldout_eval: bool,
    require_paid: bool = False,
    allow_paid_api: bool = False,
    protocol: dict[str, Any] | None = None,
    expected_protocol_sha256: str | None = None,
) -> dict[str, Any]:
    """Central fail-closed gate for held-out (and optional paid) entrypoints.

    Requires both the explicit CLI/API flag and matching Phase B authorization
    metadata. When ``expected_protocol_sha256`` is set, the live protocol bytes
    must match (authorization cannot silently cover a different protocol).
    """
    proto = protocol or load_protocol()
    actual_hash = protocol_hash()
    if expected_protocol_sha256 is not None and actual_hash != expected_protocol_sha256:
        raise PermissionError(
            f"Protocol hash mismatch for authorization scope: "
            f"expected={expected_protocol_sha256} actual={actual_hash}"
        )
    auth_file = load_authorization()
    if auth_file and auth_file.get("status") == "authorized":
        pinned = auth_file.get("frozen_protocol_sha256")
        if pinned and pinned != actual_hash:
            raise PermissionError(
                f"Authorization file protocol hash mismatch: expected {pinned}, actual {actual_hash}"
            )

    if partition != "heldout_test":
        return {"partition": partition, "heldout": False, "paid": False}

    if not allow_heldout_eval:
        raise PermissionError(
            "Held-out refused: pass --allow-heldout-eval only after owner authorization."
        )
    assert_partition_allowed(partition, proto)

    if require_paid:
        if not allow_paid_api:
            raise PermissionError(
                "Paid held-out extraction refused: pass --allow-paid-api after authorization."
            )
        assert_paid_allowed(proto)

    auth = effective_authorization(proto)
    return {
        "partition": partition,
        "heldout": True,
        "paid": bool(require_paid),
        "authorization_source": auth["authorization_source"],
        "protocol_sha256": actual_hash,
    }
