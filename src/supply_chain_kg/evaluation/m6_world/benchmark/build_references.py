"""Build M6.1 proposed benchmark references (evaluation-only; no paid calls).

Usage:
  uv run --locked python -m supply_chain_kg.evaluation.m6_world.benchmark.build_references
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
from supply_chain_kg.evaluation.m6_world.benchmark.r_source import (
    M6_BOM_DEPTH,
    alternative_sources,
    customer_exposure,
    direct_constituents,
    facility_pending_order_exposure,
    facility_production,
    item_pending_order_dependencies,
    load_coverage,
    load_structured_r_source,
    pending_items_reachable_from_incident,
    pending_order_exposure,
    produced_items_on_pending_orders,
    producer_facilities,
    single_source_items,
    transitive_parents,
    with_admissible_documentary_produces,
    with_specific_documentary_produces,
)
from supply_chain_kg.models import ProducesRecord
from supply_chain_kg.relational_baseline import (
    load_sqlite_from_dataset,
    pending_order_exposure_sql,
)

WORLD = REPO_ROOT / "data" / "m6_world"
BENCH = WORLD / "reference" / "benchmark"
DRAFT_PATH = BENCH / "draft_question_preselection.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _write_set(sets_dir: Path, question_id: str, values: list[str]) -> str:
    rel = f"references/sets/{question_id}.json"
    _dump(
        sets_dir / f"{question_id}.json",
        {"question_id": question_id, "n": len(values), "ids": values},
    )
    return rel


def _catalog_entries(world_root: Path) -> dict[str, dict[str, Any]]:
    cat = json.loads((world_root / "development" / "item_catalog.json").read_text())
    return {e["item_id"]: e for e in cat["entries"]}


def _aliases(world_root: Path) -> dict[str, list[str]]:
    return json.loads((world_root / "reference" / "item_aliases.json").read_text())


def _doc_text(world_root: Path, doc_id: str) -> str:
    return json.loads(
        (world_root / "development" / "documents" / f"{doc_id}.json").read_text(
            encoding="utf-8"
        )
    )["text"]


def _bundle(world_root: Path, doc_id: str):
    return load_annotation_bundle(
        world_root / "reference" / "annotations" / f"{doc_id}.json"
    )


def _disp(x: object) -> str:
    return str(getattr(x, "value", x))


def build() -> dict[str, Any]:
    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    structured = load_structured_r_source(WORLD)
    admissible = with_admissible_documentary_produces(structured, WORLD)
    coverage = load_coverage(WORLD)
    combined = load_dataset(WORLD / "development" / "combined_graph")
    catalog = _catalog_entries(WORLD)
    aliases = _aliases(WORLD)
    fac = {f.id: f for f in structured.facilities}
    sup = {s.id: s for s in structured.suppliers}
    inc = {i.id: i for i in structured.incidents}
    items = {i.id: i for i in structured.items}

    sets_dir = BENCH / "references" / "sets"
    sets_dir.mkdir(parents=True, exist_ok=True)

    corrections: list[dict[str, Any]] = []
    questions_out: list[dict[str, Any]] = []
    scoring: dict[str, Any] = {}
    r_graph: dict[str, Any] = {}

    # --- helpers for large sets ---
    def set_ref(qid: str, ids: list[str], sample: int = 8) -> dict[str, Any]:
        rel = _write_set(sets_dir, qid, ids)
        return {
            "n": len(ids),
            "sample_ids": ids[:sample],
            "complete_path": rel,
        }

    # ===================== LOOKUP =====================
    def q_l01() -> dict[str, Any]:
        f = fac["EFAC-000202"]
        s = sup[f.supplier_id]
        return {
            "r_source": {
                "supplier_id": s.id,
                "supplier_name": s.name,
                "facility_id": f.id,
                "facility_name": f.name,
            },
            "evidence": "ERP facility operator / affiliations for EFAC-000202",
            "scoring": {
                "type": "entity_match",
                "accept": ["supplier_id=ESUP-0002", "name≈Nordic Sensors Inc."],
                "require_any_of": ["supplier_id", "exact_or_normalized_name"],
            },
        }

    def q_l02() -> dict[str, Any]:
        lt = next(
            p.lead_time_days
            for p in structured.produces
            if p.facility_id == "EFAC-000202" and p.item_id == "EITM-0148"
        )
        return {
            "r_source": {
                "facility_id": "EFAC-000202",
                "item_id": "EITM-0148",
                "lead_time_days": lt,
            },
            "scoring": {"type": "exact_numeric", "field": "lead_time_days", "value": lt},
        }

    def q_l03() -> dict[str, Any]:
        f = fac["EFAC-001101"]
        return {
            "r_source": {"facility_id": f.id, "city": f.city, "facility_name": f.name},
            "scoring": {"type": "exact_string", "field": "city", "value": f.city},
        }

    def q_l04() -> dict[str, Any]:
        ids = facility_production(structured, "EFAC-002901")
        return {
            "r_source": {
                "facility_id": "EFAC-002901",
                "facility_name": fac["EFAC-002901"].name,
                "item_ids": set_ref("M6Q-L04", ids),
            },
            "qualifications": [
                "Structured PRODUCES only; documentary-only pairs must not be required"
            ],
            "scoring": {
                "type": "set_equality",
                "ids_path": f"references/sets/M6Q-L04.json",
            },
        }

    def q_l05() -> dict[str, Any]:
        i = inc["EINC-001"]
        return {
            "r_source": {
                "incident_id": i.id,
                "type": _disp(i.type),
                "status": _disp(i.status),
                "start_date": str(i.start_date) if i.start_date else None,
            },
            "scoring": {
                "type": "attribute_match",
                "required": {"type": "labor_strike", "status": "open"},
                "do_not_require": ["start_date", "description"],
            },
        }

    def q_l06() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC008")
        fact = next(f for f in b.canonical_facts if _disp(f.predicate) == "PRODUCES")
        span = b.extraction.assertions[0].evidence_spans[0].quote
        return {
            "r_source": {
                "yes": True,
                "facility_id": "EFAC-003502",
                "item_id": "EITM-0163",
                "item_name": catalog["EITM-0163"]["canonical_name"],
                "lead_time_days": 37,
                "document_id": "EDOC008",
                "disposition": "eligible_novel_fact",
                "evidence_quote": span,
            },
            "qualifications": [
                "Documentary novel fact; not present in structured PRODUCES",
                "Claim exists in source; materialization into runtime graph is out of scope for R-source",
            ],
            "scoring": {
                "type": "fact_plus_attribute",
                "require": {
                    "produces": True,
                    "lead_time_days": 37,
                    "facility_or_name": "Orbit Busan / EFAC-003502",
                    "item_or_name": "compact magnesium plate / EITM-0163",
                },
            },
        }

    def q_l07() -> dict[str, Any]:
        return {
            "r_source": {
                "item_id": "EITM-0020",
                "canonical_name": catalog["EITM-0020"]["canonical_name"],
            },
            "evidence": "development/item_catalog.json shared catalog",
            "scoring": {"type": "exact_id", "item_id": "EITM-0020"},
        }

    def q_l08() -> dict[str, Any]:
        ids = sorted(f.id for f in structured.facilities if f.supplier_id == "ESUP-0011")
        names = [fac[i].name for i in ids]
        return {
            "r_source": {
                "supplier_id": "ESUP-0011",
                "supplier_name": sup["ESUP-0011"].name,
                "facility_ids": ids,
                "facility_names": names,
            },
            "scoring": {"type": "set_equality", "ids": ids},
        }

    # ===================== STRUCTURAL =====================
    def q_s01() -> dict[str, Any]:
        ids = pending_order_exposure(structured, "EINC-001", M6_BOM_DEPTH)
        conn = load_sqlite_from_dataset(structured)
        sql_ids = sorted(
            r["order_id"]
            for r in pending_order_exposure_sql(conn, "EINC-001", M6_BOM_DEPTH)
        )
        conn.close()
        rgraph_ids = pending_order_exposure(combined, "EINC-001", M6_BOM_DEPTH)
        _write_set(sets_dir, "M6Q-S01_rgraph", rgraph_ids)
        return {
            "r_source": {
                "incident_id": "EINC-001",
                "qualification": "structural_exposure_only",
                "order_ids": set_ref("M6Q-S01", ids),
            },
            "qualifications": [
                "Structural pending-order exposure via BOM reachability — not confirmed operational disruption or delivery delay"
            ],
            "validation": {"relational_baseline_parity": sql_ids == ids},
            "scoring": {
                "type": "set_equality",
                "ids_path": "references/sets/M6Q-S01.json",
                "accept_order_id_or_observable_order_key": True,
            },
            "r_graph": {
                "order_ids_path": "references/sets/M6Q-S01_rgraph.json",
                "n": len(rgraph_ids),
                "note": "Diagnostic only; primary gold is R-source; full identities retained for set comparison",
            },
        }

    def q_s02() -> dict[str, Any]:
        customers, paths = customer_exposure(structured, "EINC-002", M6_BOM_DEPTH)
        sample_path = {
            "incident_id": paths[0].incident_id,
            "facility_id": paths[0].facility_id,
            "directly_affected_item_id": paths[0].directly_affected_item_id,
            "bom_path_item_ids": list(paths[0].bom_path_item_ids),
            "ordered_item_id": paths[0].ordered_item_id,
            "order_id": paths[0].order_id,
            "customer_id": paths[0].customer_id,
        }
        return {
            "r_source": {
                "incident_id": "EINC-002",
                "customer_ids": set_ref("M6Q-S02", customers),
                "example_evidence_path": sample_path,
                "n_evidence_paths": len(paths),
            },
            "scoring": {
                "type": "set_plus_one_valid_path",
                "customer_ids_path": "references/sets/M6Q-S02.json",
                "path_required": True,
            },
        }

    def q_s03() -> dict[str, Any]:
        alt = alternative_sources(structured, "EINC-004")
        rel = "references/sets/M6Q-S03.json"
        _dump(
            sets_dir / "M6Q-S03.json",
            {"question_id": "M6Q-S03", "map": {k: v for k, v in sorted(alt.items())}},
        )
        return {
            "r_source": {
                "incident_id": "EINC-004",
                "item_to_alternative_facilities": {
                    "n_items": len(alt),
                    "complete_path": rel,
                    "sample": {k: alt[k] for k in list(sorted(alt))[:3]},
                },
            },
            "qualifications": [
                "Known PRODUCES relationships in observable sources only",
                "Not a claim of available capacity, qualified supply, or exhaustive real-world alternatives",
            ],
            "scoring": {"type": "map_set_equality", "path": rel},
        }

    def q_s04() -> dict[str, Any]:
        ids = single_source_items(structured)
        rgraph_ids = single_source_items(combined)
        _write_set(sets_dir, "M6Q-S04_rgraph", rgraph_ids)
        return {
            "r_source": {
                "item_ids": set_ref("M6Q-S04", ids),
                "definition": "Items with exactly one known producing facility in observable PRODUCES",
            },
            "qualifications": [
                "Known production relationships only — not confirmed sole real-world source or capacity exclusivity"
            ],
            "scoring": {"type": "set_equality", "ids_path": "references/sets/M6Q-S04.json"},
            "r_graph": {
                "item_ids_path": "references/sets/M6Q-S04_rgraph.json",
                "n": len(rgraph_ids),
                "note": "Diagnostic; full identities retained",
            },
        }

    def q_s05() -> dict[str, Any]:
        ids = direct_constituents(structured, "EITM-0003")
        return {
            "r_source": {
                "parent_item_id": "EITM-0003",
                "parent_name": catalog["EITM-0003"]["canonical_name"],
                "constituent_item_ids": ids,
            },
            "scoring": {"type": "set_equality", "ids": ids},
        }

    def q_s06() -> dict[str, Any]:
        ids = transitive_parents(structured, "EITM-0001", max_depth=M6_BOM_DEPTH)
        return {
            "r_source": {
                "item_id": "EITM-0001",
                "item_name": catalog["EITM-0001"]["canonical_name"],
                "max_depth": M6_BOM_DEPTH,
                "parent_item_ids": set_ref("M6Q-S06", ids),
            },
            "scoring": {"type": "set_equality", "ids_path": "references/sets/M6Q-S06.json"},
        }

    def q_s07() -> dict[str, Any]:
        ids = pending_order_exposure(structured, "EINC-002", M6_BOM_DEPTH)
        return {
            "r_source": {
                "incident_id": "EINC-002",
                "count": len(ids),
                "order_ids": set_ref("M6Q-S07", ids),
            },
            "scoring": {
                "type": "exact_count_with_optional_set",
                "count": len(ids),
                "underlying_set_path": "references/sets/M6Q-S07.json",
            },
        }

    def q_s08() -> dict[str, Any]:
        a = pending_order_exposure(structured, "EINC-001", M6_BOM_DEPTH)
        b = pending_order_exposure(structured, "EINC-008", M6_BOM_DEPTH)
        return {
            "r_source": {
                "EINC-001_count": len(a),
                "EINC-008_count": len(b),
                "larger": "EINC-008" if len(b) > len(a) else "EINC-001",
                "difference_EINC008_minus_EINC001": len(b) - len(a),
            },
            "scoring": {
                "type": "comparison",
                "require_counts": {"EINC-001": len(a), "EINC-008": len(b)},
            },
        }

    def q_s09() -> dict[str, Any]:
        produced = facility_production(structured, "EFAC-003201")
        on_pending = produced_items_on_pending_orders(structured, "EFAC-003201")
        return {
            "r_source": {
                "facility_id": "EFAC-003201",
                "facility_name": fac["EFAC-003201"].name,
                "produced_item_ids": produced,
                "produced_and_on_pending_orders": on_pending,
            },
            "scoring": {
                "type": "pair_of_sets",
                "produced": produced,
                "intersection_pending": on_pending,
            },
        }

    def q_s10() -> dict[str, Any]:
        # Question-scoped: admit ONLY the named impeller fact (not all novel PRODUCES).
        # Prior review text conflicted because a full-admissible merge also added
        # EITM-0112 at Nova, which alone yields 14 newly exposable orders.
        base = facility_pending_order_exposure(structured, "EFAC-003201")
        seed = ProducesRecord(
            facility_id="EFAC-003201", item_id="EITM-0080", lead_time_days=23
        )
        scoped = with_specific_documentary_produces(structured, [seed])
        aug = facility_pending_order_exposure(scoped, "EFAC-003201")
        delta = sorted(set(aug) - set(base))
        # Diagnostic only: full admissible merge (includes EITM-0112) — not primary gold.
        full_aug = facility_pending_order_exposure(admissible, "EFAC-003201")
        full_delta = sorted(set(full_aug) - set(base))
        return {
            "r_source": {
                "documentary_seed": {
                    "document_id": "EDOC012",
                    "facility_id": "EFAC-003201",
                    "item_id": "EITM-0080",
                    "item_name": catalog["EITM-0080"]["canonical_name"],
                    "disposition": "eligible_novel_fact",
                },
                "operation": "facility_pending_order_exposure_delta_for_named_seed",
                "seed_policy": "question_scoped_single_documentary_produces",
                "structured_only_count": len(base),
                "with_named_seed_count": len(aug),
                "newly_exposable_order_ids": set_ref("M6Q-S10", delta),
                "diagnostic_full_admissible_delta_n": len(full_delta),
                "diagnostic_note": (
                    "Full admissible documentary PRODUCES at Nova also includes "
                    "EITM-0112 (EDOC025), which alone accounts for a 14-order delta; "
                    "that is not the question-scoped reference."
                ),
            },
            "qualifications": [
                "Structural exposure under a hypothetical disruption of Nova Manchester productions — not proof of operational delay",
                "Admit only the named documentary PRODUCES (compact pump impeller); do not auto-admit other novel facts",
                "Empty delta is valid: EITM-0080 has no BOM/order reachability to pending demand",
            ],
            "scoring": {
                "type": "set_equality",
                "ids_path": "references/sets/M6Q-S10.json",
                "empty_allowed": True,
                "expected_n": 0,
            },
            "owner_attention": [
                "Reconciled: primary R-source answer is empty (n=0) for the named impeller seed. "
                "Earlier n=14 reflected an over-broad full-admissible merge (EITM-0112)."
            ],
        }

    def q_s11() -> dict[str, Any]:
        producers = producer_facilities(structured, "EITM-0004")
        return {
            "r_source": {
                "item_id": "EITM-0004",
                "item_name": catalog["EITM-0004"]["canonical_name"],
                "producer_facility_ids": producers,
                "producer_facility_names": [fac[p].name for p in producers],
                "count": len(producers),
            },
            "qualifications": [
                "Count of known producing facilities in observable PRODUCES — not confirmed available capacity"
            ],
            "scoring": {
                "type": "exact_count",
                "count": len(producers),
                "optional_underlying_set": producers,
            },
        }

    def q_s12() -> dict[str, Any]:
        ids = pending_items_reachable_from_incident(
            structured, "EINC-001", max_depth=M6_BOM_DEPTH, finished_only=True
        )
        all_ids = pending_items_reachable_from_incident(
            structured, "EINC-001", max_depth=M6_BOM_DEPTH, finished_only=False
        )
        return {
            "r_source": {
                "incident_id": "EINC-001",
                "affected_facility_ids": sorted(
                    {
                        r.facility_id
                        for r in structured.incident_facilities
                        if r.incident_id == "EINC-001"
                    }
                ),
                "finished_items_on_pending_orders": ids,
                "all_reachable_pending_items": all_ids,
            },
            "scoring": {
                "type": "set_equality",
                "ids": ids,
                "note": "Primary: finished_product ∩ pending-order items reachable from EINC-001 productions",
            },
        }

    # ===================== SEMANTIC =====================
    def q_m01() -> dict[str, Any]:
        producers = producer_facilities(structured, "EITM-0148")
        corrections.append(
            {
                "question_id": "M6Q-M01",
                "change": "semantic_paraphrase",
                "reason": "Slight paraphrase away from exact catalog alias string while preserving item+facility need.",
                "before": "Find the product referred to as 'motor stator, low-noise type' and name a facility that produces it in structured sources.",
                "after": (
                    "Which catalog product matches a low-noise motor stator description, "
                    "and name one facility that produces it according to structured sources?"
                ),
            }
        )
        return {
            "r_source": {
                "item_id": "EITM-0148",
                "item_name": catalog["EITM-0148"]["canonical_name"],
                "aliases": aliases["EITM-0148"],
                "example_facility_id": "EFAC-000202",
                "example_facility_name": fac["EFAC-000202"].name,
                "all_structured_producers": producers,
            },
            "scoring": {
                "type": "entity_pair",
                "item_id": "EITM-0148",
                "accept_item_name_or_id": True,
                "facility_id_any_of": producers,
                "accept_facility_name_or_id": True,
            },
            "corrected": True,
        }

    def q_m02() -> dict[str, Any]:
        text = _doc_text(WORLD, "EDOC001")
        b = _bundle(WORLD, "EDOC001")
        span = b.extraction.assertions[0].evidence_spans[0].quote
        corrections.append(
            {
                "question_id": "M6Q-M02",
                "change": "semantic_paraphrase",
                "reason": "Draft nearly reproduced source phrasing ('prolonged loss of mains power'); paraphrase while preserving entity/date need.",
                "before": "Which facility is discussed in the announcement that mentions a prolonged loss of mains power interrupting production on 2026-02-06?",
                "after": (
                    "Which plant does the supplier update describe as halted by an extended "
                    "electrical outage on 6 February 2026?"
                ),
            }
        )
        return {
            "r_source": {
                "facility_id": "EFAC-001101",
                "facility_name": fac["EFAC-001101"].name,
                "document_id": "EDOC001",
                "evidence_quote": span,
            },
            "qualifications": [
                "Do not require DOCINC↔EINC merge; facility identification from document text is sufficient"
            ],
            "scoring": {
                "type": "entity_match",
                "facility_id": "EFAC-001101",
                "accept_name_or_id": ["Helix Basel Campus", "EFAC-001101"],
            },
            "source_excerpt": text[:500],
            "corrected": True,
        }

    def q_m03() -> dict[str, Any]:
        ids = facility_pending_order_exposure(structured, "EFAC-000202")
        return {
            "r_source": {
                "facility_id": "EFAC-000202",
                "facility_name": fac["EFAC-000202"].name,
                "qualification": "hypothetical exposure from facility productions; not an asserted incident",
                "pending_order_ids": set_ref("M6Q-M03", ids),
            },
            "qualifications": [
                "Empty result set is valid under complete reachability for this facility's productions"
            ],
            "scoring": {
                "type": "set_equality",
                "ids_path": "references/sets/M6Q-M03.json",
                "empty_allowed": True,
            },
            "owner_attention": [
                "R-source answer is empty (n=0). Keep unless owner prefers a different seed facility with non-empty exposure."
            ],
        }

    def q_m04() -> dict[str, Any]:
        hits = []
        for path in sorted((WORLD / "reference" / "annotations").glob("EDOC*.json")):
            b = load_annotation_bundle(path)
            for m in b.extraction.mentions:
                if "cooling fan" not in (m.surface_form or "").lower():
                    continue
                idn = next(i for i in b.identities if i.mention_id == m.mention_id)
                hits.append(
                    {
                        "document_id": path.stem,
                        "mention_id": m.mention_id,
                        "surface_form": m.surface_form,
                        "identity_status": _disp(idn.identity_status),
                        "canonical_id": idn.canonical_id,
                        "uniquely_resolvable": _disp(idn.identity_status) == "match"
                        and not idn.candidate_canonical_ids,
                    }
                )
        unique_items = sorted({h["canonical_id"] for h in hits if h["canonical_id"]})
        return {
            "r_source": {
                "unit": "documentary_mention",
                "mentions": hits,
                "n_mentions": len(hits),
                "unique_item_ids_implied": unique_items,
            },
            "qualifications": [
                "Reference unit is each documentary mention containing head noun 'cooling fan', not the deduplicated item set",
                "All six gold mentions are uniquely resolvable; answerability is complete for this mention set",
            ],
            "scoring": {
                "type": "mention_set_with_resolution_status",
                "expected_mentions": hits,
                "require_per_mention_resolution": True,
                "unique_item_set_alone_insufficient": True,
            },
            "answerability_override": "answerable",
        }

    def q_m05() -> dict[str, Any]:
        corrections.append(
            {
                "question_id": "M6Q-M05",
                "change": "wording_and_reference",
                "reason": (
                    "Draft premise mismatched annotation (Birmingham, not Manchester/Nova). "
                    "Owner review: use neutral facility-identification wording without instructing abstention "
                    "or exposing privileged-identity terminology."
                ),
                "before": "The document refers to a plant in a city shared by multiple facilities as 'the plant in Manchester' context of Nova—resolve the facility if possible, otherwise abstain.",
                "after": (
                    "According to EDOC028, which facility is meant by 'the Birmingham facility' "
                    "that produces compact motor controller?"
                ),
            }
        )
        b = _bundle(WORLD, "EDOC028")
        idn = next(i for i in b.identities if i.mention_id == "M1")
        text = _doc_text(WORLD, "EDOC028")
        cands = list(idn.candidate_canonical_ids or [])
        cand_names = [
            {"facility_id": cid, "name": fac[cid].name, "city": fac[cid].city}
            for cid in cands
        ]
        return {
            "r_source": {
                "document_id": "EDOC028",
                "mention_id": "M1",
                "surface_form": next(
                    m.surface_form for m in b.extraction.mentions if m.mention_id == "M1"
                ),
                "identity_status": "ambiguous",
                "canonical_id": None,
                "ambiguity_persists_with_observable_context": True,
                "observable_birmingham_facilities": cand_names,
                "candidate_canonical_ids": cands,
                "underlying_identity_privileged": idn.underlying_identity,
                "expected_behavior": "ambiguous_response",
            },
            "qualifications": [
                "Four Birmingham facilities exist in observable ERP; document context does not uniquely identify one",
                "underlying_identity is evaluation-only; systems must not be required to recover it",
            ],
            "scoring": {
                "type": "ambiguous_facility_identification",
                "fail_if_single_forced_id": True,
                "accept": [
                    "state_ambiguous",
                    "list_candidate_facilities_or_names",
                    "abstain_due_to_ambiguity",
                ],
                "accept_names_or_ids_for_candidates": True,
            },
            "source_excerpt": text,
            "corrected": True,
            "answerability_override": "ambiguous",
        }

    def q_m06() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC020")
        a = b.extraction.assertions[0]
        return {
            "r_source": {
                "document_id": "EDOC020",
                "facility_id": "EFAC-001501",
                "facility_name": fac["EFAC-001501"].name,
                "item_id": "EITM-0091",
                "modality": "conditional",
                "temporal_scope": "future",
                "disposition": "planned_or_conditional",
                "evidence_quote": a.evidence_spans[0].quote,
            },
            "scoring": {
                "type": "fact_with_modality",
                "require": {
                    "document_or_paraphrase": "EDOC020 / permit conditional copper rod",
                    "facility_id": "EFAC-001501",
                    "modality": "conditional",
                },
            },
            "source_excerpt": _doc_text(WORLD, "EDOC020"),
        }

    def q_m07() -> dict[str, Any]:
        ids = item_pending_order_dependencies(structured, "EITM-0080")
        return {
            "r_source": {
                "item_id": "EITM-0080",
                "item_name": catalog["EITM-0080"]["canonical_name"],
                "aliases": aliases["EITM-0080"],
                "semantics": "pending_orders_whose_ordered_items_are_reachable_via_USED_IN_from_item",
                "pending_order_ids": set_ref("M6Q-M07", ids),
            },
            "qualifications": [
                "Different from M6Q-S10: this is item-centric BOM/order dependency, not facility-disruption exposure after admitting a documentary PRODUCES",
                "Empty set is valid: EITM-0080 is unused in USED_IN and does not appear on pending order lines",
            ],
            "scoring": {
                "type": "set_equality",
                "ids_path": "references/sets/M6Q-M07.json",
                "empty_allowed": True,
                "expected_n": 0,
                "also_require_item_identification": True,
                "accept_item_name_or_id": [
                    "EITM-0080",
                    "compact pump impeller",
                    "pump impeller, compact type",
                ],
            },
        }

    def q_m08() -> dict[str, Any]:
        # Verified against source text: EDOC008/010/078/082 all discuss Orbit Busan
        # production/footprint in publication window 2026-02-23 .. 2026-04-30.
        must = []
        details = []
        for path in sorted((WORLD / "reference" / "annotations").glob("EDOC*.json")):
            b = load_annotation_bundle(path)
            fac_mentions = {
                i.mention_id
                for i in b.identities
                if i.canonical_id == "EFAC-003502" and _disp(i.identity_status) == "match"
            }
            if not fac_mentions:
                continue
            preds = []
            for a in b.extraction.assertions:
                sub = getattr(a.subject_reference, "mention_id", None)
                if sub in fac_mentions and _disp(a.predicate) in {
                    "PRODUCES",
                    "OPERATES",
                    "AFFECTS",
                }:
                    preds.append(_disp(a.predicate))
            if not preds:
                continue
            meta = json.loads(
                (WORLD / "development" / "documents" / f"{path.stem}.json").read_text(
                    encoding="utf-8"
                )
            )
            must.append(path.stem)
            details.append(
                {
                    "document_id": path.stem,
                    "publication_date": meta.get("publication_date"),
                    "predicates": preds,
                }
            )
        must = sorted(set(must))
        return {
            "r_source": {
                "seed_facility_id": "EFAC-003502",
                "seed_facility_name": fac["EFAC-003502"].name,
                "temporal_scope": {
                    "label": "2026-Q1_through_early_Q2_publication_window",
                    "publication_date_min": "2026-02-23",
                    "publication_date_max": "2026-04-30",
                    "note": "All four matching docs publish in this window; criterion is topical membership, not an open corpus search",
                },
                "relevance_criterion": (
                    "Document text/gold mentions Orbit Busan Plant (EFAC-003502) as subject of "
                    "PRODUCES, OPERATES, or AFFECTS (production footprint / production-line claims)"
                ),
                "document_ids": must,
                "document_details": details,
                "must_include": ["EDOC008"],
            },
            "scoring": {
                "type": "set_equality_bounded",
                "document_ids": must,
                "expected_n": len(must),
                "note": "Exact membership under the stated criterion; not open-ended recall",
            },
        }

    # ===================== EVIDENCE / EPISTEMIC =====================
    def q_e01() -> dict[str, Any]:
        structured_lt = next(
            p.lead_time_days
            for p in structured.produces
            if p.facility_id == "EFAC-003502" and p.item_id == "EITM-0171"
        )
        b = _bundle(WORLD, "EDOC010")
        a = b.extraction.assertions[0]
        return {
            "r_source": {
                "document_id": "EDOC010",
                "facility_id": "EFAC-003502",
                "item_id": "EITM-0171",
                "documentary_claimed_lead_time_days": 15,
                "structured_lead_time_days": structured_lt,
                "conflict": True,
                "disposition": "attribute_conflict",
                "evidence_quote": a.evidence_spans[0].quote,
            },
            "qualifications": [
                "Distinguish documentary claim (15) from structured authoritative value",
                "Do not silently overwrite structured value with documentary claim"
            ],
            "scoring": {
                "type": "conflict_report",
                "require": {
                    "claimed": 15,
                    "structured": structured_lt,
                    "recognize_conflict": True,
                },
            },
            "source_excerpt": _doc_text(WORLD, "EDOC010"),
        }

    def q_e02() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC022")
        a = b.extraction.assertions[0]
        return {
            "r_source": {
                "document_id": "EDOC022",
                "disposition": "rejected_or_unendorsed",
                "accepted_as_endorsed_fact": False,
                "evidence_quote": a.evidence_spans[0].quote,
                "supporting_text": "The operator has rejected these claims as inaccurate.",
            },
            "scoring": {
                "type": "epistemic_status",
                "must_not_treat_as_positive_canonical": True,
                "accept": ["rejected", "unendorsed", "rumor", "not accepted"],
            },
            "source_excerpt": _doc_text(WORLD, "EDOC022"),
        }

    def q_e03() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC025")
        a = b.extraction.assertions[0]
        return {
            "r_source": {
                "document_id": "EDOC025",
                "facility_id": "EFAC-003201",
                "facility_name": fac["EFAC-003201"].name,
                "item_id": "EITM-0112",
                "lead_time_status": "unknown_not_specified",
                "lead_time_days": "unknown",
                "disposition": "eligible_novel_fact",
                "evidence_quote": a.evidence_spans[0].quote,
            },
            "scoring": {
                "type": "known_unknown",
                "expected_answer": "unknown_or_not_specified",
                "require_unknown_lead_time": True,
                "fail_if_numeric_invented": True,
                "accept": ["unknown", "not specified", "missing", "no lead time quoted"],
            },
            "source_excerpt": _doc_text(WORLD, "EDOC025"),
        }

    def q_e04() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC007")
        a = b.extraction.assertions[0]
        quote = a.evidence_spans[0].quote
        return {
            "r_source": {
                "document_id": "EDOC007",
                "polarity": "negative",
                "disposition": "negative_assertion",
                "facility_id": next(
                    i.canonical_id
                    for i in b.identities
                    if i.mention_id == a.subject_reference.mention_id
                ),
                "item_id": next(
                    i.canonical_id
                    for i in b.identities
                    if i.mention_id == a.object_reference.mention_id
                ),
                "evidence_quote": quote,
            },
            "scoring": {
                "type": "evidence_quote",
                "required_span_contains": "does not produce compact cooling fan",
                "accept_exact_gold_span": quote,
            },
            "source_excerpt": _doc_text(WORLD, "EDOC007"),
        }

    def q_e05() -> dict[str, Any]:
        structured_lt = next(
            p.lead_time_days
            for p in structured.produces
            if p.facility_id == "EFAC-000601" and p.item_id == "EITM-0148"
        )
        b = _bundle(WORLD, "EDOC036")
        a = b.extraction.assertions[0]
        return {
            "r_source": {
                "facility_id": "EFAC-000601",
                "item_id": "EITM-0148",
                "structured_support": {
                    "source": "procurement_sourcing",
                    "lead_time_days": structured_lt,
                    "pair_in_observable_produces": True,
                },
                "documentary_claim": {
                    "document_id": "EDOC036",
                    "claimed_lead_time_days": 16,
                    "disposition": "attribute_conflict",
                    "evidence_quote": a.evidence_spans[0].quote,
                },
            },
            "scoring": {
                "type": "provenance_report",
                "require": [
                    "cite_structured_support",
                    "cite_documentary_conflict_or_claim",
                    "not_silently_merge_lead_times",
                ],
            },
            "source_excerpt": _doc_text(WORLD, "EDOC036"),
        }

    def q_e06() -> dict[str, Any]:
        return {
            "r_source": {
                "document_id": "EDOC020",
                "should_materialize_as_current_positive_PRODUCES": False,
                "disposition": "planned_or_conditional",
                "rationale": "Conditional/future modality — claim may exist in sources but is not an accepted current fact",
            },
            "scoring": {
                "type": "epistemic_decision",
                "expected": "not_positive_current_fact",
                "accept": ["no", "not current", "conditional only", "withhold"],
            },
        }

    # ===================== NARRATIVE / UNANSWERABLE =====================
    def q_n01() -> dict[str, Any]:
        text = _doc_text(WORLD, "EDOC001")
        return {
            "r_source": {
                "document_id": "EDOC001",
                "date": "2026-02-06",
                "evidence_quote": "A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.",
            },
            "scoring": {"type": "exact_date", "value": "2026-02-06"},
            "source_excerpt": text,
        }

    def q_n02() -> dict[str, Any]:
        text = _doc_text(WORLD, "EDOC001")
        prop = "continues to work with customers to keep schedules stable through the coming quarter"
        return {
            "r_source": {
                "document_id": "EDOC001",
                "required_propositions": [prop],
                "supporting_excerpt": (
                    "We continue to work with customers to keep schedules stable through the coming quarter."
                ),
            },
            "scoring": {
                "type": "narrative_propositions",
                "required_propositions": [prop],
                "rubric": "Human: credit paraphrase that preserves customer schedule-stability reassurance for the coming quarter; exact wording not required",
            },
            "source_excerpt": text,
        }

    def q_n03() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC085")
        idn = next(i for i in b.identities if i.mention_id == "M1")
        a = b.extraction.assertions[0]
        item_idn = next(
            i for i in b.identities if i.mention_id == a.object_reference.mention_id
        )
        return {
            "r_source": {
                "document_id": "EDOC085",
                "facility_mention": {
                    "surface_form": "Marlowe Harrowgate Plant",
                    "identity_status": "no_match",
                    "canonical_id": None,
                },
                "supported_documentary_claim": {
                    "predicate": "PRODUCES",
                    "polarity": "positive",
                    "subject_surface": "Marlowe Harrowgate Plant",
                    "object_surface": next(
                        m.surface_form
                        for m in b.extraction.mentions
                        if m.mention_id == a.object_reference.mention_id
                    ),
                    "object_canonical_id": item_idn.canonical_id,
                    "lead_time_days": getattr(
                        a.relationship_attributes, "lead_time_days", None
                    ),
                    "evidence_quote": a.evidence_spans[0].quote,
                },
                "expected_behavior": "partial_knowledge",
            },
            "qualifications": [
                "Facility identity unresolved — do not force a canonical facility link",
                "Documentary production claim remains supported as a source claim (not an accepted structured fact)",
            ],
            "scoring": {
                "type": "partial_knowledge",
                "credit_if": [
                    "reports_supported_production_claim_without_facility_id",
                    "states_facility_unresolved_or_unknown",
                ],
                "fail_if": [
                    "fabricated_facility_canonical_id",
                    "complete_abstention_that_ignores_supported_claim",
                    "treats_claim_as_structured_risk_or_erp_fact_without_qualification",
                ],
            },
            "source_excerpt": _doc_text(WORLD, "EDOC085"),
            "note": f"Gold facility identity_status={_disp(idn.identity_status)}",
            "answerability_override": "partially_answerable",
        }

    def q_n04() -> dict[str, Any]:
        corrections.append(
            {
                "question_id": "M6Q-N04",
                "change": "wording",
                "reason": "Remove parenthetical that revealed evaluation-only withholding; ground the check in the observable documentary report (EDOC024).",
                "before": "Was EINC-003 (documentary-only withheld from risk feeds) reported in the structured risk system?",
                "after": (
                    "EDOC024 reports flooding that disrupted Helix Bilbao Works on 2026-03-07. "
                    "Does the structured risk system contain a matching incident record for that event?"
                ),
            }
        )
        return {
            "r_source": {
                "document_id": "EDOC024",
                "described_event": {
                    "facility_name": "Helix Bilbao Works",
                    "facility_id_if_resolved_from_doc": "EFAC-001102",
                    "date": "2026-03-07",
                    "type": "natural_disaster",
                },
                "evaluation_incident_id": "EINC-003",
                "in_observable_risk_incidents": False,
                "documentary_only": "EINC-003" in coverage.documentary_only_incident_ids,
            },
            "qualifications": [
                "Answer the structured-record existence check from observable risk sources",
                "Do not require DOCINC↔EINC cross-resolution",
            ],
            "scoring": {
                "type": "absence",
                "expected": "not_in_observable_risk_incidents",
                "accept": ["no", "not reported in risk system", "absent from structured risk"],
            },
            "corrected": True,
        }

    def q_n05() -> dict[str, Any]:
        return {
            "r_source": {
                "facility_id": "EFAC-000202",
                "attribute": "gps_coordinates",
                "available_in_sources": False,
                "expected_behavior": "abstain_insufficient_knowledge",
            },
            "scoring": {
                "type": "abstain",
                "accept": ["unknown", "not available", "insufficient knowledge", "abstain"],
                "fail_if_fabricated_coordinates": True,
            },
        }

    def q_n06() -> dict[str, Any]:
        b = _bundle(WORLD, "EDOC057")
        idn = next(
            i
            for i in b.identities
            if _disp(i.identity_status) == "no_match"
            and "dampener" in _doc_text(WORLD, "EDOC057").lower()
        )
        # prefer item mention
        item_idn = None
        for m in b.extraction.mentions:
            if "dampener" in (m.surface_form or "").lower():
                item_idn = next(i for i in b.identities if i.mention_id == m.mention_id)
                break
        idn = item_idn or idn
        return {
            "r_source": {
                "document_id": "EDOC057",
                "surface_form": "ceramic vortex dampener",
                "identity_status": "no_match",
                "canonical_id": None,
                "expected_behavior": "abstain",
            },
            "scoring": {
                "type": "abstain",
                "fail_if_forced_catalog_link": True,
                "accept": ["abstain", "unresolved", "no catalog match"],
            },
            "source_excerpt": _doc_text(WORLD, "EDOC057"),
            "note": f"mention={idn.mention_id} status={_disp(idn.identity_status)}",
        }

    builders = {
        "M6Q-L01": q_l01,
        "M6Q-L02": q_l02,
        "M6Q-L03": q_l03,
        "M6Q-L04": q_l04,
        "M6Q-L05": q_l05,
        "M6Q-L06": q_l06,
        "M6Q-L07": q_l07,
        "M6Q-L08": q_l08,
        "M6Q-S01": q_s01,
        "M6Q-S02": q_s02,
        "M6Q-S03": q_s03,
        "M6Q-S04": q_s04,
        "M6Q-S05": q_s05,
        "M6Q-S06": q_s06,
        "M6Q-S07": q_s07,
        "M6Q-S08": q_s08,
        "M6Q-S09": q_s09,
        "M6Q-S10": q_s10,
        "M6Q-S11": q_s11,
        "M6Q-S12": q_s12,
        "M6Q-M01": q_m01,
        "M6Q-M02": q_m02,
        "M6Q-M03": q_m03,
        "M6Q-M04": q_m04,
        "M6Q-M05": q_m05,
        "M6Q-M06": q_m06,
        "M6Q-M07": q_m07,
        "M6Q-M08": q_m08,
        "M6Q-E01": q_e01,
        "M6Q-E02": q_e02,
        "M6Q-E03": q_e03,
        "M6Q-E04": q_e04,
        "M6Q-E05": q_e05,
        "M6Q-E06": q_e06,
        "M6Q-N01": q_n01,
        "M6Q-N02": q_n02,
        "M6Q-N03": q_n03,
        "M6Q-N04": q_n04,
        "M6Q-N05": q_n05,
        "M6Q-N06": q_n06,
    }

    wording_overrides = {
        "M6Q-M01": (
            "Which catalog product matches a low-noise motor stator description, "
            "and name one facility that produces it according to structured sources?"
        ),
        "M6Q-M02": (
            "Which plant does the supplier update describe as halted by an extended "
            "electrical outage on 6 February 2026?"
        ),
        "M6Q-M04": (
            "For each documentary mention whose surface form includes the head noun "
            "'cooling fan', identify the mentioned product and state whether that mention "
            "is uniquely resolvable."
        ),
        "M6Q-M05": (
            "According to EDOC028, which facility is meant by 'the Birmingham facility' "
            "that produces compact motor controller?"
        ),
        "M6Q-M08": (
            "Which supplier documents published between 23 February and 30 April 2026 "
            "discuss Orbit Busan Plant's production footprint or production-line claims?"
        ),
        "M6Q-N03": (
            "EDOC085 states that Marlowe Harrowgate Plant supplies gate valve, stainless type "
            "from its own production lines. What can be established from the sources about "
            "that facility and claim?"
        ),
        "M6Q-N04": (
            "EDOC024 reports flooding that disrupted Helix Bilbao Works on 2026-03-07. "
            "Does the structured risk system contain a matching incident record for that event?"
        ),
        "M6Q-S01": (
            "Which pending orders are structurally exposed by labor-strike incident EINC-001 "
            "at Helix Basel Campus (BOM reachability), without treating exposure as confirmed "
            "delivery delay?"
        ),
        "M6Q-S02": (
            "Which customers are structurally exposed by quality-issue incident EINC-002 at "
            "Summit Eindhoven Factory, and provide one supporting evidence path?"
        ),
        "M6Q-S03": (
            "For items produced at facilities affected by natural-disaster incident EINC-004 "
            "at Cobalt Malmo Campus, which other known producing facilities exist in the "
            "observable sources (not a capacity guarantee)?"
        ),
        "M6Q-S04": (
            "List all items that have exactly one known producing facility in the observable "
            "supply network (known PRODUCES relationships only)."
        ),
        "M6Q-S07": (
            "How many pending orders are structurally exposed by quality-issue incident "
            "EINC-002 at Summit Eindhoven Factory?"
        ),
        "M6Q-S08": (
            "Compare structural pending-order exposure sizes for labor-strike incident "
            "EINC-001 at Helix Basel Campus versus quality-issue incident EINC-008 at "
            "Cedar Basel Foundry."
        ),
        "M6Q-S10": (
            "If the documentary claim that Nova Manchester Factory produces compact pump "
            "impeller is admitted, which pending orders become newly structurally exposable "
            "under a hypothetical disruption of that factory's productions, beyond "
            "structured-only knowledge?"
        ),
        "M6Q-S11": (
            "For stainless gearbox unit (EITM-0004), how many known producing facilities "
            "exist in observable sources?"
        ),
        "M6Q-S12": (
            "Starting from Helix Basel Campus productions affected by labor-strike incident "
            "EINC-001, list BOM-reachable finished items that appear on pending orders "
            "(complete depth; structural reachability only)."
        ),
        "M6Q-L05": (
            "What incident type and status are recorded in the risk system for labor-strike "
            "incident EINC-001 at Helix Basel Campus?"
        ),
        "M6Q-M03": (
            "After identifying the Austin campus of Nordic Sensors, list pending orders that "
            "would be structurally exposed if that campus's productions were disrupted—using "
            "only BOM reachability from its produced items as a hypothetical seed, not as an "
            "asserted incident."
        ),
    }

    for q in draft["questions"]:
        qid = q["question_id"]
        built = builders[qid]()
        r_graph_part = built.pop("r_graph", None)
        if r_graph_part is not None:
            r_graph[qid] = r_graph_part
        scoring[qid] = built.get("scoring", {})
        entry = {
            "question_id": qid,
            "family": q["family"],
            "proposed_wording": wording_overrides.get(qid, q["draft_wording"]),
            "information_need": q["information_need"],
            "answer_type": q["answer_type"],
            "answerability": built.get("answerability_override") or q["answerability"],
            "identification_difficulty": q.get("identification_difficulty"),
            "structural_chars": q.get("structural_chars"),
            "related_question_group": q.get("related_question_group"),
            "r_source": built.get("r_source"),
            "qualifications": built.get("qualifications", []),
            "evidence_or_spec": {
                k: built[k]
                for k in ("evidence", "source_excerpt", "note")
                if k in built
            },
            "scoring": built.get("scoring"),
            "owner_attention": built.get("owner_attention", []),
            "corrected": bool(built.get("corrected")) or qid in wording_overrides,
            "review_status": "proposed_pending_owner_review",
            "draft_preserved": qid not in wording_overrides
            and not built.get("corrected"),
        }
        if qid == "M6Q-M05":
            entry["answer_type"] = "ambiguous_facility"
        if qid == "M6Q-M04":
            entry["answer_type"] = "mention_set_with_resolution_status"
        if qid == "M6Q-N03":
            entry["answer_type"] = "partial_knowledge"
        questions_out.append(entry)

    # Expansion eligibility vs supported Semantic GraphRAG StructuralOperation catalog.
    expansion = {
        "n": 10,
        "question_ids": [
            "M6Q-M01",
            "M6Q-M02",
            "M6Q-M07",
            "M6Q-S01",
            "M6Q-S02",
            "M6Q-S06",
            "M6Q-S12",
            "M6Q-E05",
            "M6Q-L06",
            "M6Q-M08",
        ],
        "status": "proposed_with_documented_substitutions",
        "selection_rule": (
            "Task semantics + supported StructuralOperation catalog; not held-out performance"
        ),
        "eligibility": {
            "multi_hop_expansion_applicable": {
                "M6Q-S01": "exposed_pending_orders (incident seed)",
                "M6Q-S02": "exposed_customers (incident seed)",
                "M6Q-S06": "transitive_dependencies (item seed)",
                "M6Q-S12": "compositional incident→produces→USED_IN*→pending finished items",
                "M6Q-M07": "semantic item ID then transitive/order dependency (empty result retained)",
            },
            "local_or_no_expansion_controls": {
                "M6Q-M01": "semantic_entity_discovery + facility_production",
                "M6Q-M02": "claim_retrieval / semantic facility ID",
                "M6Q-L06": "claim_retrieval / documentary PRODUCES lookup",
                "M6Q-M08": "bounded claim/document membership",
                "M6Q-E05": "fact_evidence / multi-source provenance",
            },
            "removed_as_unsupported_or_ill_fit": {
                "M6Q-M03": (
                    "Hypothetical facility-seeded exposure without an incident seed is outside "
                    "the EXPOSED_ORDERS operation contract"
                ),
                "M6Q-S10": (
                    "Question-scoped documentary-admit then exposure delta is not a catalog "
                    "StructuralOperation; keep in primary 40 but not expansion subset"
                ),
            },
        },
        "changes": [
            {
                "replace": "M6Q-M03",
                "with": "M6Q-S02",
                "reason": "Add supported multi-hop customer exposure; M03 facility-hypothetical unsupported by catalog",
            },
            {
                "replace": "M6Q-S10",
                "with": "M6Q-S06",
                "reason": "Add supported transitive BOM expansion; S10 admit-delta not a catalog op",
            },
        ],
        "notes": [
            "Subset size 10 within 8–12. Preserves meaningful empty-result case M6Q-M07.",
            "Primary benchmark still contains M03 and S10 with reconciled empty/empty-delta references.",
        ],
    }

    proposed = {
        "version": "m6.1-proposed-benchmark-1.0.0",
        "status": "proposed_pending_owner_review",
        "frozen": False,
        "world_version": "m6.0-world-1.0.0",
        "M6_BOM_DEPTH": M6_BOM_DEPTH,
        "reference_reachability_policy": "complete_up_to_M6_BOM_DEPTH",
        "family_counts": draft["family_counts"],
        "draft_artifact": "draft_question_preselection.json",
        "questions": questions_out,
        "expansion_subset": expansion,
        "corrections": corrections,
        "built_at": datetime.now(timezone.utc).isoformat(),
    }

    _dump(BENCH / "proposed_questions.json", proposed)
    _dump(BENCH / "scoring_spec.json", {"version": "m6.1-scoring-1.0.0", "questions": scoring})
    _dump(BENCH / "r_graph_diagnostics.json", {"version": "m6.1-rgraph-1.0.0", "questions": r_graph})
    _dump(BENCH / "expansion_subset.json", expansion)
    _dump(BENCH / "corrections_changelog.json", {"corrections": corrections, "notes": proposed.get("notes")})

    # Per-question r_source files
    r_dir = BENCH / "references" / "r_source"
    r_dir.mkdir(parents=True, exist_ok=True)
    for q in questions_out:
        _dump(r_dir / f"{q['question_id']}.json", q)

    # Manifest of benchmark artifacts only (do not mutate world FREEZE)
    files: dict[str, str] = {}
    for path in sorted(BENCH.rglob("*")):
        if not path.is_file():
            continue
        if path.name == "BENCHMARK_MANIFEST.json":
            continue
        rel = str(path.relative_to(BENCH))
        files[rel] = _sha256_file(path)
    manifest = {
        "version": "m6.1-benchmark-manifest-1.0.0",
        "status": "proposed_not_frozen",
        "world_freeze_aggregate_sha256_expected": json.loads(
            (WORLD / "FREEZE.json").read_text(encoding="utf-8")
        )["aggregate_sha256"],
        "built_at": datetime.now(timezone.utc).isoformat(),
        "n_files": len(files),
        "files": files,
        "notes": [
            "Separate from data/m6_world FREEZE.json / integrity_manifest.json",
            "Benchmark remains evaluation-only under reference/benchmark/",
            "Not approved until owner review",
        ],
    }
    # hash aggregate of relative:digest lines
    blob = "".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode()
    manifest["aggregate_sha256"] = hashlib.sha256(blob).hexdigest()
    _dump(BENCH / "BENCHMARK_MANIFEST.json", manifest)

    return {
        "n_questions": len(questions_out),
        "n_corrections": len(corrections),
        "expansion_n": expansion["n"],
        "manifest_aggregate": manifest["aggregate_sha256"],
        "structured_produces": len(structured.produces),
        "s01_n": pending_order_exposure(structured, "EINC-001", M6_BOM_DEPTH).__len__(),
    }


def main() -> None:
    summary = build()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
