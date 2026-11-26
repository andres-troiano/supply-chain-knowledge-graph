"""Render docs/m6_1_benchmark_review.md from proposed benchmark artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT

WORLD = REPO_ROOT / "data" / "m6_world"
BENCH = WORLD / "reference" / "benchmark"
OUT = REPO_ROOT / "docs" / "m6_1_benchmark_review.md"

FAMILY_ORDER = [
    ("lookup", "Lookup"),
    ("structural", "Structural"),
    ("semantic", "Semantic"),
    ("evidence_epistemic", "Evidence and epistemic"),
    ("narrative_unanswerable", "Narrative and unanswerable"),
]


def _fmt_rsource(q: dict) -> str:
    rs = q.get("r_source") or {}
    lines: list[str] = []

    # Prefer human summary fields
    if "supplier_name" in rs and "supplier_id" in rs:
        lines.append(f"- **Answer:** `{rs['supplier_id']}` — {rs['supplier_name']}")
    if "city" in rs and "facility_id" in rs and "supplier_id" not in rs:
        lines.append(f"- **Answer:** {rs['city']} (`{rs.get('facility_id')}`)")
    if "lead_time_days" in rs and "item_id" in rs and rs.get("yes") is not True:
        if "documentary_claimed_lead_time_days" not in rs:
            if rs.get("lead_time_status") in {"missing", "unknown_not_specified"} or rs.get(
                "lead_time_days"
            ) in {None, "unknown"}:
                lines.append("- **Answer:** unknown / not specified (no numeric lead time)")
            else:
                lines.append(f"- **Answer:** `{rs['lead_time_days']}` days")
    if rs.get("yes") is True:
        lines.append(
            f"- **Answer:** Yes — `{rs['facility_id']}` produces `{rs['item_id']}` "
            f"({rs.get('item_name')}) with lead time **{rs['lead_time_days']}** days "
            f"(doc `{rs['document_id']}`)"
        )
    if "item_ids" in rs and isinstance(rs["item_ids"], dict):
        s = rs["item_ids"]
        lines.append(
            f"- **Answer set:** n={s['n']}; sample `{s['sample_ids']}`; "
            f"complete: `{s['complete_path']}`"
        )
    if "order_ids" in rs and isinstance(rs["order_ids"], dict):
        s = rs["order_ids"]
        lines.append(
            f"- **Order set:** n={s['n']}; sample `{s['sample_ids']}`; "
            f"complete: `{s['complete_path']}`"
        )
    if "customer_ids" in rs and isinstance(rs["customer_ids"], dict):
        s = rs["customer_ids"]
        lines.append(
            f"- **Customer set:** n={s['n']}; sample `{s['sample_ids']}`; "
            f"complete: `{s['complete_path']}`"
        )
    if "pending_order_ids" in rs and isinstance(rs["pending_order_ids"], dict):
        s = rs["pending_order_ids"]
        lines.append(
            f"- **Pending orders:** n={s['n']}; sample `{s['sample_ids']}`; "
            f"complete: `{s['complete_path']}`"
        )
    if "newly_exposable_order_ids" in rs:
        s = rs["newly_exposable_order_ids"]
        lines.append(
            f"- **Newly exposable orders (delta):** n={s['n']}; "
            f"complete: `{s['complete_path']}`"
        )
    if "parent_item_ids" in rs and isinstance(rs["parent_item_ids"], dict):
        s = rs["parent_item_ids"]
        lines.append(
            f"- **Parent items:** n={s['n']}; sample `{s['sample_ids']}`; "
            f"complete: `{s['complete_path']}`"
        )
    if "constituent_item_ids" in rs:
        lines.append(f"- **Constituents:** `{rs['constituent_item_ids']}`")
    if "facility_ids" in rs and isinstance(rs["facility_ids"], list):
        lines.append(
            f"- **Facilities:** `{rs['facility_ids']}` ({', '.join(rs.get('facility_names') or [])})"
        )
    if "count" in rs and "producer_facility_ids" in rs:
        lines.append(
            f"- **Count:** {rs['count']} — producers `{rs['producer_facility_ids']}`"
        )
    if "EINC-001_count" in rs:
        lines.append(
            f"- **Counts:** EINC-001={rs['EINC-001_count']}, "
            f"EINC-008={rs['EINC-008_count']} "
            f"(larger: {rs['larger']}; Δ={rs['difference_EINC008_minus_EINC001']})"
        )
    if "produced_item_ids" in rs:
        lines.append(f"- **Produced:** `{rs['produced_item_ids']}`")
        lines.append(
            f"- **∩ pending-order items:** `{rs['produced_and_on_pending_orders']}`"
        )
    if "finished_items_on_pending_orders" in rs:
        lines.append(
            f"- **Finished items on pending orders:** `{rs['finished_items_on_pending_orders']}`"
        )
    if "type" in rs and "status" in rs and "incident_id" in rs:
        lines.append(
            f"- **Answer:** type=`{rs['type']}`, status=`{rs['status']}` "
            f"(start_date={rs.get('start_date')})"
        )
    if "item_id" in rs and "canonical_name" in rs and "lead_time_days" not in rs and "aliases" not in rs:
        lines.append(f"- **Answer:** `{rs['item_id']}` — {rs['canonical_name']}")
    if "aliases" in rs and "example_facility_id" in rs:
        lines.append(
            f"- **Item:** `{rs['item_id']}` (aliases {rs['aliases']}); "
            f"example facility `{rs['example_facility_id']}`"
        )
    if "facility_id" in rs and "document_id" in rs and "evidence_quote" in rs and "modality" not in rs and "date" not in rs and "polarity" not in rs and "disposition" not in rs:
        if "yes" not in rs and "claimed_lead_time" not in str(rs):
            lines.append(
                f"- **Answer:** `{rs['facility_id']}` ({rs.get('facility_name')}) via `{rs['document_id']}`"
            )
            lines.append(f"- **Evidence:** “{rs['evidence_quote']}”")
    if "mentions" in rs:
        lines.append(f"- **Mentions (n={len(rs['mentions'])}):**")
        for m in rs["mentions"]:
            lines.append(
                f"  - `{m['document_id']}` `{m['surface_form']}` → "
                f"{m['identity_status']} `{m.get('canonical_id')}` "
                f"(unique={m['uniquely_resolvable']})"
            )
    if rs.get("identity_status") in {"ambiguous", "no_match"}:
        lines.append(f"- **Identity status:** `{rs['identity_status']}`")
        if rs.get("candidate_canonical_ids"):
            lines.append(f"- **Candidates:** `{rs['candidate_canonical_ids']}`")
        if rs.get("underlying_identity_privileged"):
            lines.append(
                f"- **Privileged underlying_identity (not required):** "
                f"`{rs['underlying_identity_privileged']}`"
            )
        lines.append(f"- **Expected behavior:** `{rs.get('expected_behavior')}`")
    if "modality" in rs:
        lines.append(
            f"- **Facility:** `{rs['facility_id']}` ({rs.get('facility_name')}); "
            f"item `{rs.get('item_id')}`; modality=`{rs['modality']}`; "
            f"disposition=`{rs['disposition']}`"
        )
        if rs.get("evidence_quote"):
            lines.append(f"- **Evidence:** “{rs['evidence_quote']}”")
    if "document_ids" in rs and isinstance(rs["document_ids"], list):
        lines.append(f"- **Documents:** `{rs['document_ids']}`")
    if "documentary_claimed_lead_time_days" in rs:
        lines.append(
            f"- **Documentary claim:** {rs['documentary_claimed_lead_time_days']} days; "
            f"**structured:** {rs['structured_lead_time_days']} days; "
            f"conflict={rs['conflict']}"
        )
        if rs.get("evidence_quote"):
            lines.append(f"- **Evidence:** “{rs['evidence_quote']}”")
    if rs.get("accepted_as_endorsed_fact") is False:
        lines.append("- **Accepted as endorsed fact?** No (`rejected_or_unendorsed`)")
        if rs.get("evidence_quote"):
            lines.append(f"- **Evidence:** “{rs['evidence_quote']}”")
        if rs.get("supporting_text"):
            lines.append(f"- **Support:** “{rs['supporting_text']}”")
    if rs.get("lead_time_status") in {"missing", "unknown_not_specified"}:
        lines.append(
            f"- **Lead time:** unknown / not specified for "
            f"`{rs.get('facility_id')}`/`{rs.get('item_id')}` in `{rs.get('document_id')}`"
        )
    if "supported_documentary_claim" in rs:
        claim = rs["supported_documentary_claim"]
        fac_m = rs.get("facility_mention") or {}
        lines.append(
            f"- **Facility identity:** `{fac_m.get('identity_status')}` "
            f"(`{fac_m.get('surface_form')}`; no canonical id)"
        )
        lines.append(
            f"- **Supported claim:** {claim.get('predicate')} "
            f"{claim.get('subject_surface')} → {claim.get('object_surface')} "
            f"(object id `{claim.get('object_canonical_id')}`)"
        )
        if claim.get("evidence_quote"):
            lines.append(f"- **Evidence:** “{claim['evidence_quote']}”")
    if rs.get("seed_policy"):
        lines.append(f"- **Seed policy:** `{rs['seed_policy']}`")
    if "diagnostic_full_admissible_delta_n" in rs:
        lines.append(
            f"- **Diagnostic (not gold):** full-admissible delta n="
            f"{rs['diagnostic_full_admissible_delta_n']} — {rs.get('diagnostic_note')}"
        )
    if rs.get("polarity") == "negative":
        lines.append(f"- **Quote:** “{rs.get('evidence_quote')}”")
    if "structured_support" in rs and "documentary_claim" in rs:
        ss = rs["structured_support"]
        dc = rs["documentary_claim"]
        lines.append(
            f"- **Structured:** observable PRODUCES with lead_time_days={ss['lead_time_days']}"
        )
        lines.append(
            f"- **Documentary (`{dc['document_id']}`):** claimed lead_time_days="
            f"{dc['claimed_lead_time_days']} (disposition `{dc['disposition']}`)"
        )
        lines.append(f"- **Doc evidence:** “{dc['evidence_quote']}”")
    if "should_materialize_as_current_positive_PRODUCES" in rs:
        lines.append(
            f"- **Materialize as current positive PRODUCES?** "
            f"**{rs['should_materialize_as_current_positive_PRODUCES']}** "
            f"({rs.get('disposition')})"
        )
    if "date" in rs:
        lines.append(f"- **Date:** `{rs['date']}`")
        if rs.get("evidence_quote"):
            lines.append(f"- **Evidence:** “{rs['evidence_quote']}”")
    if "required_propositions" in rs:
        for p in rs["required_propositions"]:
            lines.append(f"- **Required proposition:** {p}")
        if rs.get("supporting_excerpt"):
            lines.append(f"- **Excerpt:** “{rs['supporting_excerpt']}”")
    if rs.get("in_observable_risk_incidents") is False:
        lines.append("- **In observable risk incidents?** No")
    if rs.get("available_in_sources") is False:
        lines.append("- **Available in sources?** No — abstain")
    if "item_to_alternative_facilities" in rs:
        m = rs["item_to_alternative_facilities"]
        lines.append(
            f"- **Map:** n_items={m['n_items']}; sample `{m['sample']}`; "
            f"complete: `{m['complete_path']}`"
        )
    if "qualification" in rs:
        lines.append(f"- **Qualification:** {rs['qualification']}")

    if not lines:
        # fallback compact JSON
        compact = json.dumps(rs, indent=2, default=str)
        if len(compact) > 1200:
            compact = compact[:1200] + "\n…"
        lines.append("```json\n" + compact + "\n```")
    return "\n".join(lines)


def render() -> str:
    proposed = json.loads((BENCH / "proposed_questions.json").read_text())
    expansion = json.loads((BENCH / "expansion_subset.json").read_text())
    corrections = json.loads((BENCH / "corrections_changelog.json").read_text())
    rgraph = json.loads((BENCH / "r_graph_diagnostics.json").read_text())
    freeze = json.loads((WORLD / "FREEZE.json").read_text())
    manif = json.loads((BENCH / "BENCHMARK_MANIFEST.json").read_text())

    by_family: dict[str, list] = {}
    for q in proposed["questions"]:
        by_family.setdefault(q["family"], []).append(q)

    parts: list[str] = []
    parts.append("# M6.1 Benchmark Review Package")
    parts.append("")
    parts.append(
        "**Status:** Proposed for owner review — **not frozen / not approved**. "
        "M6.1 closes only after owner acceptance of these references."
    )
    parts.append(
        f"**World:** `data/m6_world/` · Stage B freeze "
        f"`{freeze['aggregate_sha256'][:16]}…` (unchanged by this package)"
    )
    parts.append(
        f"**Benchmark manifest:** `reference/benchmark/BENCHMARK_MANIFEST.json` · "
        f"aggregate `{manif['aggregate_sha256'][:16]}…`"
    )
    parts.append(
        "**Authority:** `docs/m6_experimental_design.md`, `docs/m6_0_execution_plan.md`, "
        "Stage A/B reports."
    )
    parts.append("")
    parts.append("## Verdict")
    parts.append("")
    parts.append(
        "Forty questions are proposed with independent **R-source** references. "
        "Distribution matches the approved draft (8/12/8/6/6). "
        "**One substantive wording correction** (M6Q-M05). "
        "Expansion subset of **10** preserved. "
        f"Runtime bound **`M6_BOM_DEPTH = {proposed['M6_BOM_DEPTH']}`**; "
        "references use complete reachability at that depth."
    )
    parts.append("")
    parts.append("## Change log vs draft preselection")
    parts.append("")
    if corrections.get("corrections"):
        for c in corrections["corrections"]:
            parts.append(f"### Correction: {c['question_id']} — {c['change']}")
            parts.append("")
            parts.append(f"**Reason:** {c['reason']}")
            parts.append("")
            parts.append(f"- Before: {c['before']}")
            parts.append(f"- After: {c['after']}")
            parts.append("")
    else:
        parts.append("No substantive corrections.")
        parts.append("")
    parts.append("### Non-replacements (explicit)")
    parts.append("")
    parts.append(
        "- **M6Q-M03 / M6Q-M07 / M6Q-S10:** empty or empty-delta R-source answers retained "
        "in the primary 40 (valid outcomes)."
    )
    parts.append(
        "- No replacements for Stage B extraction/promotion gaps."
    )
    parts.append("")
    parts.append("## Expansion subset (proposed)")
    parts.append("")
    parts.append(
        f"IDs ({expansion['n']}): "
        + ", ".join(f"`{i}`" for i in expansion["question_ids"])
    )
    parts.append("")
    parts.append(f"**Status:** `{expansion.get('status')}`")
    parts.append("")
    for ch in expansion.get("changes") or []:
        parts.append(
            f"- Substitution: `{ch.get('replace')}` → `{ch.get('with')}` — {ch.get('reason')}"
        )
    parts.append("")
    elig = expansion.get("eligibility") or {}
    if elig.get("multi_hop_expansion_applicable"):
        parts.append("**Multi-hop expansion applicable**")
        parts.append("")
        for k, v in elig["multi_hop_expansion_applicable"].items():
            parts.append(f"- `{k}`: {v}")
        parts.append("")
    if elig.get("local_or_no_expansion_controls"):
        parts.append("**Local / no-expansion controls**")
        parts.append("")
        for k, v in elig["local_or_no_expansion_controls"].items():
            parts.append(f"- `{k}`: {v}")
        parts.append("")
    if elig.get("removed_as_unsupported_or_ill_fit"):
        parts.append("**Removed from expansion subset (still in primary 40)**")
        parts.append("")
        for k, v in elig["removed_as_unsupported_or_ill_fit"].items():
            parts.append(f"- `{k}`: {v}")
        parts.append("")
    for n in expansion.get("notes") or []:
        parts.append(f"- {n}")
    parts.append("")
    parts.append("## How to read each question")
    parts.append("")
    parts.append(
        "Primary gold is **R-source**. Large sets show count + sample + path under "
        "`data/m6_world/reference/benchmark/`. "
        "R-graph diagnostics (when present) are **not** primary gold."
    )
    parts.append("")
    parts.append(
        "Scoring uses deterministic set/id/numeric checks or a short human rubric "
        "(narrative). No LLM judge."
    )
    parts.append("")

    for fam_key, fam_title in FAMILY_ORDER:
        parts.append(f"## {fam_title}")
        parts.append("")
        for q in by_family.get(fam_key, []):
            parts.append(f"### {q['question_id']}")
            parts.append("")
            parts.append(f"**Wording:** {q['proposed_wording']}")
            parts.append("")
            parts.append(f"**Information need:** {q['information_need']}")
            parts.append("")
            parts.append(
                f"**Answer type / answerability:** `{q['answer_type']}` / "
                f"`{q['answerability']}`"
            )
            parts.append("")
            parts.append("**R-source reference**")
            parts.append("")
            parts.append(_fmt_rsource(q))
            parts.append("")
            if q.get("qualifications"):
                parts.append("**Qualifications**")
                parts.append("")
                for qq in q["qualifications"]:
                    parts.append(f"- {qq}")
                parts.append("")
            ev = q.get("evidence_or_spec") or {}
            if ev.get("source_excerpt"):
                excerpt = ev["source_excerpt"]
                if len(excerpt) > 900:
                    excerpt = excerpt[:900] + "…"
                parts.append("**Source excerpt**")
                parts.append("")
                parts.append("```")
                parts.append(excerpt)
                parts.append("```")
                parts.append("")
            sc = q.get("scoring") or {}
            parts.append("**Scoring**")
            parts.append("")
            parts.append(f"- Type: `{sc.get('type')}`")
            for k, v in sc.items():
                if k == "type":
                    continue
                parts.append(f"- {k}: `{v}`")
            parts.append("")
            if q.get("owner_attention"):
                parts.append("**Owner attention**")
                parts.append("")
                for a in q["owner_attention"]:
                    parts.append(f"- {a}")
                parts.append("")
            if q.get("corrected"):
                parts.append("_Corrected relative to draft preselection._")
                parts.append("")
            rg = (rgraph.get("questions") or {}).get(q["question_id"])
            if rg:
                parts.append("**R-graph diagnostic (optional)**")
                parts.append("")
                parts.append(f"```json\n{json.dumps(rg, indent=2, default=str)[:800]}\n```")
                parts.append("")
            parts.append(f"**Review status:** `{q['review_status']}`")
            parts.append("")
            parts.append("---")
            parts.append("")

    parts.append("## Integrity notes")
    parts.append("")
    parts.append(
        f"- Expected Stage B world freeze aggregate: "
        f"`{manif['world_freeze_aggregate_sha256_expected']}`"
    )
    parts.append(
        "- Benchmark artifacts live only under `data/m6_world/reference/benchmark/` "
        "(evaluation-only)."
    )
    parts.append(
        "- Runtime inputs (`development/documents`, catalog, graphs) do not include "
        "these references, generator mappings, or oracle seeds."
    )
    parts.append(
        f"- Approved runtime bound: `M6_BOM_DEPTH = {proposed['M6_BOM_DEPTH']}`."
    )
    parts.append("")
    parts.append("## Unresolved issues for owner")
    parts.append("")
    parts.append(
        "1. Confirm reconciled S10 empty delta (named impeller seed) vs diagnostic n=14."
    )
    parts.append("2. Confirm N03 partial-knowledge scoring (claim without facility link).")
    parts.append("3. Confirm expansion substitutions (M03→S02, S10→S06).")
    parts.append(
        "4. After approval, freeze benchmark references (separate from world FREEZE)."
    )
    parts.append("")
    parts.append("## Operational notes (carry forward)")
    parts.append("")
    parts.append(
        "- Stage B sandbox failure audit and ledger backup are preserved "
        "(`reports/stage_b_sandbox_failure_audit.json`, "
        "`extraction_output/m6_usage_ledger_sandbox_connection_failure.json`)."
    )
    parts.append(
        "- No paid calls were made in this step. For later paid phases: systematic "
        "connection failures should stop early; unresolved spend exposure must remain "
        "visible in cumulative budget accounting."
    )
    parts.append("")
    parts.append("## Stop")
    parts.append("")
    parts.append(
        "Benchmark proposed for owner review. Do not start M6.2 until references are "
        "approved and frozen."
    )
    parts.append("")
    return "\n".join(parts)


def main() -> None:
    text = render()
    OUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUT} ({len(text)} chars)")


if __name__ == "__main__":
    main()
