"""Persistent local cache for LLM extraction requests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT

DEFAULT_CACHE_DIR = REPO_ROOT / "extraction_output" / "cache"


def stable_json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def cache_key_material(
    *,
    document_text: str,
    document_metadata: dict[str, Any],
    model: str,
    prompt_hash: str,
    demos_hash: str | None,
    schema_hash: str,
    inference_config: dict[str, Any],
    provider_config: dict[str, Any],
    sample_id: str = "0",
) -> str:
    payload = {
        "document_text": document_text,
        "document_metadata": document_metadata,
        "model": model,
        "prompt_hash": prompt_hash,
        "demos_hash": demos_hash,
        "schema_hash": schema_hash,
        "inference_config": inference_config,
        "provider_config": provider_config,
        "sample_id": sample_id,
    }
    return hashlib.sha256(stable_json_dumps(payload).encode("utf-8")).hexdigest()


@dataclass
class CacheRecord:
    cache_key: str
    path: Path
    payload: dict[str, Any]

    @property
    def status(self) -> str:
        return str(self.payload.get("status", "unknown"))


class ExtractionCache:
    def __init__(self, root: Path | None = None):
        self.root = root or DEFAULT_CACHE_DIR
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, cache_key: str) -> Path:
        return self.root / f"{cache_key}.json"

    def get(self, cache_key: str) -> CacheRecord | None:
        path = self._path_for(cache_key)
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return CacheRecord(cache_key=cache_key, path=path, payload=payload)

    def put(
        self,
        cache_key: str,
        payload: dict[str, Any],
        *,
        overwrite: bool = False,
    ) -> CacheRecord:
        path = self._path_for(cache_key)
        if path.exists() and not overwrite:
            # Preserve original successful response; write sibling with timestamp.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
            alt = self.root / f"{cache_key}.{stamp}.json"
            alt.write_text(stable_json_dumps(payload) + "\n" if False else json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
            existing = self.get(cache_key)
            assert existing is not None
            return existing
        path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
        return CacheRecord(cache_key=cache_key, path=path, payload=payload)
