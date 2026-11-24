"""Conservative document-local entity grouping.

Uses same-type contextual_references as coreference when attributes are
compatible. Does not treat identical surface forms alone as identity, and does
not treat cross-type contextual references as coreference.
"""

from __future__ import annotations

from supply_chain_kg.knowledge_construction.models import (
    LOCAL_GROUPING_VERSION,
    LocalEntityGroup,
)
from supply_chain_kg.knowledge_extraction.models import EntityMention, MentionEntityType


def group_document_mentions(
    document_id: str,
    mentions: list[EntityMention],
) -> list[LocalEntityGroup]:
    by_id = {m.mention_id: m for m in mentions}
    parent = {m.mention_id: m.mention_id for m in mentions}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    conflict_notes: dict[str, list[str]] = {m.mention_id: [] for m in mentions}

    for m in mentions:
        for ref in m.contextual_references:
            other = by_id.get(ref)
            if other is None:
                continue
            if other.entity_type != m.entity_type:
                # Cross-type contextual evidence is not identity equivalence.
                continue
            incompat = _incompatible_attributes(m, other)
            if incompat:
                note = (
                    f"refused merge {m.mention_id}+{other.mention_id}: {incompat}"
                )
                conflict_notes[m.mention_id].append(note)
                conflict_notes[other.mention_id].append(note)
                continue
            union(m.mention_id, other.mention_id)

    clusters: dict[str, list[EntityMention]] = {}
    for m in mentions:
        clusters.setdefault(find(m.mention_id), []).append(m)

    groups: list[LocalEntityGroup] = []
    for idx, (_root, members) in enumerate(sorted(clusters.items()), start=1):
        etype = members[0].entity_type.value
        attrs, prov, conflicts = _aggregate_attributes(members, conflict_notes)
        groups.append(
            LocalEntityGroup(
                local_entity_id=f"LE{idx}",
                document_id=document_id,
                entity_type=etype,
                mention_ids=[m.mention_id for m in members],
                surface_forms=list(dict.fromkeys(m.surface_form for m in members)),
                attributes=attrs,
                attribute_provenance=prov,
                conflict_notes=conflicts,
                grouping_version=LOCAL_GROUPING_VERSION,
            )
        )
    return groups


def _incompatible_attributes(a: EntityMention, b: EntityMention) -> str | None:
    keys = ("city", "country", "item_code", "supplier_name", "facility_name")
    for key in keys:
        va = a.extracted_attributes.get(key) if a.extracted_attributes else None
        vb = b.extracted_attributes.get(key) if b.extracted_attributes else None
        if va and vb and str(va).strip().lower() != str(vb).strip().lower():
            return f"conflicting {key}: {va!r} vs {vb!r}"
    # Distinct proper names of same type without anaphoric link are not merged here;
    # only contextual_references drive merges.
    return None


def _aggregate_attributes(
    members: list[EntityMention],
    conflict_notes: dict[str, list[str]],
) -> tuple[dict, dict[str, list[str]], list[str]]:
    attrs: dict[str, str] = {}
    prov: dict[str, list[str]] = {}
    conflicts: list[str] = []
    for m in members:
        conflicts.extend(conflict_notes.get(m.mention_id, []))
        extracted = m.extracted_attributes or {}
        for key, value in extracted.items():
            if value is None or str(value).strip() == "":
                continue
            text = str(value).strip()
            if key not in attrs:
                attrs[key] = text
                prov[key] = [m.mention_id]
            elif attrs[key].lower() != text.lower():
                conflicts.append(
                    f"attribute conflict on {key} in group: {attrs[key]!r} vs {text!r}"
                )
            else:
                prov.setdefault(key, []).append(m.mention_id)
    # Prefer longest non-pronoun surface as display name
    surfaces = [m.surface_form for m in members]
    name = max(surfaces, key=lambda s: (0 if _is_weak_anaphor(s) else 1, len(s)))
    attrs.setdefault("name", name)
    prov.setdefault("name", [m.mention_id for m in members if m.surface_form == name][:1])
    return attrs, prov, list(dict.fromkeys(conflicts))


def _is_weak_anaphor(surface: str) -> bool:
    s = surface.strip().lower()
    return s in {"it", "the plant", "the facility", "the site", "the works", "the company"}


def mention_to_local_entity_map(groups: list[LocalEntityGroup]) -> dict[str, str]:
    out: dict[str, str] = {}
    for g in groups:
        for mid in g.mention_ids:
            out[mid] = g.local_entity_id
    return out


def independent_groups(
    document_id: str,
    mentions: list[EntityMention],
) -> list[LocalEntityGroup]:
    """One local entity per mention (no merges) for diagnostic comparison."""
    groups: list[LocalEntityGroup] = []
    for idx, m in enumerate(mentions, start=1):
        if m.entity_type == MentionEntityType.INCIDENT:
            continue
        attrs = dict(m.extracted_attributes or {})
        attrs.setdefault("name", m.surface_form)
        groups.append(
            LocalEntityGroup(
                local_entity_id=f"LE{idx}",
                document_id=document_id,
                entity_type=m.entity_type.value,
                mention_ids=[m.mention_id],
                surface_forms=[m.surface_form],
                attributes=attrs,
                attribute_provenance={k: [m.mention_id] for k in attrs},
                grouping_version=LOCAL_GROUPING_VERSION,
            )
        )
    return groups
