#!/usr/bin/env python3
"""M3.5a — Ablations, domain counterfactuals, X4 recovery, API ledger, semantic sample."""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.evaluation.construction.dual_reference import (  # noqa: E402
    load_accepted_fact_edges,
    load_reference_a_novel_edges,
)
from supply_chain_kg.knowledge_extraction.pricing import get_pricing  # noqa: E402


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def prf(pred, ref):
    tp, fp, fn = pred & ref, pred - ref, ref - pred
    t, f, n = len(tp), len(fp), len(fn)
    p = None if t + f == 0 else t / (t + f)
    r = None if t + n == 0 else t / (t + n)
    f1 = None if p is None or r is None else (0.0 if p + r == 0 else 2 * p * r / (p + r))
    return {"tp": t, "fp": f, "fn": n, "precision": p, "recall": r, "f1": f1, "tp_edges": sorted(tp), "fp_edges": sorted(fp), "fn_edges": sorted(fn)}


def audit_ablations() -> dict:
    summary = load_json(ROOT / "m3_benchmark_output/ablations/heldout_test/summary.json")
    ref_a = load_reference_a_novel_edges("heldout_test")
    ref_b = load_accepted_fact_edges(
        ROOT / "m3_benchmark_output/graphs/x0/heldout_test/accepted_facts.jsonl"
    )
    variants = {}
    for v, block in summary.get("variants", {}).items():
        edges = {tuple(e) for e in block.get("predicted_edges") or []}
        variants[v] = {
            "controls": block.get("controls"),
            "accepted_facts": block.get("accepted_facts"),
            "analytical_mode": block.get("analytical_mode"),
            "materialization_blocked": block.get("materialization_blocked"),
            "validation_marker": block.get("validation_marker"),
            "edges": sorted(edges),
            "vs_ref_a": prf(edges, ref_a),
            "vs_ref_b": prf(edges, ref_b),
            "novel_fact_metrics_overall": (block.get("novel_fact_metrics") or {}).get("overall"),
            "downstream_ref_a": block.get("downstream_ref_a") or block.get("downstream"),
        }
    v0 = set(variants["V0"]["edges"])
    deltas = {}
    for v in ("V1", "V2", "V3", "V4", "V5"):
        e = set(variants[v]["edges"])
        added = e - v0
        removed = v0 - e
        deltas[v] = {
            "added": sorted(added),
            "removed": sorted(removed),
            "net_count_delta": len(e) - len(v0),
            "added_in_ref_a": sorted(added & ref_a),
            "added_in_ref_b": sorted(added & ref_b),
            "added_only_in_a_not_b": sorted(added & (ref_a - ref_b)),
            "incorrect_additions_vs_a": sorted(added - ref_a),
        }
    # Control isolation: each Vi should flip only its intended flag vs V0
    control_diffs = {}
    v0c = variants["V0"]["controls"] or {}
    for v in ("V1", "V2", "V3", "V4", "V5"):
        vc = variants[v]["controls"] or {}
        control_diffs[v] = {
            k: {"v0": v0c.get(k), "variant": vc.get(k)}
            for k in sorted(set(v0c) | set(vc))
            if v0c.get(k) != vc.get(k)
        }
    return {
        "variants": variants,
        "deltas": deltas,
        "control_diffs_vs_v0": control_diffs,
        "raw_deltas": summary.get("deltas_vs_v0"),
        "only_in_a": sorted(ref_a - ref_b),
    }


def audit_domain() -> dict:
    summary = load_json(ROOT / "m3_benchmark_output/domain_counterfactuals/heldout_test/summary.json")
    ref_a = load_reference_a_novel_edges("heldout_test")
    variants = {}
    for v in ("D0", "D1", "D2", "D3"):
        block = summary.get("x2", {}).get(v, {})
        edges = {tuple(e) for e in block.get("predicted_edges") or []}
        variants[v] = {
            "accepted_facts": block.get("accepted_facts"),
            "edges": sorted(edges),
            "vs_ref_a": prf(edges, ref_a),
            "against_reference_a_published": (block.get("against_reference_a") or {}).get("overall"),
            "incomplete": block.get("incomplete"),
            "materialization_blocked": block.get("materialization_blocked"),
            "downstream": block.get("downstream") or block.get("downstream_ref_a"),
            "controls": block.get("controls") or block.get("attribute_requirements"),
        }
    d0 = set(variants["D0"]["edges"])
    additional = {}
    for v in ("D1", "D2", "D3"):
        e = set(variants[v]["edges"])
        added = e - d0
        additional[v] = {
            "added": sorted(added),
            "removed": sorted(d0 - e),
            "added_affects": sorted(x for x in added if x[0] == "AFFECTS"),
            "added_produces": sorted(x for x in added if x[0] == "PRODUCES"),
            "added_in_ref_a": sorted(added & ref_a),
            "added_not_in_ref_a": sorted(added - ref_a),
        }
    oracle = summary.get("oracle_policy_refs", {})
    oracle_edges = {}
    for name in ("B_D0", "B_D1", "B_D2", "B_D3"):
        block = oracle.get(name) or {}
        edges = {tuple(e) for e in block.get("edges") or block.get("predicted_edges") or []}
        if edges:
            oracle_edges[name] = {"count": len(edges), "edges": sorted(edges), "vs_ref_a": prf(edges, ref_a)}
        else:
            oracle_edges[name] = {
                "summary": block,
                "count": block.get("accepted_facts") or block.get("count") or block.get("n"),
            }
    return {
        "variants": variants,
        "additional_vs_d0": additional,
        "oracle_policy_refs": oracle_edges,
        "published_additional": summary.get("additional_vs_d0"),
        "raw_oracle": oracle,
    }


def audit_x4() -> dict:
    graphs = ROOT / "m3_benchmark_output/graphs"
    x2 = load_accepted_fact_edges(graphs / "x2/heldout_test/accepted_facts.jsonl")
    x4 = load_accepted_fact_edges(graphs / "x4/heldout_test/accepted_facts.jsonl")
    ref_a = load_reference_a_novel_edges("heldout_test")
    recovered = sorted((x4 - x2) & ref_a)
    # Inspect X4 linking source
    x4_src = (ROOT / "src/supply_chain_kg/evaluation/e2e/x4_linking.py").read_text(encoding="utf-8")
    return {
        "x2_count": len(x2),
        "x4_count": len(x4),
        "x4_minus_x2": sorted(x4 - x2),
        "x2_minus_x4": sorted(x2 - x4),
        "recovered_in_ref_a": recovered,
        "recovered_count": len(recovered),
        "x4_source_sha256": hashlib.sha256(x4_src.encode()).hexdigest(),
        "x4_source_mentions_eligibility": "eligibility" in x4_src.lower(),
        "x4_source_mentions_rewrite_incident": "incident_id" in x4_src and "rewrite" in x4_src.lower(),
    }


def audit_ledger() -> dict:
    ledger = load_json(ROOT / "extraction_output/usage_ledger.json")
    before = load_json(ROOT / "m3_benchmark_output/protocol/usage_ledger_before_heldout.json")
    after = load_json(ROOT / "m3_benchmark_output/protocol/usage_ledger_after_heldout_extract.json")
    entries = ledger.get("entries", [])
    heldout_docs = {
        p.stem for p in (ROOT / "data/documents/heldout_test/documents").glob("*.json")
    }
    # Identify held-out paid successes: configuration with L2 and heldout doc ids after before timestamp
    before_n = before.get("paid_requests")
    after_n = after.get("paid_requests")
    before_spend = before.get("estimated_spend_usd")
    after_spend = after.get("estimated_spend_usd")

    # Recompute cost from tokens where possible
    from supply_chain_kg.knowledge_extraction import pricing as pricing_mod

    price_fn = None
    for name in dir(pricing_mod):
        if "cost" in name.lower() or "estimate" in name.lower() or "price" in name.lower():
            pass
    # Inspect estimate helpers
    helpers = [n for n in dir(pricing_mod) if not n.startswith("_")]

    recomputed = 0.0
    uncertain = 0
    by_status = Counter()
    heldout_entries = []
    for e in entries:
        by_status[e.get("status", "?")] += 1
        if e.get("document_id") in heldout_docs and "L2-few-shot-v1" in (e.get("configuration_id") or ""):
            heldout_entries.append(e)
            if e.get("estimated_cost_usd") is not None:
                recomputed += float(e["estimated_cost_usd"])
            if e.get("uncertain"):
                uncertain += 1

    pricing_obj = get_pricing(ledger.get("model") or "gpt-5.4-mini-2026-03-17")
    token_recompute = 0.0
    token_recompute_n = 0
    for e in heldout_entries:
        if e.get("input_tokens") is None:
            continue
        cost = pricing_obj.estimate_cost(
            input_tokens=int(e["input_tokens"]),
            output_tokens=int(e.get("output_tokens") or 0),
            cached_input_tokens=int(e.get("cached_input_tokens") or 0),
        )
        token_recompute += float(cost)
        token_recompute_n += 1
    pricing = {
        "version": pricing_obj.version,
        "input_usd_per_million": pricing_obj.input_usd_per_million,
        "output_usd_per_million": pricing_obj.output_usd_per_million,
    }
    helpers = ["get_pricing", "ModelPricing.estimate_cost"]

    run_meta = load_json(ROOT / "extraction_output/runs/l2_heldout_m34/run_metadata.json")
    usage_metrics = load_json(ROOT / "extraction_output/runs/l2_heldout_m34/usage_metrics.json")

    return {
        "ledger_totals": {
            "paid_requests": ledger.get("paid_requests"),
            "estimated_spend_usd": ledger.get("estimated_spend_usd"),
            "uncertain_spend_events": ledger.get("uncertain_spend_events"),
            "pricing_version": ledger.get("pricing_version"),
            "model": ledger.get("model"),
        },
        "before_heldout": {"paid_requests": before_n, "estimated_spend_usd": before_spend},
        "after_heldout": {"paid_requests": after_n, "estimated_spend_usd": after_spend},
        "delta": {
            "paid_requests": (after_n or 0) - (before_n or 0),
            "estimated_spend_usd": round((after_spend or 0) - (before_spend or 0), 6),
        },
        "heldout_l2_entries": {
            "n": len(heldout_entries),
            "sum_estimated_cost_usd": round(recomputed, 6),
            "uncertain": uncertain,
            "statuses": dict(Counter(e.get("status") for e in heldout_entries)),
            "unique_docs": len({e["document_id"] for e in heldout_entries}),
        },
        "token_recompute": {
            "helper": pricing,
            "helpers_available": helpers,
            "n": token_recompute_n,
            "sum_usd": round(token_recompute, 6) if token_recompute_n else None,
        },
        "run_metadata": run_meta,
        "usage_metrics": usage_metrics,
        "claimed": {
            "heldout_requests": 72,
            "heldout_spend": 0.566619,
            "cumulative_requests": 147,
            "cumulative_spend": 1.046222,
            "failures": 0,
            "retries": 0,
        },
        "by_status_all": dict(by_status),
        "entry_count": len(entries),
    }


def audit_semantic_sample() -> dict:
    sample = load_json(ROOT / "m3_benchmark_output/semantic_review/heldout_test/sample.json")
    # Check seed and strata
    meta = {k: sample.get(k) for k in sample.keys() if k != "claims"} if isinstance(sample, dict) else {}
    claims = sample.get("claims") if isinstance(sample, dict) else sample
    strata = Counter()
    if isinstance(claims, list):
        for c in claims:
            strata[c.get("stratum") or c.get("bucket") or c.get("category") or "?"] += 1
    return {
        "meta_keys": list(meta.keys()) if isinstance(meta, dict) else None,
        "meta": {k: v for k, v in (meta or {}).items() if k != "claims"},
        "n_claims": len(claims) if isinstance(claims, list) else None,
        "strata": dict(strata),
        "seed_in_meta": (meta or {}).get("seed") or (meta or {}).get("sampling_seed"),
        "protocol_seed": 3401,
    }


def audit_parity() -> dict:
    return {
        "heldout": load_json(ROOT / "m3_benchmark_output/verification/heldout_parity.json"),
        "development": load_json(ROOT / "m3_benchmark_output/verification/development_parity.json"),
        "dev_fingerprint_before": load_json(
            ROOT / "m3_benchmark_output/verification/dev_fingerprint_before_phase_b.json"
        ),
    }


def main() -> None:
    report = {
        "ablations": audit_ablations(),
        "domain": audit_domain(),
        "x4": audit_x4(),
        "ledger": audit_ledger(),
        "semantic_sample": audit_semantic_sample(),
        "parity": audit_parity(),
    }
    path = OUT / "04_ablations_domain_x4_ledger.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({
        "wrote": str(path),
        "ablation_deltas": report["ablations"]["raw_deltas"],
        "domain_additional": report["domain"]["additional_vs_d0"],
        "domain_oracle": {k: v.get("count") or v.get("summary") for k, v in report["domain"]["oracle_policy_refs"].items()},
        "x4_recovered": report["x4"]["recovered_in_ref_a"],
        "ledger_delta": report["ledger"]["delta"],
        "ledger_heldout": report["ledger"]["heldout_l2_entries"],
        "semantic": report["semantic_sample"],
        "parity_heldout_keys": list(report["parity"]["heldout"].keys()) if isinstance(report["parity"]["heldout"], dict) else None,
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
