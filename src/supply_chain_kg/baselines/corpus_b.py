"""System B: canonical-knowledge RAG corpus from actual construction + provenance."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from supply_chain_kg.baselines.units import RagUnit, format_fields

ACCEPTED_MATERIALIZATION = {"accepted", "materialized"}
ACCEPTED_DISPOSITIONS = {
    "eligible_novel_fact",
    "eligible_attribute_corroboration",
    "eligible_relationship_corroboration",
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _entity_units(graph_dir: Path, system_id: str) -> list[RagUnit]:
    specs = [
        ("suppliers.csv", "Supplier", "id"),
        ("facilities.csv", "Facility", "id"),
        ("items.csv", "Item", "id"),
        ("customers.csv", "Customer", "id"),
        ("orders.csv", "Order", "id"),
        ("incidents.csv", "Incident", "id"),
    ]
    units: list[RagUnit] = []
    for filename, label, id_field in specs:
        for row in _read_csv(graph_dir / filename):
            eid = row[id_field]
            text = (
                f"KNOWLEDGE_CARD entity\n"
                f"LABEL {label}\n"
                f"CANONICAL_ID {eid}\n"
                f"ATTRIBUTES:\n{format_fields(row)}\n"
                f"STATUS accepted_canonical_entity"
            )
            units.append(
                RagUnit(
                    unit_id=f"B:entity:{label}:{eid}",
                    system_id=system_id,
                    unit_type="entity_card",
                    embedding_text=text,
                    source_ids=[eid],
                    metadata={"label": label, "canonical_id": eid},
                )
            )
    return units


def build_canonical_corpus(
    *,
    combined_graph_dir: Path,
    provenance_path: Path,
    catalog_path: Path,
    system_id: str = "B",
) -> list[RagUnit]:
    prov = json.loads(provenance_path.read_text(encoding="utf-8"))
    attrs_by_owner: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for attr in prov.get("attribute_facts") or []:
        attrs_by_owner[(attr.get("owner_kind"), attr.get("owner_id"))].append(attr)

    support_by_fact: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for link in prov.get("support_links") or []:
        if link.get("target_kind") == "fact":
            support_by_fact[str(link.get("target_id"))].append(link)

    source_by_uid = {
        rec["record_uid"]: rec for rec in (prov.get("source_records") or [])
    }
    assertion_by_uid = {a["assertion_uid"]: a for a in (prov.get("assertions") or [])}
    decision_by_assertion = {
        d["assertion_uid"]: d for d in (prov.get("decisions") or [])
    }

    units = _entity_units(combined_graph_dir, system_id)

    for fact in prov.get("facts") or []:
        fid = fact["fact_id"]
        attrs = attrs_by_owner.get(("fact", fid), [])
        attr_map = {a["attribute_name"]: a["value"] for a in attrs}
        supports = []
        evidence_quotes: list[str] = []
        for link in support_by_fact.get(fid, []):
            sid = str(link.get("source_id"))
            if link.get("source_kind") == "source_record" and sid in source_by_uid:
                rec = source_by_uid[sid]
                supports.append(
                    {
                        "source_system": rec.get("source_system"),
                        "record_type": rec.get("record_type"),
                        "record_key": rec.get("record_key"),
                        "content": rec.get("content_json"),
                        "role": link.get("role"),
                    }
                )
            if link.get("source_kind") == "assertion" and sid in assertion_by_uid:
                spans = assertion_by_uid[sid].get("evidence_spans_json") or "[]"
                try:
                    parsed = json.loads(spans) if isinstance(spans, str) else spans
                except json.JSONDecodeError:
                    parsed = []
                for span in parsed or []:
                    quote = span.get("quote") if isinstance(span, dict) else None
                    if quote:
                        evidence_quotes.append(str(quote))
        text = (
            f"KNOWLEDGE_CARD accepted_fact\n"
            f"FACT_ID {fid}\n"
            f"PREDICATE {fact.get('predicate')}\n"
            f"SUBJECT {fact.get('subject_label')}:{fact.get('subject_id')}\n"
            f"OBJECT {fact.get('object_label')}:{fact.get('object_id')}\n"
            f"RELATIONSHIP_ATTRIBUTES:\n{format_fields(attr_map) if attr_map else '  (none)'}\n"
            f"SUPPORTING_SOURCE_RECORDS:\n{json.dumps(supports, ensure_ascii=False)}\n"
            f"DOCUMENTARY_EVIDENCE:\n" + ("\n".join(f"- {q}" for q in evidence_quotes) or "(none)") + "\n"
            f"STATUS accepted_relationship"
        )
        units.append(
            RagUnit(
                unit_id=f"B:fact:{fid}",
                system_id=system_id,
                unit_type="fact_card",
                embedding_text=text,
                source_ids=[fid, str(fact.get("subject_id")), str(fact.get("object_id"))],
                metadata={"fact_id": fid, "predicate": fact.get("predicate")},
            )
        )

    for assertion in prov.get("assertions") or []:
        uid = assertion["assertion_uid"]
        decision = decision_by_assertion.get(uid) or {}
        disposition = str(decision.get("disposition") or "unknown")
        status = str(decision.get("materialization_status") or "pending")
        accepted = (
            status in ACCEPTED_MATERIALIZATION
            or (
                disposition in ACCEPTED_DISPOSITIONS
                and bool(decision.get("eligible_for_materialization"))
            )
        )
        spans = assertion.get("evidence_spans_json") or "[]"
        try:
            parsed = json.loads(spans) if isinstance(spans, str) else spans
        except json.JSONDecodeError:
            parsed = []
        quotes = [
            str(s.get("quote"))
            for s in (parsed or [])
            if isinstance(s, dict) and s.get("quote")
        ]
        epistemic = "accepted_or_corroborating" if accepted else "non_accepted"
        text = (
            f"KNOWLEDGE_CARD assertion\n"
            f"ASSERTION_UID {uid}\n"
            f"DOCUMENT_ID {assertion.get('document_id')}\n"
            f"PREDICATE {assertion.get('predicate')}\n"
            f"POLARITY {assertion.get('polarity')}\n"
            f"MODALITY {assertion.get('modality')}\n"
            f"TEMPORAL_SCOPE {assertion.get('temporal_scope')}\n"
            f"SOURCE_STANCE {assertion.get('source_stance')}\n"
            f"SUBJECT_CANONICAL_ID {decision.get('subject_canonical_id')}\n"
            f"OBJECT_CANONICAL_ID {decision.get('object_canonical_id')}\n"
            f"SUBJECT_RESOLUTION {decision.get('subject_resolution_status')}\n"
            f"OBJECT_RESOLUTION {decision.get('object_resolution_status')}\n"
            f"DISPOSITION {disposition}\n"
            f"MATERIALIZATION_STATUS {status}\n"
            f"EPISTEMIC_STATUS {epistemic}\n"
            f"RELATIONSHIP_ATTRIBUTES {assertion.get('relationship_attributes_json')}\n"
            f"EVIDENCE:\n" + ("\n".join(f"- {q}" for q in quotes) or "(none)") + "\n"
            f"STATUS constructed_assertion_not_independent_gold"
        )
        units.append(
            RagUnit(
                unit_id=f"B:assertion:{uid}",
                system_id=system_id,
                unit_type="assertion_card",
                embedding_text=text,
                source_ids=[
                    uid,
                    str(assertion.get("document_id") or ""),
                    str(decision.get("subject_canonical_id") or ""),
                    str(decision.get("object_canonical_id") or ""),
                ],
                metadata={
                    "assertion_uid": uid,
                    "disposition": disposition,
                    "epistemic_status": epistemic,
                },
            )
        )

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    for entry in catalog.get("entries") or []:
        item_id = str(entry["item_id"])
        text = (
            f"SOURCE product_catalog\n"
            f"ITEM_ID {item_id}\n"
            f"CANONICAL_NAME {entry.get('canonical_name')}\n"
            f"ALIASES {entry.get('aliases')}\n"
            f"ATTRIBUTION runtime-visible product catalog entry {item_id}"
        )
        units.append(
            RagUnit(
                unit_id=f"B:catalog:{item_id}",
                system_id=system_id,
                unit_type="catalog_entry",
                embedding_text=text,
                source_ids=[item_id],
                metadata={"item_id": item_id},
            )
        )

    units.sort(key=lambda u: u.unit_id)
    return units
