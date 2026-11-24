"""Orchestrate Phase A / Phase B M3.4 evaluation runs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.construction.dual_reference import load_reference_a_novel_edges
from supply_chain_kg.evaluation.e2e.ablations import run_all_ablations
from supply_chain_kg.evaluation.e2e.domain_counterfactuals import run_domain_counterfactuals
from supply_chain_kg.evaluation.e2e.downstream import (
    build_query_universe,
    business_value_delta,
    cohort_slice,
    evaluate_q4_q7,
    knowledge_sensitive_incidents,
)
from supply_chain_kg.evaluation.e2e.error_propagation import (
    run_false_fact_interventions,
    run_grouped_interventions,
    run_missing_fact_interventions,
)
from supply_chain_kg.evaluation.e2e.fact_metrics import (
    accepted_edges,
    b0_novel_metrics,
    base_preservation,
    dual_reference_bundle,
    novel_fact_metrics,
)
from supply_chain_kg.evaluation.e2e.matrix import (
    OUTPUT_ROOT,
    load_expected_final_dataset,
    run_method,
)
from supply_chain_kg.evaluation.e2e.protocol import (
    assert_partition_allowed,
    load_protocol,
    protocol_hash,
    verify_frozen_configs,
)
from supply_chain_kg.evaluation.e2e.semantic_review import export_review_sample
from supply_chain_kg.evaluation.e2e.taxonomy_diag import incident_taxonomy_diagnostic
from supply_chain_kg.evaluation.e2e.x4_linking import build_extraction_cache
from supply_chain_kg.evaluation.e2e.matrix import build_extract_fn
from supply_chain_kg.knowledge_construction.catalogs import load_partition_base_dataset
from supply_chain_kg.knowledge_extraction.corpus import DOCUMENTS_ROOT, load_partition_documents
from supply_chain_kg.knowledge_extraction.budget import UsageLedger, BudgetLimits


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _gold_attrs_for_edges(partition: str, edges: set[tuple[str, str, str]], root: Path) -> dict:
    """Load attribute bundles for missed edges from expected_final / annotations (partition-safe)."""
    from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle
    from supply_chain_kg.knowledge_extraction.corpus import partition_root

    attrs: dict[tuple[str, str, str], dict[str, Any]] = {}
    # Prefer annotation canonical_facts
    ann_dir = partition_root(partition, root) / "annotations"
    for path in sorted(ann_dir.glob("*.json")):
        bundle = load_annotation_bundle(path)
        for cf in bundle.canonical_facts:
            if not cf.is_novel:
                continue
            edge = (cf.predicate.value, cf.subject_canonical_id, cf.object_canonical_id)
            if edge in edges:
                attrs[edge] = {
                    "incident_attributes": cf.incident_attributes,
                    "lead_time_days": (cf.relationship_attributes or {}).get("lead_time_days"),
                }
    return attrs


def run_primary_benchmark(
    partition: str,
    *,
    out_root: Path | None = None,
    root: Path | None = None,
    include_x4: bool = True,
    run_ablations: bool = True,
    run_domain: bool = True,
    run_propagation: bool = True,
    run_review_export: bool = True,
) -> dict[str, Any]:
    protocol = load_protocol()
    assert_partition_allowed(partition, protocol)
    cfg_errors = verify_frozen_configs(protocol)
    if cfg_errors:
        raise RuntimeError(f"frozen config verification failed: {cfg_errors}")

    root = root or DOCUMENTS_ROOT
    out_root = out_root or OUTPUT_ROOT
    methods = ["B0", "X0", "X1", "X2", "X3"] + (["X4"] if include_x4 else [])

    results = {}
    for m in methods:
        results[m] = run_method(m, partition, root=root, out_root=out_root)

    base = results["B0"]["dataset"]
    ref_a_ds = load_expected_final_dataset(partition, root=root)
    # Reference B dataset = X0 reconstructed
    ref_b_ds = results["X0"]["dataset"]
    ref_a_edges = load_reference_a_novel_edges(partition, root=root)
    x0_dir = Path(results["X0"]["run_dir"])

    # Dual-reference + novel facts
    metrics: dict[str, Any] = {"methods": {}, "dual_reference_a_vs_b": None}
    for m, payload in results.items():
        if m == "B0":
            novel_a = b0_novel_metrics(ref_a_edges)
            novel_b = b0_novel_metrics(accepted_edges(results["X0"]["accepted_facts"]))
            preservation = base_preservation(base, base)
            dual = None
        else:
            pred_edges = accepted_edges(payload["accepted_facts"])
            novel_a = novel_fact_metrics(pred_edges, ref_a_edges)
            dual = dual_reference_bundle(
                pred_edges, partition=partition, x0_run_dir=x0_dir, root=root
            )
            novel_b = dual["against_reference_b"]
            preservation = base_preservation(base, payload["dataset"])
            if metrics["dual_reference_a_vs_b"] is None:
                metrics["dual_reference_a_vs_b"] = dual["reference_a_vs_b"]

        metrics["methods"][m] = {
            "novel_vs_reference_a": novel_a,
            "novel_vs_reference_b": novel_b,
            "base_preservation": preservation,
            "promotion": payload.get("promotion_metrics"),
            "linking": payload.get("linking_metrics"),
            "attribution": payload.get("attribution"),
            "validation_errors": payload.get("validation_errors"),
        }

    # Downstream
    univ_a = build_query_universe(base, ref_a_ds, "reference_a")
    univ_b = build_query_universe(base, ref_b_ds, "reference_b")
    downstream = {"reference_a": {}, "reference_b": {}, "business_value": {}, "cohorts": {}}
    sensitive_a = knowledge_sensitive_incidents(base, ref_a_ds, univ_a)

    for m, payload in results.items():
        ds = payload["dataset"]
        unmatched = sorted(
            {i.id for i in ds.incidents} - set(univ_a.all_incident_ids)
        ) if m != "B0" else []
        da = evaluate_q4_q7(ds, ref_a_ds, univ_a, unmatched_predicted_incidents=unmatched)
        db = evaluate_q4_q7(ds, ref_b_ds, univ_b, unmatched_predicted_incidents=unmatched)
        downstream["reference_a"][m] = da
        downstream["reference_b"][m] = db
        if m in {"X1", "X2"}:
            downstream["business_value"][m] = {
                "vs_b0_ref_a": business_value_delta(downstream["reference_a"]["B0"], da),
                "vs_b0_ref_b": business_value_delta(downstream["reference_b"]["B0"], db),
            }
        # Cohorts against Reference A
        downstream["cohorts"][m] = {
            "base_incidents": cohort_slice(da, set(univ_a.base_incident_ids)),
            "novel_incidents": cohort_slice(da, set(univ_a.novel_incident_ids)),
            "knowledge_sensitive_q4": cohort_slice(da, set(sensitive_a["q4"])),
            "unchanged_q4": cohort_slice(
                da,
                set(univ_a.all_incident_ids) - set(sensitive_a["q4"]),
            ),
        }

    downstream["knowledge_sensitive_definition"] = sensitive_a

    # Ablations / domain / propagation / review
    abl = None
    if run_ablations:
        abl = run_all_ablations(partition, root=root, reference_edges=ref_a_edges)
        _write_json(out_root / "ablations" / partition / "summary.json", abl)

    domain = None
    if run_domain:
        domain = run_domain_counterfactuals(partition, root=root, reference_a=ref_a_edges)
        # Strip non-serializable dataset/run objects
        serializable = json.loads(json.dumps(domain, default=str))
        _write_json(out_root / "domain_counterfactuals" / partition / "summary.json", serializable)
        domain = serializable

    prop = None
    if run_propagation and results["X2"]["run"] is not None:
        x2_ds = results["X2"]["dataset"]
        pred_edges = accepted_edges(results["X2"]["accepted_facts"])
        missed = sorted(ref_a_edges - pred_edges)
        false = sorted(pred_edges - ref_a_edges)
        gold_attrs = _gold_attrs_for_edges(partition, set(missed), root)
        prop = {
            "missing": run_missing_fact_interventions(
                x2_ds, ref_a_ds, missed, universe=univ_a, gold_attrs=gold_attrs
            ),
            "false": run_false_fact_interventions(
                x2_ds, ref_a_ds, false, universe=univ_a
            ),
            "grouped": run_grouped_interventions(
                x2_ds,
                ref_a_ds,
                universe=univ_a,
                missed_affects=[e for e in missed if e[0] == "AFFECTS"],
                missed_produces=[e for e in missed if e[0] == "PRODUCES"],
                gold_attrs=gold_attrs,
            ),
        }
        _write_json(out_root / "error_attribution" / partition / "propagation.json", prop)

    review = None
    if run_review_export and results["X2"]["run"] is not None:
        docs = load_partition_documents(partition, root=root)
        admitted = []
        if domain:
            admitted = [tuple(e) for e in (domain.get("additional_vs_d0") or {}).get("D3", [])]
        review = export_review_sample(
            results["X2"]["run"],
            partition,
            documents=docs,
            root=root,
            seed=protocol["semantic_review_sampling"]["seed"],
            domain_admitted_edges=admitted,
        )
        _write_json(out_root / "semantic_review" / partition / "sample.json", review)

    # Taxonomy diagnostic on X2 L2 extractions
    docs = load_partition_documents(partition, root=root)
    ext_fn = build_extract_fn("l2", partition, root, allow_paid_api=False)
    cache = build_extraction_cache(docs, ext_fn)
    taxonomy = incident_taxonomy_diagnostic(cache, results["X2"]["run"], partition, root=root)
    _write_json(out_root / "metrics" / partition / "taxonomy_diag.json", taxonomy)

    summary = {
        "partition": partition,
        "protocol_version": protocol["protocol_version"],
        "protocol_sha256": protocol_hash(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methods": methods,
        "novel_fact_summary": {
            m: {
                "ref_a": metrics["methods"][m]["novel_vs_reference_a"]["overall"],
                "ref_b": (
                    metrics["methods"][m]["novel_vs_reference_b"]["overall"]
                    if isinstance(metrics["methods"][m]["novel_vs_reference_b"], dict)
                    and "overall" in metrics["methods"][m]["novel_vs_reference_b"]
                    else metrics["methods"][m]["novel_vs_reference_b"]
                ),
            }
            for m in methods
        },
        "downstream_summary_ref_a": {
            m: {
                "q4": downstream["reference_a"][m]["q4_micro"],
                "q5": downstream["reference_a"][m]["q5_customers_micro"],
                "q6": downstream["reference_a"][m]["q6_micro"],
                "q7": downstream["reference_a"][m]["q7"],
                "availability": downstream["reference_a"][m]["incident_availability"],
            }
            for m in methods
        },
        "dual_reference_a_vs_b": metrics["dual_reference_a_vs_b"],
    }

    _write_json(out_root / "metrics" / partition / "construction.json", metrics)
    _write_json(out_root / "downstream" / partition / "summary.json", downstream)
    _write_json(out_root / "metrics" / partition / "summary.json", summary)
    _write_json(
        out_root / "run_metadata.json",
        {
            "partition": partition,
            "protocol_sha256": protocol_hash(),
            "phase": protocol.get("phase"),
            "heldout_execution_authorized": protocol.get("heldout_execution_authorized"),
            "paid_api_authorized": protocol.get("paid_api_authorized"),
            "generated_at": summary["generated_at"],
        },
    )

    # Also copy reference_a graph artifact
    write_ref = out_root / "graphs" / "reference_a" / partition / "reconstructed_dataset"
    from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset

    write_dataset(ref_a_ds, write_ref)

    return {
        "summary": summary,
        "metrics": metrics,
        "downstream": downstream,
        "ablations": abl,
        "domain_counterfactuals": domain,
        "error_propagation": prop,
        "semantic_review": review,
        "taxonomy": taxonomy,
        "results": {m: {"run_dir": results[m]["run_dir"]} for m in methods},
    }


def estimate_heldout_cost() -> dict[str, Any]:
    """Conservative held-out cost estimate using token bounds and pricing.

    Retries in ``LLMExtractor`` are per-document. Unconstrained
    ``planned * (1 + retry_allowance)`` worst-case may exceed the project
    ceiling; callers must limit retries and rely on pre-request budget gates.
    """
    from supply_chain_kg.knowledge_extraction.budget import (
        estimate_request_cost,
        estimate_tokens_from_text,
    )
    from supply_chain_kg.knowledge_extraction.corpus import load_partition_documents
    from supply_chain_kg.knowledge_extraction.prompts.catalog import (
        PROMPT_L2_FEW_SHOT,
        get_prompt_configuration,
    )
    from supply_chain_kg.knowledge_extraction.prompts.demos import load_l2_demos
    from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT

    protocol = load_protocol()
    ledger = UsageLedger.load()
    ceiling = float(protocol["budget"]["project_ceiling_usd"])
    limits = BudgetLimits(max_cumulative_usd=ceiling)
    planned = int(protocol["budget"]["heldout_planned_requests"])
    retries = int(protocol["budget"]["retry_allowance"])
    max_out = int(protocol["extraction_config"]["max_output_tokens"])
    model = protocol["extraction_config"]["model_snapshot"]

    prompt = get_prompt_configuration(PROMPT_L2_FEW_SHOT)
    demos = load_l2_demos()
    docs = load_partition_documents("heldout_test")
    per_costs: list[float] = []
    for d in docs:
        messages = prompt.build_input_messages(
            document_type=d.document_type.value,
            title=d.title,
            publication_date=d.publication_date.isoformat(),
            source_name=d.source_name,
            text=d.text,
            demos=demos,
        )
        est_in = estimate_tokens_from_text("\n".join(m["content"] for m in messages))
        per_costs.append(
            estimate_request_cost(
                input_tokens=est_in,
                max_output_tokens=max_out,
                model=model or DEFAULT_MODEL_SNAPSHOT,
            )
        )
    one_pass = sum(per_costs)
    worst_unconstrained = one_pass * (1 + retries)
    remaining = ledger.remaining_usd(limits)
    after_one = remaining - one_pass
    max_c = max(per_costs) if per_costs else 0.0
    # Limit global retries so remaining budget after one-pass is respected.
    limited_global_retries = max(0, int(after_one // max_c)) if max_c > 0 else 0
    # Per-document retry limit used for Phase B when unconstrained exceeds ceiling.
    limited_per_doc_retries = 1 if worst_unconstrained > remaining else retries
    limited_worst = one_pass + limited_global_retries * max_c
    return {
        "planned_requests": planned,
        "documents_counted": len(docs),
        "retry_policy": "per_document_in_LLMExtractor",
        "protocol_retry_allowance_per_document": retries,
        "phase_b_limited_retries_per_document": limited_per_doc_retries,
        "affordable_global_retry_attempts_after_one_pass": limited_global_retries,
        "historical_paid_requests": ledger.paid_requests,
        "historical_estimated_spend_usd": ledger.estimated_spend_usd,
        "remaining_budget_usd": remaining,
        "one_pass_conservative_usd": round(one_pass, 6),
        "unconstrained_worst_case_usd": round(worst_unconstrained, 6),
        "limited_worst_case_usd": round(limited_worst, 6),
        "conservative_incremental_estimate_usd": round(one_pass, 6),
        "cumulative_if_one_pass_usd": round(ledger.estimated_spend_usd + one_pass, 6),
        "cumulative_if_unconstrained_retries_usd": round(
            ledger.estimated_spend_usd + worst_unconstrained, 6
        ),
        "within_ceiling": (ledger.estimated_spend_usd + one_pass) <= ceiling,
        "worst_case_within_ceiling": (ledger.estimated_spend_usd + limited_worst) <= ceiling,
        "unconstrained_worst_exceeds_ceiling": (
            ledger.estimated_spend_usd + worst_unconstrained
        )
        > ceiling,
        "sdk_automatic_retries": "disabled (OpenAI client max_retries=0)",
        "model": model,
        "max_output_tokens": max_out,
        "note": (
            "Conservative estimate assumes full max_output_tokens billed. "
            "Local estimated controls only; not a provider billing guarantee. "
            "Pre-request can_afford gates remain fail-closed."
        ),
    }
