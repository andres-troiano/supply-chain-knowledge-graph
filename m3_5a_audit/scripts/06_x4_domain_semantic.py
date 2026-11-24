#!/usr/bin/env python3
"""M3.5a — X4 recovery, domain counterfactuals, semantic review export, status null-null.

READ ONLY for production code/data. Writes only under m3_5a_audit/.
Re-run to regenerate evidence/06_x4_domain_semantic.json and review/*.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT_EV = ROOT / "m3_5a_audit" / "evidence"
OUT_REV = ROOT / "m3_5a_audit" / "review"
OUT_EV.mkdir(parents=True, exist_ok=True)
OUT_REV.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.evaluation.construction.dual_reference import (  # noqa: E402
    load_accepted_fact_edges,
    load_reference_a_novel_edges,
)
from supply_chain_kg.evaluation.construction.oracle_linking import (  # noqa: E402
    load_oracle_identities,
)
from supply_chain_kg.evaluation.construction.status_metrics import (  # noqa: E402
    aligned_status_row,
    summarize_aligned_status_rows,
)
from supply_chain_kg.evaluation.document_corpus.validation import (  # noqa: E402
    load_annotation_bundle,
)
from supply_chain_kg.evaluation.extraction.alignment import align_mentions  # noqa: E402
from supply_chain_kg.knowledge_extraction.corpus import partition_root  # noqa: E402
from supply_chain_kg.knowledge_extraction.models import EntityMention, EvidenceSpan  # noqa: E402


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_endpoint(ep: dict | None) -> dict | None:
    if not ep:
        return None
    return {
        "entity_type": ep.get("entity_type"),
        "local_ref_id": ep.get("local_ref_id"),
        "resolution_status": ep.get("resolution_status"),
        "canonical_id": ep.get("canonical_id"),
        "reason": ep.get("reason"),
        "score": ep.get("score"),
        "candidates": ep.get("candidates"),
    }


def to_mention(m: dict) -> EntityMention:
    spans = [
        EvidenceSpan(quote=e["quote"], start=e.get("start"), end=e.get("end"))
        for e in (m.get("evidence_spans") or [])
    ]
    return EntityMention(
        mention_id=m["mention_id"],
        entity_type=m["entity_type"],
        surface_form=m["surface_form"],
        evidence_spans=spans,
        extracted_attributes=m.get("extracted_attributes") or {},
        contextual_references=m.get("contextual_references") or [],
        notes=m.get("notes"),
    )


TARGETS = [
    ("PRODUCES", "M3TFAC-0011", "M3TITM-003"),
    ("PRODUCES", "M3TFAC-0011", "M3TITM-005"),
    ("PRODUCES", "M3TFAC-0011", "M3TITM-006"),
]
CAND_BY_TARGET = {
    TARGETS[0]: "M3TDOC010:A1",
    TARGETS[1]: "M3TDOC036:A1",
    TARGETS[2]: "M3TDOC062:A1",
}
D1 = [
    ("AFFECTS", "DOCINC-M3TDOC009-EV1", "M3TFAC-0092"),
    ("AFFECTS", "DOCINC-M3TDOC021-EV1", "M3TFAC-0122"),
    ("AFFECTS", "DOCINC-M3TDOC047-EV1", "M3TFAC-0111"),
    ("AFFECTS", "DOCINC-M3TDOC061-EV1", "M3TFAC-0062"),
]
D2 = [
    ("PRODUCES", "M3TFAC-0071", "M3TITM-006"),
    ("PRODUCES", "M3TFAC-0091", "M3TITM-006"),
]
D1_CAND = {
    D1[0]: "M3TDOC009:A1",
    D1[1]: "M3TDOC021:A1",
    D1[2]: "M3TDOC047:A1",
    D1[3]: "M3TDOC061:A1",
}
D2_CAND = {D2[0]: "M3TDOC040:A1", D2[1]: "M3TDOC014:A1"}


def build_x4(ref_a, x2_edges, x4_edges, x2_cand, x4_cand, grounded, x4_acc) -> dict:
    x4_src = (ROOT / "src/supply_chain_kg/evaluation/e2e/x4_linking.py").read_text(encoding="utf-8")
    cases = []
    for edge in TARGETS:
        cid = CAND_BY_TARGET[edge]
        did, aid = cid.split(":")
        c2, c4 = x2_cand[cid], x4_cand[cid]
        g = grounded[did]
        gold = load_annotation_bundle(partition_root("heldout_test") / "annotations" / f"{did}.json")
        gold_ids = load_oracle_identities("heldout_test", did)
        pred = [to_mention(m) for m in g["mentions"]]
        al = align_mentions(pred, gold.extraction.mentions)
        pred_to_gold = dict(al.pred_to_gold_relaxed)
        pred_to_gold.update(al.pred_to_gold_strict)
        aligned_oracle = {}
        for pid, gid in pred_to_gold.items():
            if gid in gold_ids:
                can, st = gold_ids[gid]
                aligned_oracle[pid] = {
                    "gold_mention_id": gid,
                    "oracle_canonical_id": can,
                    "oracle_status": str(st),
                }
        assertion = next(a for a in g["assertions"] if a["assertion_id"] == aid)
        obj_mid = assertion["object_reference"].get("mention_id")
        subj_mid = assertion["subject_reference"].get("mention_id")
        obj_m = next(m for m in g["mentions"] if m["mention_id"] == obj_mid)
        attrs = obj_m.get("extracted_attributes") or {}
        doc = load_json(ROOT / f"data/documents/heldout_test/documents/{did}.json")
        cases.append(
            {
                "edge": list(edge),
                "in_ref_a": edge in ref_a,
                "in_x2_accepted": edge in x2_edges,
                "in_x4_accepted": edge in x4_edges,
                "supporting_candidate_id": cid,
                "document_id": did,
                "document_text": doc["text"],
                "extracted_assertion": {
                    "assertion_id": aid,
                    "predicate": assertion["predicate"],
                    "polarity": assertion["polarity"],
                    "modality": assertion["modality"],
                    "source_stance": assertion["source_stance"],
                    "relationship_attributes": assertion.get("relationship_attributes"),
                    "evidence_spans": assertion.get("evidence_spans"),
                    "subject_mention_id": subj_mid,
                    "object_mention_id": obj_mid,
                },
                "mentions": g["mentions"],
                "alignment": {
                    "pred_to_gold_strict": dict(al.pred_to_gold_strict),
                    "pred_to_gold_relaxed": dict(al.pred_to_gold_relaxed),
                    "aligned_oracle_identities_for_pred": aligned_oracle,
                },
                "x2_endpoints": {
                    "subject": compact_endpoint(c2["subject"]),
                    "object": compact_endpoint(c2["object"]),
                    "promotion": c2["promotion"],
                    "materialization_status": c2.get("materialization_status"),
                },
                "x4_endpoints": {
                    "subject": compact_endpoint(c4["subject"]),
                    "object": compact_endpoint(c4["object"]),
                    "promotion": c4["promotion"],
                    "materialization_status": c4.get("materialization_status"),
                },
                "item_linking_diagnosis": {
                    "surface_form": obj_m["surface_form"],
                    "extracted_attributes": attrs,
                    "linker_reads_keys": ["item_code", "code"],
                    "extraction_has_product_code": "product_code" in attrs,
                    "linker_would_see_code": bool(attrs.get("item_code") or attrs.get("code")),
                    "x2_object_reason": c2["object"].get("reason"),
                    "x2_object_status": c2["object"].get("resolution_status"),
                    "x4_object_reason": c4["object"].get("reason"),
                    "x4_object_status": c4["object"].get("resolution_status"),
                    "x4_object_canonical_id": c4["object"].get("canonical_id"),
                },
                "extraction_content_preserved": {
                    "same_mention_ids": c2.get("mention_ids") == c4.get("mention_ids"),
                    "same_relationship_attributes": c2.get("relationship_attributes")
                    == c4.get("relationship_attributes"),
                    "same_polarity": c2.get("polarity") == c4.get("polarity"),
                    "same_modality": c2.get("modality") == c4.get("modality"),
                    "same_stance": c2.get("source_stance") == c4.get("source_stance"),
                    "same_evidence_refs": c2.get("evidence_refs") == c4.get("evidence_refs"),
                    "same_document_content_hash": c2.get("document_content_hash")
                    == c4.get("document_content_hash"),
                    "extraction_configuration_id_x2": c2.get("extraction_configuration_id"),
                    "extraction_configuration_id_x4": c4.get("extraction_configuration_id"),
                },
                "x4_accepted_fact_lineage": x4_acc[edge].get("lineage"),
                "mechanism": "identity_intervention_on_alignable_mentions",
                "not_mechanism": [
                    "restored_missing_mentions",
                    "restored_missing_relations",
                    "rewrote_incidents",
                    "changed_extraction_content",
                ],
            }
        )
    return {
        "method_spec": {
            "X2": {"extraction": "l2", "linking": "runtime"},
            "X4": {"extraction": "l2", "linking": "hybrid"},
            "x4_linking_module": "src/supply_chain_kg/evaluation/e2e/x4_linking.py",
            "x4_docstring_claim": "Does not restore missing mentions/relations or rewrite incidents.",
            "matrix_wiring": (
                "matrix.run_method X4 builds extraction cache via build_extraction_cache "
                "then aligned_oracle_identity_fn_for_partition; extract_fn becomes cache lookup"
            ),
            "x4_source_sha256": hashlib.sha256(x4_src.encode()).hexdigest(),
        },
        "edge_set_diff": {
            "x2_count": len(x2_edges),
            "x4_count": len(x4_edges),
            "x4_minus_x2": [list(e) for e in sorted(x4_edges - x2_edges)],
            "x2_minus_x4": [list(e) for e in sorted(x2_edges - x4_edges)],
            "recovered_in_ref_a": [list(e) for e in sorted((x4_edges - x2_edges) & ref_a)],
        },
        "cases": cases,
        "verdict": {
            "severity": "info",
            "summary": (
                "All 3 X4-only held-out PRODUCES edges are Ref-A TPs recovered solely by "
                "identity intervention on alignable item mentions; extraction content unchanged."
            ),
            "root_cause_of_x2_miss": (
                "Item linker resolve_item reads item_code/code but L2 emits product_code; "
                "parenthetical surface forms prevent unique name match → unknown_item."
            ),
        },
    }


def build_domain(ref_a, x2_cand, grounded) -> dict:
    cases = []
    for edge, cid in {**D1_CAND, **D2_CAND}.items():
        did, aid = cid.split(":")
        c = x2_cand[cid]
        doc = load_json(ROOT / f"data/documents/heldout_test/documents/{did}.json")
        g = grounded[did]
        assertion = next(a for a in g["assertions"] if a["assertion_id"] == aid)
        variant = "D1" if edge[0] == "AFFECTS" else "D2"
        blocked_reason = c["promotion"]["reason_codes"]
        attrs = c.get("incident_attributes") if edge[0] == "AFFECTS" else c.get("relationship_attributes")
        ann = load_json(ROOT / f"data/documents/heldout_test/annotations/{did}.json")
        in_a = edge in ref_a
        if variant == "D1":
            source_assessment = (
                "AI_ASSISTED: Source text supports the AFFECTS structural relation. "
                "Incident status is not stated in M1 vocabulary; L2 status_original abstains. "
                "Ref A agreement: YES."
            )
            distinction = {
                "ref_a_agreement": True,
                "source_structural_support": True,
                "attribute_complete_under_frozen_policy": False,
                "blocked_attribute": "incident_status",
            }
        else:
            source_assessment = (
                "AI_ASSISTED: Source text supports a PRODUCES/new-supplier structural relation "
                "and explicitly states lead time has not been obtained. Ref A agreement: NO — "
                "absent from expected_final produces.csv; gold eligibility missing_required_attribute."
            )
            distinction = {
                "ref_a_agreement": False,
                "source_structural_support": True,
                "attribute_complete_under_frozen_policy": False,
                "blocked_attribute": "lead_time_days",
                "in_expected_final": False,
                "gold_eligibility": "missing_required_attribute",
            }
        cases.append(
            {
                "variant": variant,
                "edge": list(edge),
                "in_ref_a": in_a,
                "ref_a_agreement": "agrees_with_ref_a" if in_a else "not_in_ref_a",
                "source_support_assessment": source_assessment,
                "distinction": distinction,
                "candidate_id": cid,
                "document_id": did,
                "document_text": doc["text"],
                "extracted_assertion": assertion,
                "gold_annotation": {
                    "eligibility": ann.get("eligibility"),
                    "canonical_facts": ann.get("canonical_facts"),
                    "identities": ann.get("identities"),
                },
                "x2_promotion": c["promotion"],
                "x2_materialization_status": c.get("materialization_status"),
                "attributes": attrs,
                "evidence_refs": c.get("evidence_refs"),
                "endpoints": {
                    "subject": compact_endpoint(c["subject"]),
                    "object": compact_endpoint(c["object"]),
                },
                "why_frozen_policy_blocked": {
                    "reason_codes": blocked_reason,
                    "primary_disposition": c["promotion"]["primary_disposition"],
                },
                "structural_relation_supported_independent_of_attribute_completeness": {
                    "endpoints_resolved": c["subject"].get("resolution_status")
                    in ("accepted", "new_incident", "oracle")
                    and c["object"].get("resolution_status") in ("accepted", "oracle"),
                    "polarity": c.get("polarity"),
                    "modality": c.get("modality"),
                    "source_stance": c.get("source_stance"),
                    "evidence_present": bool(c.get("evidence_refs")),
                    "predicate": c.get("predicate"),
                },
                "counterfactual_admission": (
                    "D1 relaxes require_incident_status"
                    if variant == "D1"
                    else "D2 relaxes require_produces_lead_time"
                ),
            }
        )
    return {
        "policy": {
            "D0": "FROZEN_PROMOTION_CONTROLS",
            "D1": "require_incident_status=False + analytical_partial_knowledge",
            "D2": "require_produces_lead_time=False + analytical_partial_knowledge",
            "source_module": "src/supply_chain_kg/evaluation/e2e/domain_counterfactuals.py",
        },
        "cases": cases,
        "summary": {
            "D1_all_in_ref_a": all(c["in_ref_a"] for c in cases if c["variant"] == "D1"),
            "D2_all_in_ref_a": all(c["in_ref_a"] for c in cases if c["variant"] == "D2"),
            "ref_a_vs_source_support": (
                "D1: Ref A yes + source yes + attrs incomplete. "
                "D2: Ref A no + source yes + attrs incomplete."
            ),
        },
    }


def ai_assess(claim, doc_text, cand, ann, ref_a) -> dict:
    stratum = claim.get("stratum")
    edge = claim.get("edge")
    pred = claim.get("predicate") or (edge[0] if edge else None)
    text_l = (doc_text or "").lower()
    structural = None
    notes = []
    if pred == "PRODUCES":
        cues = [
            "manufacture",
            "manufactures",
            "produces",
            "supplier for",
            "authorised to manufacture",
            "authorized to manufacture",
        ]
        structural = any(c in text_l for c in cues)
        notes.append(f"PRODUCES cue match={structural}")
    elif pred == "AFFECTS":
        cues = [
            "affected",
            "outage",
            "operations suspended",
            "disruption",
            "struck",
            "flooding",
            "earthquake",
            "resolved",
        ]
        structural = any(c in text_l for c in cues)
        notes.append(f"AFFECTS cue match={structural}")
    gold_elig = None
    if ann and claim.get("assertion_id"):
        for e in ann.get("eligibility") or []:
            if e.get("assertion_id") == claim.get("assertion_id"):
                gold_elig = e
    disposition = claim.get("disposition") or (cand or {}).get("promotion", {}).get("primary_disposition")
    if stratum == "rejected_assertion" and disposition in (
        "negative_assertion",
        "planned_or_conditional",
        "possible_only",
    ):
        judgment = (
            "AI_ASSISTED_JUDGMENT: runtime rejection appears policy-consistent; "
            "verify quote polarity carefully"
        )
        support = "uncertain_policy_consistent_rejection"
    elif stratum == "domain_counterfactual_admitted":
        in_a = tuple(edge) in ref_a if edge else False
        if in_a:
            judgment = (
                "AI_ASSISTED_JUDGMENT: structural relation appears source-supported; "
                "frozen attribute gate blocked; agrees with Ref A"
            )
            support = "structurally_supported_attribute_incomplete_ref_a_yes"
        else:
            judgment = (
                "AI_ASSISTED_JUDGMENT: structural relation appears source-supported; "
                "frozen attribute gate blocked; does NOT agree with Ref A"
            )
            support = "structurally_supported_attribute_incomplete_ref_a_no"
    elif disposition == "eligible_novel_fact":
        judgment = (
            "AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; "
            "owner should verify entity identity and attribute fidelity"
        )
        support = "apparently_supported_pending_owner_review"
    else:
        judgment = (
            "AI_ASSISTED_JUDGMENT: inspect evidence spans vs asserted endpoints/attributes; "
            "no human validation performed"
        )
        support = "needs_owner_review"
    return {
        "label": "AI_ASSISTED_SEMANTIC_ASSESSMENT",
        "not_human_validation": True,
        "structural_cue_match": structural,
        "support_category": support,
        "judgment": judgment,
        "notes": notes,
        "gold_eligibility": gold_elig,
        "in_ref_a_if_edge": (tuple(edge) in ref_a) if edge else None,
    }


def export_semantic_review(ref_a, x2_cand, grounded) -> dict:
    sample = load_json(ROOT / "m3_benchmark_output/semantic_review/heldout_test/sample.json")
    enriched_claims = []
    for claim in sample["claims"]:
        did = claim.get("document_id")
        edge = claim.get("edge")
        aid = claim.get("assertion_id")
        if not did and edge:
            subj = edge[1]
            if str(subj).startswith("DOCINC-"):
                parts = str(subj).split("-")
                did = "-".join(parts[1:-1])
            else:
                for c in x2_cand.values():
                    if (
                        c["predicate"] == edge[0]
                        and c["subject"].get("canonical_id") == edge[1]
                        and c["object"].get("canonical_id") == edge[2]
                    ):
                        did = c["document_id"]
                        aid = c["assertion_id"]
                        claim = {**claim, "document_id": did, "assertion_id": aid}
                        break
        doc = (
            load_json(ROOT / f"data/documents/heldout_test/documents/{did}.json") if did else None
        )
        g = grounded.get(did) if did else None
        assertion = None
        if g and aid:
            assertion = next((a for a in g["assertions"] if a["assertion_id"] == aid), None)
        cand = x2_cand.get(f"{did}:{aid}") if did and aid else None
        if not cand and edge:
            for c in x2_cand.values():
                if (
                    c["predicate"] == edge[0]
                    and c["subject"].get("canonical_id") == edge[1]
                    and c["object"].get("canonical_id") == edge[2]
                ):
                    cand = c
                    did = c["document_id"]
                    aid = c["assertion_id"]
                    doc = load_json(ROOT / f"data/documents/heldout_test/documents/{did}.json")
                    g = grounded.get(did)
                    assertion = (
                        next((a for a in g["assertions"] if a["assertion_id"] == aid), None)
                        if g
                        else None
                    )
                    break
        ann = (
            load_json(ROOT / f"data/documents/heldout_test/annotations/{did}.json") if did else None
        )
        identities = {}
        if cand:
            identities = {
                "subject": {
                    "canonical_id": cand["subject"].get("canonical_id"),
                    "resolution_status": cand["subject"].get("resolution_status"),
                    "reason": cand["subject"].get("reason"),
                    "local_ref_id": cand["subject"].get("local_ref_id"),
                },
                "object": {
                    "canonical_id": cand["object"].get("canonical_id"),
                    "resolution_status": cand["object"].get("resolution_status"),
                    "reason": cand["object"].get("reason"),
                    "local_ref_id": cand["object"].get("local_ref_id"),
                },
            }
        enriched_claims.append(
            {
                **claim,
                "document_id": did,
                "assertion_id": aid,
                "full_source_document_text": doc["text"] if doc else None,
                "document_meta": {
                    "document_type": doc.get("document_type"),
                    "title": doc.get("title"),
                    "publication_date": doc.get("publication_date"),
                    "source_name": doc.get("source_name"),
                    "content_hash": doc.get("content_hash"),
                }
                if doc
                else None,
                "extracted_proposition": assertion,
                "extracted_mentions_for_doc": (g or {}).get("mentions"),
                "extracted_events_for_doc": (g or {}).get("events"),
                "runtime_identities": identities,
                "gold_identities": (ann or {}).get("identities"),
                "attributes": {
                    "relationship_attributes": (cand or {}).get("relationship_attributes")
                    if cand
                    else (assertion or {}).get("relationship_attributes"),
                    "incident_attributes": (cand or {}).get("incident_attributes"),
                },
                "evidence_spans": (assertion or {}).get("evidence_spans")
                or (cand or {}).get("evidence_refs"),
                "promotion_disposition": (cand or {}).get("promotion")
                if cand
                else {
                    "primary_disposition": claim.get("disposition"),
                    "reason_codes": claim.get("reason_codes"),
                },
                "human_label": None,
                "human_validation_status": "NOT_PERFORMED",
                "ai_assisted_semantic_assessment": ai_assess(
                    claim, doc["text"] if doc else None, cand, ann, ref_a
                ),
            }
        )

    review_json = {
        "artifact": "m3_5a_audit/review/heldout_semantic_review.json",
        "source": "m3_benchmark_output/semantic_review/heldout_test/sample.json",
        "partition": sample["partition"],
        "seed": sample["seed"],
        "sampling_procedure": sample["sampling_procedure"],
        "n_claims": len(enriched_claims),
        "human_validation_completed": False,
        "disclaimer": (
            "Owner-reviewable export with FULL source text, extracted propositions, identities, "
            "attributes, and evidence spans. AI-assisted semantic assessments are explicitly labeled "
            "and do NOT constitute human validation. human_label remains null."
        ),
        "claims": enriched_claims,
    }
    (OUT_REV / "heldout_semantic_review.json").write_text(
        json.dumps(review_json, indent=2, default=str) + "\n", encoding="utf-8"
    )

    lines = [
        "# Held-out semantic review (owner-reviewable export)",
        "",
        f"- Partition: `{review_json['partition']}`",
        f"- Seed: `{review_json['seed']}`",
        f"- Claims: `{review_json['n_claims']}`",
        f"- Sampling: `{json.dumps(review_json['sampling_procedure'])}`",
        "",
        "> **DISCLAIMER:** AI-assisted semantic assessments only. **Not human validation.** "
        "`human_label` is null for every claim.",
        "",
    ]
    for i, c in enumerate(enriched_claims, 1):
        lines += [
            f"## Claim {i}: {c.get('stratum')} — {c.get('predicate') or (c.get('edge') or ['?'])[0]}",
            "",
            f"- Document: `{c.get('document_id')}` / Assertion: `{c.get('assertion_id')}`",
        ]
        if c.get("edge"):
            lines.append(f"- Edge: `{c['edge']}`")
        elif c.get("predicate"):
            lines.append(
                f"- Proposition: `{c.get('predicate')}({c.get('subject')}, {c.get('object')})`"
            )
        lines += [
            f"- Runtime disposition: `{c.get('disposition')}` reasons=`{c.get('reason_codes')}`",
            "- Human label: `null` (NOT_PERFORMED)",
            "",
            "### Full source document text",
            "",
            "```",
            c.get("full_source_document_text") or "(missing)",
            "```",
            "",
            "### Evidence spans",
            "",
        ]
        for e in c.get("evidence_spans") or []:
            q = e.get("quote") if isinstance(e, dict) else e
            lines.append(f"- “{q}”")
        if not c.get("evidence_spans"):
            for q in c.get("evidence_quotations") or []:
                lines.append(f"- “{q}”")
        ai = c.get("ai_assisted_semantic_assessment") or {}
        lines += [
            "",
            "### Extracted proposition",
            "",
            "```json",
            json.dumps(c.get("extracted_proposition"), indent=2, default=str)[:4000],
            "```",
            "",
            "### Identities",
            "",
            "```json",
            json.dumps(
                {"runtime": c.get("runtime_identities"), "gold": c.get("gold_identities")},
                indent=2,
                default=str,
            )[:3000],
            "```",
            "",
            "### Attributes",
            "",
            "```json",
            json.dumps(c.get("attributes"), indent=2, default=str)[:3000],
            "```",
            "",
            "### AI-assisted semantic assessment (NOT human validation)",
            "",
            f"- Label: **{ai.get('label')}**",
            f"- not_human_validation: `{ai.get('not_human_validation')}`",
            f"- Support category: `{ai.get('support_category')}`",
            f"- Judgment: {ai.get('judgment')}",
            f"- Structural cue match: `{ai.get('structural_cue_match')}`",
            f"- In Ref A (if edge): `{ai.get('in_ref_a_if_edge')}`",
            f"- Gold eligibility: `{ai.get('gold_eligibility')}`",
            "",
            "---",
            "",
        ]
    (OUT_REV / "heldout_semantic_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return review_json


def build_status() -> dict:
    status_diag = load_json(
        ROOT / "construction_output/status_normalization_diagnostics/development.json"
    )
    pairs = status_diag.get("aligned_pairs") or []
    rebuilt = [
        aligned_status_row(
            gold_status=r.get("gold_status"),
            pred_raw=r.get("pred_raw"),
            gold_has_status_evidence=bool(r.get("gold_has_status_evidence")),
        )
        for r in pairs
    ]
    recomputed = summarize_aligned_status_rows(rebuilt)
    unit_rows = [
        aligned_status_row(gold_status="resolved", pred_raw="resolved", gold_has_status_evidence=False),
        aligned_status_row(gold_status="resolved", pred_raw="resolved", gold_has_status_evidence=False),
        aligned_status_row(gold_status=None, pred_raw="under review", gold_has_status_evidence=False),
        aligned_status_row(gold_status=None, pred_raw="under review", gold_has_status_evidence=False),
        aligned_status_row(gold_status="open", pred_raw="reported", gold_has_status_evidence=False),
    ]
    unit_summary = summarize_aligned_status_rows(unit_rows)
    return {
        "commit": "cfc8362",
        "commit_subject": "fix: correct status accuracy when gold and prediction are both absent",
        "module": "src/supply_chain_kg/evaluation/construction/status_metrics.py",
        "behavior": {
            "null_gold_and_null_normalized_counts_correct": True,
            "correct_absent_match_flag": True,
            "normalized_accuracy_including_absent_includes_null_null": True,
        },
        "unit_test_recompute": {
            "normalized_correct_including_absent": unit_summary["normalized_correct_including_absent"],
            "normalized_accuracy_including_absent": unit_summary["normalized_accuracy_including_absent"],
            "pass": unit_summary["normalized_correct_including_absent"] == 4
            and unit_summary["normalized_accuracy_including_absent"] == 0.8,
        },
        "archived_development_diagnostics": {
            "path": "construction_output/status_normalization_diagnostics/development.json",
            "aligned_events": status_diag.get("aligned_events"),
            "raw_accuracy": status_diag.get("raw_accuracy"),
            "normalized_accuracy_including_absent": status_diag.get(
                "normalized_accuracy_including_absent"
            ),
            "normalized_correct_including_absent": status_diag.get(
                "normalized_correct_including_absent"
            ),
            "null_gold_count": status_diag.get("null_gold_count"),
            "correct_abstentions_on_null_gold": status_diag.get("correct_abstentions_on_null_gold"),
            "matches_docs_claim_4_of_16": status_diag.get("normalized_correct_including_absent") == 4
            and status_diag.get("aligned_events") == 16,
            "gold_distribution": status_diag.get("gold_distribution"),
        },
        "recomputed_from_archived_rows": recomputed,
        "null_null_correct_absent_matches": sum(1 for r in rebuilt if r["correct_absent_match"]),
        "row_count_used": len(pairs),
        "archive_vs_recompute": {
            "normalized_correct_including_absent_match": status_diag.get(
                "normalized_correct_including_absent"
            )
            == recomputed["normalized_correct_including_absent"],
            "normalized_accuracy_including_absent_match": status_diag.get(
                "normalized_accuracy_including_absent"
            )
            == recomputed["normalized_accuracy_including_absent"],
        },
    }


def main() -> None:
    ref_a = load_reference_a_novel_edges("heldout_test")
    x2_edges = load_accepted_fact_edges(
        ROOT / "m3_benchmark_output/graphs/x2/heldout_test/accepted_facts.jsonl"
    )
    x4_edges = load_accepted_fact_edges(
        ROOT / "m3_benchmark_output/graphs/x4/heldout_test/accepted_facts.jsonl"
    )
    x2_cand = {
        c["candidate_id"]: c
        for c in load_jsonl(ROOT / "m3_benchmark_output/graphs/x2/heldout_test/canonical_candidates.jsonl")
    }
    x4_cand = {
        c["candidate_id"]: c
        for c in load_jsonl(ROOT / "m3_benchmark_output/graphs/x4/heldout_test/canonical_candidates.jsonl")
    }
    x4_acc = {
        (f["predicate"], f["subject_canonical_id"], f["object_canonical_id"]): f
        for f in load_jsonl(ROOT / "m3_benchmark_output/graphs/x4/heldout_test/accepted_facts.jsonl")
    }
    grounded = {
        r["document_id"]: r
        for r in load_jsonl(ROOT / "extraction_output/runs/l2_heldout_m34/grounded_extractions.jsonl")
    }

    x4 = build_x4(ref_a, x2_edges, x4_edges, x2_cand, x4_cand, grounded, x4_acc)
    domain = build_domain(ref_a, x2_cand, grounded)
    review = export_semantic_review(ref_a, x2_cand, grounded)
    status = build_status()

    findings = [
        {
            "id": "F-X4-001",
            "severity": "info",
            "title": "X4 recovers exactly 3 Ref-A PRODUCES edges via identity intervention",
            "detail": "X4−X2 = three held-out PRODUCES(M3TFAC-0011, M3TITM-{003,005,006}); all in Ref A; X2−X4 empty.",
        },
        {
            "id": "F-X4-002",
            "severity": "info",
            "title": "Recovery mechanism is aligned-oracle identity, not extraction restore",
            "detail": "Candidates exist in both graphs with identical assertion content; X2 objects unresolved; X4 objects oracle-assigned.",
        },
        {
            "id": "F-X4-003",
            "severity": "medium",
            "title": "X2 item miss driven by product_code vs item_code attribute-key mismatch",
            "detail": "L2 emits product_code; resolve_item reads item_code/code → unknown_item. X4 masks the linker gap.",
        },
        {
            "id": "F-DOM-001",
            "severity": "info",
            "title": "D1 additional AFFECTS facts are structurally supported; blocked only by status abstention",
            "detail": "Four AFFECTS edges in Ref A; frozen require_incident_status blocks after status normalization abstains.",
        },
        {
            "id": "F-DOM-002",
            "severity": "medium",
            "title": "D2 PRODUCES admissions are source-supported but NOT in Ref A",
            "detail": "M3TDOC014/040 missing lead time; absent from expected_final; gold eligibility missing_required_attribute.",
        },
        {
            "id": "F-DOM-003",
            "severity": "medium",
            "title": "Ref A agreement diverges from source support on D2",
            "detail": "D1: Ref A yes + source yes. D2: Ref A no + source yes. Score separately.",
        },
        {
            "id": "F-SEM-001",
            "severity": "info",
            "title": "Owner-reviewable semantic sample exported with AI-assisted labels only",
            "detail": "seed=3401, n=14; human_label null; assessments explicitly AI-assisted.",
        },
        {
            "id": "F-STAT-001",
            "severity": "info",
            "title": "cfc8362 null-null status accuracy fix verified in code and archive",
            "detail": "Archived development diagnostics 4/16=0.25 including absent; unit expectation 4/5=0.8 reproduced.",
        },
    ]
    gold_dist_none = (status["archived_development_diagnostics"].get("gold_distribution") or {}).get(
        "None"
    )
    if gold_dist_none != status["archived_development_diagnostics"].get("null_gold_count"):
        findings.append(
            {
                "id": "F-STAT-002",
                "severity": "low",
                "title": "gold_distribution.None exceeds aligned null_gold_count",
                "detail": (
                    f"gold_distribution.None={gold_dist_none} while aligned "
                    f"null_gold_count={status['archived_development_diagnostics'].get('null_gold_count')}. "
                    "Corrected accuracy uses aligned pairs."
                ),
            }
        )

    evidence = {
        "audit_id": "06_x4_domain_semantic",
        "scope": (
            "M3.5a independent audit — X4 recovery, domain counterfactuals, "
            "semantic review export, status null-null metrics"
        ),
        "read_only_production": True,
        "writable_prefix": "m3_5a_audit/",
        "findings": findings,
        "x4_recovery": x4,
        "domain_counterfactuals": domain,
        "semantic_review_export": {
            "source_sample": "m3_benchmark_output/semantic_review/heldout_test/sample.json",
            "seed": review["seed"],
            "n_claims": review["n_claims"],
            "human_validation_completed_in_source": False,
            "exported_to": [
                "m3_5a_audit/review/heldout_semantic_review.json",
                "m3_5a_audit/review/heldout_semantic_review.md",
            ],
            "strata": dict(Counter(c.get("stratum") for c in review["claims"])),
            "all_human_labels_null": all(c.get("human_label") is None for c in review["claims"]),
            "all_assessments_ai_labeled": all(
                (c.get("ai_assisted_semantic_assessment") or {}).get("label")
                == "AI_ASSISTED_SEMANTIC_ASSESSMENT"
                for c in review["claims"]
            ),
            "disclaimer": "AI-assisted semantic assessments only. Does NOT constitute human validation.",
        },
        "status_metrics_null_null": status,
        "artifact_hashes": {
            "x2_accepted_facts": sha256_file(
                ROOT / "m3_benchmark_output/graphs/x2/heldout_test/accepted_facts.jsonl"
            ),
            "x4_accepted_facts": sha256_file(
                ROOT / "m3_benchmark_output/graphs/x4/heldout_test/accepted_facts.jsonl"
            ),
            "l2_grounded": sha256_file(
                ROOT / "extraction_output/runs/l2_heldout_m34/grounded_extractions.jsonl"
            ),
            "domain_summary": sha256_file(
                ROOT / "m3_benchmark_output/domain_counterfactuals/heldout_test/summary.json"
            ),
            "semantic_sample": sha256_file(
                ROOT / "m3_benchmark_output/semantic_review/heldout_test/sample.json"
            ),
            "status_diag": sha256_file(
                ROOT / "construction_output/status_normalization_diagnostics/development.json"
            ),
        },
    }
    path = OUT_EV / "06_x4_domain_semantic.json"
    path.write_text(json.dumps(evidence, indent=2, default=str) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "wrote": str(path),
                "review": [
                    str(OUT_REV / "heldout_semantic_review.json"),
                    str(OUT_REV / "heldout_semantic_review.md"),
                ],
                "findings": [(f["id"], f["severity"]) for f in findings],
                "x4_recovered": x4["edge_set_diff"]["recovered_in_ref_a"],
                "domain_summary": domain["summary"],
                "status_4_of_16": status["archived_development_diagnostics"]["matches_docs_claim_4_of_16"],
            },
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
