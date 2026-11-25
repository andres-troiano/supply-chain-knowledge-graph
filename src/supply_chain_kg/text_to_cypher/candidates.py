"""Lightweight lexical entity-candidate retrieval for Text-to-Cypher (M5.2)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from neo4j import Session
from rapidfuzz import fuzz

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.text_to_cypher.models import EntityCandidate, KnownEntity
from supply_chain_kg.text_to_cypher.schema import ENTITY_LABELS

_DEFAULT_ITEM_CATALOG = REPO_ROOT / "data" / "m5_world" / "development" / "item_catalog.json"

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_/]*")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


@dataclass
class AliasIndex:
    """Runtime-available aliases only (no oracle / reference-world IDs)."""

    # normalized form -> list of (entity_type, entity_id, surface)
    by_form: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)

    def add(self, entity_type: str, entity_id: str, surface: str) -> None:
        key = _norm(surface)
        if not key:
            return
        self.by_form.setdefault(key, [])
        entry = (entity_type, entity_id, surface)
        if entry not in self.by_form[key]:
            self.by_form[key].append(entry)


def load_item_alias_index(catalog_path: Path | None = None) -> AliasIndex:
    path = catalog_path or _DEFAULT_ITEM_CATALOG
    idx = AliasIndex()
    if not path.exists():
        return idx
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data.get("entries") or []:
        item_id = entry.get("item_id")
        if not item_id:
            continue
        for surface in [
            entry.get("canonical_name"),
            entry.get("item_code"),
            *(entry.get("aliases") or []),
        ]:
            if surface:
                idx.add("Item", item_id, str(surface))
    return idx


def load_runtime_entity_index(session: Session) -> list[dict[str, Any]]:
    """Load canonical entities present in the runtime graph."""
    rows: list[dict[str, Any]] = []
    for label in sorted(ENTITY_LABELS):
        name_expr = "n.name" if label != "Order" else "null"
        desc_expr = "n.description" if label == "Incident" else "null"
        result = session.run(
            f"""
            MATCH (n:{label})
            RETURN $label AS entity_type, n.id AS entity_id,
                   {name_expr} AS name, {desc_expr} AS description
            """,
            label=label,
        )
        for r in result:
            rows.append(dict(r))
    return rows


def verify_known_entities(
    session: Session, known: list[KnownEntity]
) -> tuple[list[KnownEntity], list[str]]:
    """Return (verified, errors)."""
    ok: list[KnownEntity] = []
    errors: list[str] = []
    for ent in known:
        if ent.entity_type not in ENTITY_LABELS:
            errors.append(f"unsupported entity_type: {ent.entity_type}")
            continue
        row = session.run(
            f"MATCH (n:{ent.entity_type} {{id: $id}}) RETURN n.id AS id, n.name AS name",
            id=ent.entity_id,
        ).single()
        if row is None:
            errors.append(f"entity not found: {ent.entity_type}/{ent.entity_id}")
            continue
        ok.append(
            KnownEntity(
                entity_type=ent.entity_type,
                entity_id=ent.entity_id,
                name=ent.name or row.get("name"),
                role=ent.role,
            )
        )
    return ok, errors


def retrieve_entity_candidates(
    session: Session,
    question: str,
    *,
    alias_index: AliasIndex | None = None,
    max_candidates: int = 12,
    fuzzy_threshold: float = 80.0,
    entity_index: list[dict[str, Any]] | None = None,
) -> list[EntityCandidate]:
    """Bounded lexical candidate retrieval. Scores are not calibrated probabilities."""
    aliases = alias_index if alias_index is not None else load_item_alias_index()
    entities = entity_index if entity_index is not None else load_runtime_entity_index(session)
    q = question or ""
    q_norm = _norm(q)
    tokens = _TOKEN_RE.findall(q)
    found: dict[tuple[str, str], EntityCandidate] = {}

    def _add(c: EntityCandidate) -> None:
        key = (c.entity_type, c.entity_id)
        prev = found.get(key)
        if prev is None or (c.match_score or 0) > (prev.match_score or 0):
            found[key] = c

    # Exact ID match (token or whole)
    id_set = {e["entity_id"]: e for e in entities}
    for tok in tokens:
        if tok in id_set:
            e = id_set[tok]
            _add(
                EntityCandidate(
                    entity_id=e["entity_id"],
                    entity_type=e["entity_type"],
                    canonical_name=e.get("name"),
                    description=e.get("description"),
                    matched_surface=tok,
                    match_method="exact_id",
                    match_score=100.0,
                )
            )

    # Exact normalized name / alias
    for e in entities:
        name = e.get("name")
        if name and _norm(name) and _norm(name) in q_norm:
            _add(
                EntityCandidate(
                    entity_id=e["entity_id"],
                    entity_type=e["entity_type"],
                    canonical_name=name,
                    description=e.get("description"),
                    matched_surface=name,
                    match_method="exact_name",
                    match_score=98.0,
                )
            )
    for form, entries in aliases.by_form.items():
        if form and form in q_norm:
            for et, eid, surface in entries:
                meta = id_set.get(eid, {"entity_type": et, "entity_id": eid, "name": None})
                _add(
                    EntityCandidate(
                        entity_id=eid,
                        entity_type=et,
                        canonical_name=meta.get("name"),
                        matched_surface=surface,
                        match_method="exact_alias",
                        match_score=95.0,
                    )
                )

    # Phrase / substring on names (length-gated)
    for e in entities:
        name = e.get("name")
        if not name or len(name) < 4:
            continue
        if _norm(name) in q_norm or (len(name) >= 6 and _norm(name)[: max(6, len(name) // 2)] in q_norm):
            _add(
                EntityCandidate(
                    entity_id=e["entity_id"],
                    entity_type=e["entity_type"],
                    canonical_name=name,
                    description=e.get("description"),
                    matched_surface=name,
                    match_method="substring_name",
                    match_score=85.0,
                )
            )

    # Fuzzy token vs name (bounded)
    name_pool = [(e, e.get("name")) for e in entities if e.get("name")]
    for tok in tokens:
        if len(tok) < 4 or tok in id_set:
            continue
        best: tuple[float, dict[str, Any], str] | None = None
        for e, name in name_pool:
            score = float(fuzz.token_sort_ratio(_norm(tok), _norm(name or "")))
            if score >= fuzzy_threshold and (best is None or score > best[0]):
                best = (score, e, name or "")
        if best:
            score, e, name = best
            _add(
                EntityCandidate(
                    entity_id=e["entity_id"],
                    entity_type=e["entity_type"],
                    canonical_name=name,
                    description=e.get("description"),
                    matched_surface=tok,
                    match_method="fuzzy_name",
                    match_score=score,
                )
            )

    ranked = sorted(
        found.values(),
        key=lambda c: (-(c.match_score or 0), c.entity_type, c.entity_id),
    )
    return ranked[: max(0, max_candidates)]
