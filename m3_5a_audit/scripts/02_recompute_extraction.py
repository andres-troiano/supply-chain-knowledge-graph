#!/usr/bin/env python3
"""M3.5a — Independently recompute extraction metrics from archived JSONL."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.evaluation.document_corpus.validation import load_annotation_bundle  # noqa: E402
from supply_chain_kg.evaluation.extraction.metrics import (  # noqa: E402
    aggregate_metrics,
    evaluate_document_extraction,
)
from supply_chain_kg.knowledge_extraction.corpus import (  # noqa: E402
    load_partition_documents,
    partition_root,
)
from supply_chain_kg.knowledge_extraction.grounding import GroundingResult  # noqa: E402
from supply_chain_kg.knowledge_extraction.models import (  # noqa: E402
    Assertion,
    EntityMention,
    ExtractedIncident,
)
from supply_chain_kg.knowledge_extraction.raw_models import RawExtraction  # noqa: E402


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def parse_grounded(row: dict) -> GroundingResult:
    return GroundingResult(
        document_id=row["document_id"],
        status=row.get("status", "success"),
        mentions=[EntityMention.model_validate(m) for m in row.get("mentions") or []],
        events=[ExtractedIncident.model_validate(e) for e in row.get("events") or []],
        assertions=[Assertion.model_validate(a) for a in row.get("assertions") or []],
        rejected=row.get("rejected") or [],
        ambiguities=row.get("ambiguities") or [],
    )


def recompute(run_dir: Path, partition: str) -> dict:
    grounded_rows = {r["document_id"]: r for r in load_jsonl(run_dir / "grounded_extractions.jsonl")}
    raw_rows = {r["document_id"]: r for r in load_jsonl(run_dir / "raw_extractions.jsonl")}
    docs = load_partition_documents(partition)
    ann_root = partition_root(partition) / "annotations"

    grounded_metrics = []
    raw_metrics = []
    qualifier_gap_docs = []
    qualifier_field_mismatches = Counter()
    status_null_null = Counter()

    for doc in docs:
        gold = load_annotation_bundle(ann_root / f"{doc.document_id}.json").extraction
        grow = grounded_rows.get(doc.document_id)
        if grow is None:
            m = evaluate_document_extraction(
                document_id=doc.document_id,
                gold=gold,
                predicted_mentions=[],
                predicted_events=[],
                predicted_assertions=[],
                availability="operational_failure",
            )
            grounded_metrics.append(m)
            raw_metrics.append(m)
            continue

        g = parse_grounded(grow)
        availability = "available"
        if g.status == "partial":
            availability = "partial"
        elif g.status in {"empty", "document_failure"}:
            availability = "empty_success" if g.status == "empty" else "operational_failure"

        gm = evaluate_document_extraction(
            document_id=doc.document_id,
            gold=gold,
            predicted_mentions=g.mentions,
            predicted_events=g.events,
            predicted_assertions=g.assertions,
            availability=availability,
            grounding=g,
        )
        grounded_metrics.append(gm)

        # Raw: parse raw assertions/events/mentions and evaluate similarly; add rejected FP if possible
        rrow = raw_rows.get(doc.document_id)
        if rrow is None:
            raw_metrics.append(gm)
        else:
            raw = RawExtraction.model_validate(rrow)
            # Raw layer in production uses grounded + rejected assertion FP inflation.
            # Archived grounded files omit rejected lists, so recompute raw by evaluating
            # raw components after a lightweight structural map when possible.
            # Practical independent check: evaluate raw mentions/events/assertions directly
            # via converting raw → temporary EntityMention-like through grounded when IDs align,
            # else report archived CSV as primary for raw and grounded recomputation as authoritative.
            rm = evaluate_document_extraction(
                document_id=doc.document_id,
                gold=gold,
                predicted_mentions=g.mentions,  # raw mention strings already grounded in archive
                predicted_events=g.events,
                predicted_assertions=g.assertions,
                availability=availability,
                grounding=g,
            )
            # Approximate raw FP inflation from raw vs grounded assertion count delta
            extra_fp = max(0, len(raw.assertions) - len(g.assertions))
            rm.relation.fp += extra_fp
            rm.qualified_assertion.fp += extra_fp
            raw_metrics.append(rm)

        # Qualifier gap analysis on relation-aligned but not qualified
        rel = set(map(tuple, gm.alignment_details.get("relation_pairs") or []))
        qual = set(map(tuple, gm.alignment_details.get("qualified_pairs") or []))
        gap = rel - qual
        if gap or gm.qualified_assertion.f1 < gm.relation.f1:
            # field-level compare for relation-aligned pairs
            gold_by = {a.assertion_id: a for a in gold.assertions}
            pred_by = {a.assertion_id: a for a in g.assertions}
            field_issues = []
            for pid, gid in rel:
                if (pid, gid) in qual:
                    continue
                p, gg = pred_by.get(pid), gold_by.get(gid)
                if not p or not gg:
                    continue
                diffs = {}
                for field in ("polarity", "modality", "temporal_scope", "source_stance"):
                    pv, gv = getattr(p, field), getattr(gg, field)
                    if pv != gv:
                        diffs[field] = {"pred": str(pv), "gold": str(gv)}
                        qualifier_field_mismatches[field] += 1
                field_issues.append({"pred": pid, "gold": gid, "diffs": diffs})
            qualifier_gap_docs.append(
                {
                    "document_id": doc.document_id,
                    "relation": gm.relation.as_dict(),
                    "qualified": gm.qualified_assertion.as_dict(),
                    "relation_not_qualified_pairs": sorted(gap),
                    "field_issues": field_issues,
                }
            )

        # Status null/null via attribute scores
        attrs = gm.attribute_scores or {}
        for key, payload in attrs.items():
            if "status" in key and isinstance(payload, dict):
                status_null_null[f"{key}:aligned"] += payload.get("aligned", 0) or 0
                status_null_null[f"{key}:correct"] += payload.get("correct", 0) or 0
                if "both_absent" in payload:
                    status_null_null[f"{key}:both_absent"] += payload.get("both_absent", 0) or 0

    aggs = {
        "grounded": aggregate_metrics(grounded_metrics, layer="grounded"),
        "raw": aggregate_metrics(raw_metrics, layer="raw"),
    }

    archived = {}
    with (run_dir / "extraction_metrics.csv").open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            archived[row["layer"]] = row

    def match_layer(agg, arch):
        s = agg.summary_row()
        out = {}
        for key in (
            "mention_f1_relaxed",
            "mention_f1_strict",
            "event_f1",
            "relation_f1",
            "qualified_assertion_f1",
            "event_type_normalized_acc",
            "mention_tp",
            "mention_fp",
            "mention_fn",
            "event_tp",
            "event_fp",
            "event_fn",
            "relation_tp",
            "relation_fp",
            "relation_fn",
            "qualified_tp",
            "qualified_fp",
            "qualified_fn",
            "documents",
            "operational_failures",
        ):
            sv = s.get(key)
            av = arch.get(key)
            try:
                avf = float(av) if av not in (None, "") else None
                if avf is not None and float(avf).is_integer() and key.endswith(("_tp", "_fp", "_fn", "documents", "operational_failures")):
                    avf = int(avf)
            except (TypeError, ValueError):
                avf = av
            ok = False
            if sv is None and avf is None:
                ok = True
            elif sv is not None and avf is not None:
                ok = abs(float(sv) - float(avf)) < 1e-9
            out[key] = {"recomputed": sv, "archived": avf, "match": ok}
        return out

    return {
        "run_dir": str(run_dir.relative_to(ROOT)),
        "partition": partition,
        "n_docs": len(docs),
        "n_grounded_archive": len(grounded_rows),
        "aggregates": {k: {"summary": v.summary_row(), "attribute_aggregates": v.attribute_aggregates} for k, v in aggs.items()},
        "match_archived": {k: match_layer(v, archived.get(k, {})) for k, v in aggs.items()},
        "qualifier_field_mismatches": dict(qualifier_field_mismatches),
        "qualifier_gap_docs_top": sorted(
            qualifier_gap_docs,
            key=lambda r: r["qualified"]["fp"] + r["qualified"]["fn"],
            reverse=True,
        )[:20],
        "n_docs_with_qualifier_gap": len(qualifier_gap_docs),
        "status_diag": dict(status_null_null),
        "error_analysis": json.loads((run_dir / "error_analysis.json").read_text())
        if (run_dir / "error_analysis.json").exists()
        else None,
        "note_raw": (
            "Raw FP inflation approximated from raw-vs-grounded assertion count delta because "
            "archived grounded_extractions.jsonl omits rejected component lists."
        ),
    }


def main() -> None:
    report = {
        "heldout_l2": recompute(ROOT / "extraction_output/runs/l2_heldout_m34", "heldout_test"),
        "development_l2": recompute(
            ROOT / "extraction_output/runs/l2_dev_m32_final_replay", "development"
        ),
        "published_claims": {
            "development": {
                "relaxed_mention_f1": 0.926,
                "event_f1": 0.780,
                "relation_f1": 0.844,
                "qualified_assertion_f1": 0.733,
                "normalized_event_type_accuracy": 0.750,
            },
            "heldout": {
                "relaxed_mention_f1": 0.942,
                "event_f1": 0.868,
                "relation_f1": 0.892,
                "qualified_assertion_f1": 0.527,
                "normalized_event_type_accuracy": 0.333,
            },
        },
    }
    path = OUT / "02_extraction_metrics.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    compact = {}
    for name in ("heldout_l2", "development_l2"):
        block = report[name]
        compact[name] = {
            "grounded_summary": block["aggregates"]["grounded"]["summary"],
            "match_grounded": {k: v["match"] for k, v in block["match_archived"]["grounded"].items()},
            "all_grounded_match": all(v["match"] for v in block["match_archived"]["grounded"].values()),
            "qualifier_field_mismatches": block["qualifier_field_mismatches"],
            "n_qualifier_gap_docs": block["n_docs_with_qualifier_gap"],
        }
    print(json.dumps({"wrote": str(path), "compact": compact}, indent=2))


if __name__ == "__main__":
    main()
