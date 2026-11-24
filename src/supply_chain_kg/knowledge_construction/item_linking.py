"""Deterministic Item linking against the visible M3.1 item catalog."""

from __future__ import annotations

import re
from dataclasses import dataclass

from supply_chain_kg.knowledge_construction.models import (
    ITEM_LINKING_VERSION,
    ResolutionStatus,
)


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
) -> ItemResolution:
    attrs = dict(extracted_attributes or {})
    code = attrs.get("item_code") or attrs.get("code")
    name = attrs.get("name") or surface_form
    by_code, by_name, by_alias = build_item_indexes(entries)

    code_id = None
    if code and str(code).strip():
        code_id = by_code.get(_norm(str(code)))
        if code_id is None:
            return ItemResolution(
                status=ResolutionStatus.UNRESOLVED,
                canonical_id=None,
                candidates=[],
                reason="explicit_code_invalid",
                attributes_used={"item_code": str(code), "name": str(name)},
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
                attributes_used={"item_code": str(code), "name": str(name)},
            )
        return ItemResolution(
            status=ResolutionStatus.ACCEPTED,
            canonical_id=code_id,
            candidates=[code_id],
            reason="explicit_code",
            attributes_used={"item_code": str(code), "name": str(name)},
        )

    if len(name_hits) == 1:
        return ItemResolution(
            status=ResolutionStatus.ACCEPTED,
            canonical_id=name_hits[0],
            candidates=name_hits,
            reason="unique_name_or_alias",
            attributes_used={"name": str(name)},
        )
    if len(name_hits) > 1:
        return ItemResolution(
            status=ResolutionStatus.AMBIGUOUS,
            canonical_id=None,
            candidates=name_hits,
            reason="ambiguous_name_or_alias",
            attributes_used={"name": str(name)},
        )
    return ItemResolution(
        status=ResolutionStatus.UNRESOLVED,
        canonical_id=None,
        candidates=[],
        reason="unknown_item",
        attributes_used={"name": str(name)},
    )
