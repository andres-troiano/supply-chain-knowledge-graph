"""Deterministic Item linking against the visible M3.1 item catalog.

Identifier alias policy is versioned:

- ``m3.3-item-link-1.0.0`` (historical / construction config 1.1.0):
  reads ``item_code`` then ``code`` only (first present wins; no conflict among aliases).
- ``m3.3-item-link-1.1.0`` (construction config 1.2.0):
  also accepts ``product_code`` as an identifier alias; agreeing aliases are fine;
  conflicting alias values abstain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from supply_chain_kg.knowledge_construction.models import (
    ITEM_LINKING_VERSION,
    ITEM_LINKING_VERSION_1_0_0,
    ITEM_LINKING_VERSION_1_1_0,
    ResolutionStatus,
)

# Historical behavior: first-present among these keys (no multi-alias conflict check).
_ALIAS_KEYS_V1_0: tuple[str, ...] = ("item_code", "code")
# Remediation: include product_code; detect conflicting values.
_ALIAS_KEYS_V1_1: tuple[str, ...] = ("item_code", "code", "product_code")


@dataclass(frozen=True)
class ItemCatalogEntry:
    item_id: str
    canonical_name: str
    item_code: str | None
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class ItemResolution:
    status: ResolutionStatus
    canonical_id: str | None
    candidates: list[str]
    reason: str
    attributes_used: dict[str, str]
    version: str = ITEM_LINKING_VERSION


def _norm(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^\w\s\-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def alias_keys_for_version(version: str) -> tuple[str, ...]:
    if version == ITEM_LINKING_VERSION_1_1_0:
        return _ALIAS_KEYS_V1_1
    # Default / 1.0.0 / anything else → historical keys only
    return _ALIAS_KEYS_V1_0


def collect_identifier_aliases(
    attrs: dict,
    *,
    version: str,
) -> tuple[str | None, dict[str, str], str | None]:
    """Return (canonical_code_value, attributes_used_subset, conflict_reason).

    For v1.0.0: first non-empty among item_code, code (historical first-present).
    For v1.1.0: all of item_code/code/product_code; conflict if normalized values disagree.
    """
    keys = alias_keys_for_version(version)
    present: dict[str, str] = {}
    for key in keys:
        raw = attrs.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if not text:
            continue
        present[key] = text

    if not present:
        return None, {}, None

    if version == ITEM_LINKING_VERSION_1_1_0:
        norms = {_norm(v) for v in present.values()}
        if len(norms) > 1:
            return None, {k: str(v) for k, v in present.items()}, "conflicting_identifier_aliases"
        # Prefer item_code, then code, then product_code for the representative value
        for key in keys:
            if key in present:
                return present[key], {k: str(v) for k, v in present.items()}, None
        return None, {}, None

    # Historical: first-present among keys in order
    for key in keys:
        if key in present:
            return present[key], {key: present[key]}, None
    return None, {}, None


def build_item_indexes(
    entries: list[ItemCatalogEntry],
) -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    by_code: dict[str, str] = {}
    by_name: dict[str, list[str]] = {}
    by_alias: dict[str, list[str]] = {}
    for e in entries:
        if e.item_code:
            by_code[_norm(e.item_code)] = e.item_id
        by_name.setdefault(_norm(e.canonical_name), []).append(e.item_id)
        for alias in e.aliases:
            by_alias.setdefault(_norm(alias), []).append(e.item_id)
    return by_code, by_name, by_alias


def resolve_item(
    *,
    surface_form: str,
    extracted_attributes: dict | None = None,
    entries: list[ItemCatalogEntry],
    linking_version: str = ITEM_LINKING_VERSION_1_0_0,
) -> ItemResolution:
    """Resolve an Item mention against the catalog.

    Default ``linking_version`` is historical ``1.0.0`` so callers that omit the
    argument preserve construction-config 1.1.0 behavior.
    """
    attrs = dict(extracted_attributes or {})
    name = attrs.get("name") or surface_form
    by_code, by_name, by_alias = build_item_indexes(entries)

    code, code_attrs_used, conflict = collect_identifier_aliases(attrs, version=linking_version)
    used = {**code_attrs_used, "name": str(name)}

    if conflict:
        return ItemResolution(
            status=ResolutionStatus.UNRESOLVED,
            canonical_id=None,
            candidates=[],
            reason=conflict,
            attributes_used=used,
            version=linking_version,
        )

    code_id = None
    if code and str(code).strip():
        code_id = by_code.get(_norm(str(code)))
        if code_id is None:
            return ItemResolution(
                status=ResolutionStatus.UNRESOLVED,
                canonical_id=None,
                candidates=[],
                reason="explicit_code_invalid",
                attributes_used=used,
                version=linking_version,
            )

    name_hits = list(
        dict.fromkeys(
            (by_name.get(_norm(str(name))) or [])
            + (by_alias.get(_norm(str(name))) or [])
            + (by_name.get(_norm(surface_form)) or [])
            + (by_alias.get(_norm(surface_form)) or [])
        )
    )

    if code_id is not None:
        if name_hits and code_id not in name_hits:
            return ItemResolution(
                status=ResolutionStatus.UNRESOLVED,
                canonical_id=None,
                candidates=sorted(set(name_hits + [code_id])),
                reason="conflicting_code_and_name",
                attributes_used=used,
                version=linking_version,
            )
        return ItemResolution(
            status=ResolutionStatus.ACCEPTED,
            canonical_id=code_id,
            candidates=[code_id],
            reason="explicit_code",
            attributes_used=used,
            version=linking_version,
        )

    if len(name_hits) == 1:
        return ItemResolution(
            status=ResolutionStatus.ACCEPTED,
            canonical_id=name_hits[0],
            candidates=name_hits,
            reason="unique_name_or_alias",
            attributes_used={"name": str(name)},
            version=linking_version,
        )
    if len(name_hits) > 1:
        return ItemResolution(
            status=ResolutionStatus.AMBIGUOUS,
            canonical_id=None,
            candidates=name_hits,
            reason="ambiguous_name_or_alias",
            attributes_used={"name": str(name)},
            version=linking_version,
        )
    return ItemResolution(
        status=ResolutionStatus.UNRESOLVED,
        canonical_id=None,
        candidates=[],
        reason="unknown_item",
        attributes_used={"name": str(name)},
        version=linking_version,
    )


# Re-export version constants for callers
__all__ = [
    "ItemCatalogEntry",
    "ItemResolution",
    "alias_keys_for_version",
    "build_item_indexes",
    "collect_identifier_aliases",
    "resolve_item",
    "ITEM_LINKING_VERSION",
    "ITEM_LINKING_VERSION_1_0_0",
    "ITEM_LINKING_VERSION_1_1_0",
]
