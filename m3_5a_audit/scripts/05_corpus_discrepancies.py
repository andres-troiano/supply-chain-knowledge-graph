#!/usr/bin/env python3
"""M3.5a — Corpus/annotation discrepancy audit (known + discovered)."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "m3_5a_audit" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)

from supply_chain_kg.evaluation.construction.dual_reference import (  # noqa: E402
    load_accepted_fact_edges,
    load_reference_a_novel_edges,
)


def load_ann(partition: str, doc_id: str) -> dict:
    return json.loads(
        (ROOT / "data/documents" / partition / "annotations" / f"{doc_id}.json").read_text(
            encoding="utf-8"
        )
    )


def load_doc(partition: str, doc_id: str) -> dict:
    return json.loads(
        (ROOT / "data/documents" / partition / "documents" / f"{doc_id}.json").read_text(
            encoding="utf-8"
        )
    )


def csv_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def inspect_doc(partition: str, doc_id: str) -> dict:
    ann = load_ann(partition, doc_id)
    doc = load_doc(partition, doc_id)
    # Summarize evaluation-only vs runtime fields
    keys = sorted(ann.keys())
    assertions = ann.get("assertions") or ann.get("gold_assertions") or []
    events = ann.get("events") or ann.get("gold_events") or []
    mentions = ann.get("mentions") or ann.get("gold_mentions") or []
    expected = ann.get("expected_graph_deltas") or ann.get("expected_final_edges") or ann.get("graph_expectations")
    eligibility = []
    for a in assertions:
        eligibility.append(
            {
                "assertion_id": a.get("assertion_id") or a.get("id"),
                "predicate": a.get("predicate"),
                "eligible": a.get("eligible_for_promotion") if "eligible_for_promotion" in a else a.get("eligibility"),
                "modality": a.get("modality") or (a.get("semantic_qualifiers") or {}).get("modality"),
                "polarity": a.get("polarity") or (a.get("semantic_qualifiers") or {}).get("polarity"),
                "source_stance": a.get("source_stance") or (a.get("semantic_qualifiers") or {}).get("source_stance"),
                "subject": a.get("subject_mention_id") or a.get("subject"),
                "object": a.get("object_mention_id") or a.get("object"),
                "status": (a.get("attributes") or {}).get("status") if isinstance(a.get("attributes"), dict) else a.get("status"),
                "lead_time_days": (a.get("attributes") or {}).get("lead_time_days") if isinstance(a.get("attributes"), dict) else a.get("lead_time_days"),
            }
        )
    return {
        "partition": partition,
        "document_id": doc_id,
        "annotation_keys": keys,
        "n_mentions": len(mentions),
        "n_events": len(events),
        "n_assertions": len(assertions),
        "text_preview": (doc.get("text") or doc.get("body") or "")[:400],
        "scenario": doc.get("scenario") or ann.get("scenario"),
        "eligibility_summary": eligibility,
        "expected_graph_field_present": expected is not None,
        "issues_field": ann.get("known_issues") or ann.get("annotation_notes") or ann.get("notes"),
        "raw_assertion_sample": assertions[:3],
        "raw_event_sample": events[:3],
    }


def identity_separation() -> dict:
    out = {}
    for part in ("fixture", "development", "heldout_test"):
        incident_ids = set()
        facility_ids = set()
        item_ids = set()
        doc_ids = set()
        base = ROOT / "data/documents" / part / "base_graph"
        exp = ROOT / "data/documents" / part / "expected_final_graph"
        for r in csv_rows(base / "incidents.csv"):
            incident_ids.add(r["id"])
        for r in csv_rows(exp / "incidents.csv"):
            incident_ids.add(r["id"])
        for r in csv_rows(base / "facilities.csv"):
            facility_ids.add(r["id"])
        for r in csv_rows(base / "items.csv"):
            item_ids.add(r["id"])
        for p in (ROOT / "data/documents" / part / "documents").glob("*.json"):
            doc_ids.add(p.stem)
        out[part] = {
            "n_docs": len(doc_ids),
            "n_incidents": len(incident_ids),
            "n_facilities": len(facility_ids),
            "n_items": len(item_ids),
            "doc_prefix_counts": dict(Counter(d[:5] for d in doc_ids)),
            "incident_prefix_counts": dict(Counter(i.split("-")[0] for i in incident_ids)),
        }
    # Cross-partition overlaps
    sets = {}
    for part in ("fixture", "development", "heldout_test"):
        docs = {p.stem for p in (ROOT / "data/documents" / part / "documents").glob("*.json")}
        incs = {r["id"] for r in csv_rows(ROOT / "data/documents" / part / "expected_final_graph" / "incidents.csv")}
        sets[part] = {"docs": docs, "incidents": incs}
    overlaps = {
        "docs_fixture_dev": sorted(sets["fixture"]["docs"] & sets["development"]["docs"]),
        "docs_fixture_heldout": sorted(sets["fixture"]["docs"] & sets["heldout_test"]["docs"]),
        "docs_dev_heldout": sorted(sets["development"]["docs"] & sets["heldout_test"]["docs"]),
        "inc_fixture_dev": sorted(sets["fixture"]["incidents"] & sets["development"]["incidents"]),
        "inc_fixture_heldout": sorted(sets["fixture"]["incidents"] & sets["heldout_test"]["incidents"]),
        "inc_dev_heldout": sorted(sets["development"]["incidents"] & sets["heldout_test"]["incidents"]),
    }
    return {"per_partition": out, "overlaps": overlaps}


def novel_fact_counts() -> dict:
    stats = json.loads((ROOT / "data/documents/corpus_statistics.json").read_text(encoding="utf-8"))
    protocol = json.loads((ROOT / "configs/m3.4_evaluation_protocol.json").read_text(encoding="utf-8"))
    recomputed = {}
    for part in ("fixture", "development", "heldout_test"):
        edges = load_reference_a_novel_edges(part)
        recomputed[part] = {
            "novel_total": len(edges),
            "novel_affects": sum(1 for e in edges if e[0] == "AFFECTS"),
            "novel_produces": sum(1 for e in edges if e[0] == "PRODUCES"),
            "edges": sorted(edges),
        }
    return {
        "corpus_statistics": stats.get("partitions"),
        "protocol_partitions": protocol["corpus"]["partitions"],
        "recomputed_reference_a": {k: {kk: vv for kk, vv in v.items() if kk != "edges"} for k, v in recomputed.items()},
        "heldout_edges": recomputed["heldout_test"]["edges"],
    }


def only_in_a_trace() -> dict:
    ref_a = load_reference_a_novel_edges("heldout_test")
    ref_b = load_accepted_fact_edges(
        ROOT / "m3_benchmark_output/graphs/x0/heldout_test/accepted_facts.jsonl"
    )
    only_a = sorted(ref_a - ref_b)
    # Trace in annotations / graph_bundle
    traces = []
    bundle = json.loads(
        (ROOT / "data/documents/heldout_test/graph_bundle.json").read_text(encoding="utf-8")
    )
    for edge in only_a:
        pred, subj, obj = edge
        # Find annotations mentioning these IDs
        hits = []
        for ann_path in sorted((ROOT / "data/documents/heldout_test/annotations").glob("*.json")):
            ann = json.loads(ann_path.read_text(encoding="utf-8"))
            text = json.dumps(ann)
            if subj in text and obj in text:
                # extract matching assertions
                for a in ann.get("assertions") or []:
                    blob = json.dumps(a)
                    if subj in blob and obj in blob and pred in blob:
                        hits.append(
                            {
                                "document_id": ann_path.stem,
                                "assertion": a,
                            }
                        )
        traces.append({"edge": edge, "annotation_hits": hits})
    return {"only_in_reference_a": only_a, "traces": traces, "bundle_keys": list(bundle.keys())[:20]}


def construction_annotation_issues() -> dict:
    path = ROOT / "construction_output/annotation_issues.json"
    extraction_path = ROOT / "extraction_output/annotation_issues.json"
    return {
        "construction": json.loads(path.read_text(encoding="utf-8")) if path.exists() else None,
        "extraction": json.loads(extraction_path.read_text(encoding="utf-8")) if extraction_path.exists() else None,
    }


def main() -> None:
    known = {
        "M3DDOC019": inspect_doc("development", "M3DDOC019"),
        "FXDOC03": inspect_doc("fixture", "FXDOC03"),
        "FXDOC14": inspect_doc("fixture", "FXDOC14"),
    }
    # Also check construction issues referencing these
    report = {
        "known_docs": known,
        "identity_separation": identity_separation(),
        "novel_fact_counts": novel_fact_counts(),
        "only_in_a": only_in_a_trace(),
        "annotation_issues_files": construction_annotation_issues(),
    }
    # Gold assertion counts from annotations
    gold_counts = {}
    for part in ("fixture", "development", "heldout_test"):
        n_assert = 0
        n_eligible = 0
        for p in (ROOT / "data/documents" / part / "annotations").glob("*.json"):
            ann = json.loads(p.read_text(encoding="utf-8"))
            assertions = ann.get("assertions") or []
            n_assert += len(assertions)
            for a in assertions:
                el = a.get("eligible_for_promotion")
                if el is True or (isinstance(el, dict) and el.get("eligible")):
                    n_eligible += 1
        gold_counts[part] = {"gold_assertions": n_assert, "eligible_trueish": n_eligible}
    report["gold_assertion_counts"] = gold_counts

    path = OUT / "05_corpus_discrepancies.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({
        "wrote": str(path),
        "gold_counts": gold_counts,
        "novel": report["novel_fact_counts"]["recomputed_reference_a"],
        "overlaps": report["identity_separation"]["overlaps"],
        "only_in_a": report["only_in_a"]["only_in_reference_a"],
        "M3DDOC019_keys": known["M3DDOC019"]["annotation_keys"],
        "FXDOC03_n_assertions": known["FXDOC03"]["n_assertions"],
        "FXDOC14_n_assertions": known["FXDOC14"]["n_assertions"],
        "annotation_issues": report["annotation_issues_files"],
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
