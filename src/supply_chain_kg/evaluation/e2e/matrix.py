"""Primary experimental matrix runners (B0, X0–X4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.construction.metrics import (
    attribute_error_attribution,
    evaluate_linking,
    evaluate_promotion,
)
from supply_chain_kg.evaluation.construction.oracle_linking import oracle_identity_fn_for_partition
from supply_chain_kg.evaluation.document_corpus.dataset_io import write_dataset
from supply_chain_kg.evaluation.e2e.x4_linking import (
    aligned_oracle_identity_fn_for_partition,
    build_extraction_cache,
)
from supply_chain_kg.evaluation.extraction.oracle import OracleExtractor
from supply_chain_kg.knowledge_construction.catalogs import load_partition_base_dataset
from supply_chain_kg.knowledge_construction.linking import M33_E3_CONFIGURATION
from supply_chain_kg.knowledge_construction.models import ITEM_LINKING_VERSION_1_0_0
from supply_chain_kg.knowledge_construction.pipeline import ConstructionConfig, construct_partition
from supply_chain_kg.knowledge_construction.promotion import FROZEN_PROMOTION_CONTROLS
from supply_chain_kg.knowledge_extraction.corpus import (
    DOCUMENTS_ROOT,
    load_partition_documents,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.extractors.llm import LLMExtractor, LLMInferenceConfig
from supply_chain_kg.knowledge_extraction.extractors.rules import RuleBasedExtractorV2
from supply_chain_kg.knowledge_extraction.prompts.catalog import PROMPT_L2_FEW_SHOT
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.models import Dataset

OUTPUT_ROOT = REPO_ROOT / "m3_benchmark_output"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, default=str) + "\n")


def build_extract_fn(
    method: str,
    partition: str,
    root: Path,
    *,
    allow_paid_api: bool = False,
    llm_mode: str = "offline_replay",
):
    if method == "oracle":
        def _fn(doc):
            return OracleExtractor(
                annotation_path=partition_root(partition, root)
                / "annotations"
                / f"{doc.document_id}.json"
            ).extract(doc)
        return _fn
    if method == "rules-v2":
        return RuleBasedExtractorV2().extract
    if method == "l2":
        ext = LLMExtractor(
            prompt_configuration_id=PROMPT_L2_FEW_SHOT,
            inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT),
            allow_paid_api=allow_paid_api,
            mode=llm_mode,  # type: ignore[arg-type]
        )
        return ext.extract
    raise ValueError(f"unknown extraction method: {method}")


METHOD_SPEC = {
    "B0": {"extraction": None, "linking": None},
    "X0": {"extraction": "oracle", "linking": "oracle"},
    "X1": {"extraction": "rules-v2", "linking": "runtime"},
    "X2": {"extraction": "l2", "linking": "runtime"},
    "X3": {"extraction": "oracle", "linking": "runtime"},
    "X4": {"extraction": "l2", "linking": "hybrid"},
}


def run_method(
    method: str,
    partition: str,
    *,
    root: Path | None = None,
    out_root: Path | None = None,
    allow_paid_api: bool = False,
    llm_mode: str = "offline_replay",
    run_name: str | None = None,
    item_linking_version: str = ITEM_LINKING_VERSION_1_0_0,
    configuration_id: str | None = None,
) -> dict[str, Any]:
    """Execute one matrix method; write artifacts under m3_benchmark_output/graphs/.

    Default ``item_linking_version`` preserves construction-config ≤1.1.0 behavior.
    Pass ``m3.3-item-link-1.1.0`` for construction config 1.2.0 (product_code alias).
    """
    if method not in METHOD_SPEC:
        raise ValueError(f"unknown method {method}")
    root = root or DOCUMENTS_ROOT
    out_root = out_root or OUTPUT_ROOT
    docs = load_partition_documents(partition, root=root)
    base = load_partition_base_dataset(partition, root=root)

    graph_key = {
        "B0": "base",
        "X0": "x0",
        "X1": "x1",
        "X2": "x2",
        "X3": "x3",
        "X4": "x4",
    }[method]
    out = out_root / "graphs" / graph_key / partition
    out.mkdir(parents=True, exist_ok=True)

    if method == "B0":
        write_dataset(base, out / "reconstructed_dataset")
        _write_json(
            out / "run_metadata.json",
            {
                "method": "B0",
                "partition": partition,
                "accepted_facts": 0,
                "note": "structured-only base graph; no document enrichment",
            },
        )
        _write_jsonl(out / "accepted_facts.jsonl", [])
        return {
            "method": "B0",
            "partition": partition,
            "run_dir": str(out),
            "dataset": base,
            "accepted_facts": [],
            "run": None,
            "validation_errors": [],
        }

    spec = METHOD_SPEC[method]
    extract_fn = build_extract_fn(
        spec["extraction"],
        partition,
        root,
        allow_paid_api=allow_paid_api,
        llm_mode=llm_mode,
    )

    oracle_fn = None
    linking_mode = spec["linking"]
    if method == "X0":
        oracle_fn = oracle_identity_fn_for_partition(partition, root=root)
    elif method == "X4":
        # Hybrid: runtime E3 + aligned oracle overrides for matchable mentions.
        cache = build_extraction_cache(docs, extract_fn)
        oracle_fn = aligned_oracle_identity_fn_for_partition(partition, cache, root=root)
        extract_fn = (lambda doc, _c=cache: _c[doc.document_id])

    config = ConstructionConfig(
        configuration_id=configuration_id or f"m3.4-{method.lower()}-{partition}",
        linking_mode=linking_mode,  # type: ignore[arg-type]
        matching_configuration=M33_E3_CONFIGURATION,
        promotion_controls=FROZEN_PROMOTION_CONTROLS,
        item_linking_version=item_linking_version,
    )
    run, reconstructed, errors = construct_partition(
        partition=partition,
        documents=docs,
        extract_fn=extract_fn,
        config=config,
        oracle_identity_fn=oracle_fn,
        root=root,
    )

    linking_metrics = evaluate_linking(run, partition, root=root)
    promotion_metrics = evaluate_promotion(run, partition, root=root)
    attribution = attribute_error_attribution(run, partition, root=root)

    write_dataset(reconstructed, out / "reconstructed_dataset")
    _write_jsonl(
        out / "accepted_facts.jsonl",
        [f.model_dump(mode="json") for f in run.accepted_facts],
    )
    _write_jsonl(
        out / "canonical_candidates.jsonl",
        [c.model_dump(mode="json") for c in run.candidates],
    )
    _write_json(
        out / "construction_metrics.json",
        {"linking": linking_metrics, "promotion": promotion_metrics, "attribution": attribution},
    )
    _write_json(
        out / "run_metadata.json",
        {
            "method": method,
            "partition": partition,
            "run_name": run_name or f"{method.lower()}_{partition}",
            "linking_mode": linking_mode,
            "linker": M33_E3_CONFIGURATION.configuration_id,
            "item_linking_version": item_linking_version,
            "configuration_id": config.configuration_id,
            "validation_errors": errors,
            "accepted_facts": len(run.accepted_facts),
            "promotion_edge": promotion_metrics.get("novel_edge"),
            "paid_api_used": allow_paid_api and llm_mode == "paid",
        },
    )
    return {
        "method": method,
        "partition": partition,
        "run_dir": str(out),
        "dataset": reconstructed,
        "accepted_facts": run.accepted_facts,
        "run": run,
        "validation_errors": errors,
        "linking_metrics": linking_metrics,
        "promotion_metrics": promotion_metrics,
        "attribution": attribution,
    }


def load_expected_final_dataset(partition: str, *, root: Path | None = None) -> Dataset:
    from supply_chain_kg.dataset import load_dataset

    return load_dataset(partition_root(partition, root) / "expected_final_graph")
