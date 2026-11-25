"""M5.0 Stage B preflight corrections (localized, deterministic).

1. Replace unsupported AFFECTS corroboration scenarios with PRODUCES corroboration.
2. Convert ambiguous lead-time "unknown" docs to truly missing lead time (M4.1).

Does not change the structural world, coverage withholding, or promotion policies.
Does not implement cross-source incident resolution.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from random import Random
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.dataset import load_dataset
from supply_chain_kg.evaluation.document_corpus.annotations import DocumentEvaluationBundle
from supply_chain_kg.evaluation.document_corpus.build_helpers import dump_json
from supply_chain_kg.evaluation.m5_world.config import (
    M5_AS_OF_DATE,
    M5_DOC_SEED,
    M5_PARTITION,
    M5_WORLD_VERSION,
)
from supply_chain_kg.evaluation.m5_world.coverage import SourceCoverageManifest
from supply_chain_kg.evaluation.m5_world.documents.generate import _render, _validate
from supply_chain_kg.evaluation.m5_world.documents.scenarios import (
    _Ctx,
    _assign_title,
    _produces_assertion,
    _produces_doc,
)
from supply_chain_kg.evaluation.m5_world.extract_runner import (
    DEFAULT_LEDGER_REL,
    build_extraction_runner_plan,
)
from supply_chain_kg.knowledge_extraction.models import Document, DocumentType, Predicate

AFFECTS_CORR_DOCS = ("GDOC004", "GDOC028", "GDOC044", "GDOC059", "GDOC069")
AMBIGUOUS_LT_DOCS = ("GDOC017", "GDOC046", "GDOC051")

PILOT_DOCUMENT_IDS = [
    "GDOC009",
    "GDOC014",
    "GDOC018",
    "GDOC029",
    "GDOC037",
    "GDOC046",
    "GDOC062",
    "GDOC069",
    "GDOC070",
    "GDOC085",
    "GDOC094",
    "GDOC095",
    "GDOC098",
    "GDOC109",
]

FOCUS_REVIEW_IDS = (
    "GDOC014",
    "GDOC037",
    "GDOC046",
    "GDOC069",
    "GDOC094",
    "GDOC098",
)

_LAYOUT_TO_TYPE = {
    "bulletin": DocumentType.RISK_BULLETIN,
    "announcement": DocumentType.SUPPLIER_ANNOUNCEMENT,
    "report": DocumentType.INCIDENT_REPORT,
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_fingerprint(root: Path) -> dict[str, str]:
    fps: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "FREEZE.json":
            fps[str(path.relative_to(root))] = _sha256_file(path)
    return fps


def _make_ctx(root: Path) -> _Ctx:
    reference = load_dataset(root / "reference" / "reference_world")
    coverage = SourceCoverageManifest.from_dict(
        json.loads((root / "structured" / "source_coverage_manifest.json").read_text(encoding="utf-8"))
    )
    aliases = json.loads((root / "reference" / "item_aliases.json").read_text(encoding="utf-8"))
    return _Ctx(
        reference=reference,
        coverage=coverage,
        rng=Random(f"{M5_DOC_SEED}:preflight"),
        as_of=date.fromisoformat(M5_AS_OF_DATE),
        item_aliases=aliases,
        structured_produces=coverage.structured_produces(reference),
        structured_incident_ids=coverage.structured_incident_ids(reference),
    )


def _render_replacement(
    *,
    ctx: _Ctx,
    doc_id: str,
    old: Document,
    pair: tuple[str, str],
    lead_time: str,
    facility_city: dict[str, str],
) -> tuple[Document, DocumentEvaluationBundle]:
    spec = _produces_assertion(ctx, "a1", pair[0], pair[1], lead_time=lead_time)
    # Prefer announcement layout for stable mid-length PRODUCES text.
    sc = _produces_doc(
        ctx,
        [spec],
        fid=pair[0],
        with_operates=0.0,
        distract_prob=0.15,
        layout="announcement",
    )
    sc.doc_id = doc_id
    sc.publication_date = old.publication_date
    sc.source_name = old.source_name
    sc.document_type = _LAYOUT_TO_TYPE[sc.layout]
    _assign_title(ctx, sc)
    doc, bundle = _render(sc, seed=M5_DOC_SEED, facility_city=facility_city)
    # Keep publication_date / source_name stable even if renderer re-samples.
    doc = doc.model_copy(
        update={
            "document_id": doc_id,
            "publication_date": old.publication_date,
            "source_name": old.source_name,
        }
    )
    return doc, bundle


def _review_entry(doc: Document, bundle: DocumentEvaluationBundle) -> dict[str, Any]:
    return {
        "document_id": doc.document_id,
        "document_type": doc.document_type.value,
        "title": doc.title,
        "publication_date": doc.publication_date.isoformat(),
        "word_count": len(doc.text.split()),
        "text": doc.text,
        "scenarios": list(bundle.extraction.scenarios),
        "assertions": [
            {
                "assertion_id": a.assertion_id,
                "predicate": a.predicate.value,
                "polarity": a.polarity.value,
                "modality": a.modality.value,
                "source_stance": a.source_stance.value,
                "relationship_attributes": (
                    a.relationship_attributes.model_dump(mode="json")
                    if hasattr(a.relationship_attributes, "model_dump")
                    else a.relationship_attributes
                ),
                "evidence_quotes": [e.quote for e in a.evidence_spans],
            }
            for a in bundle.extraction.assertions
        ],
        "eligibility": [
            {"assertion_id": e.assertion_id, "disposition": e.disposition.value}
            for e in bundle.eligibility
        ],
        "canonical_facts": [f.model_dump(mode="json") for f in bundle.canonical_facts],
        "content_hash": doc.content_hash,
    }


def apply_preflight_corrections(root: Path | None = None) -> dict[str, Any]:
    """Apply localized document corrections and refresh derived artifacts."""
    root = (root or (REPO_ROOT / "data" / "m5_world")).resolve()
    ctx = _make_ctx(root)
    facility_city = {f.id: f.city for f in ctx.reference.facilities}
    recon = load_dataset(root / M5_PARTITION / "base_graph")

    docs_by_id: dict[str, Document] = {}
    for path in (root / M5_PARTITION / "documents").glob("*.json"):
        doc = Document.model_validate_json(path.read_text(encoding="utf-8"))
        docs_by_id[doc.document_id] = doc

    bundles_by_id: dict[str, DocumentEvaluationBundle] = {}
    for path in (root / "reference" / "annotations").glob("*.json"):
        bundle = DocumentEvaluationBundle.model_validate_json(path.read_text(encoding="utf-8"))
        bundles_by_id[bundle.extraction.document_id] = bundle

    # Preflight inventory: unsupported AFFECTS corroboration
    affects_corr_docs: list[dict[str, Any]] = []
    for doc_id, bundle in sorted(bundles_by_id.items()):
        for elig in bundle.eligibility:
            assertion = next(
                a for a in bundle.extraction.assertions if a.assertion_id == elig.assertion_id
            )
            if assertion.predicate == Predicate.AFFECTS and "corroboration" in elig.disposition.value:
                ref_inc = None
                for fact in bundle.canonical_facts:
                    if fact.predicate == Predicate.AFFECTS and fact.subject_canonical_id:
                        ref_inc = fact.subject_canonical_id
                        break
                if ref_inc is None:
                    for ev in bundle.event_identities:
                        # Planned DOCINC id embeds no structured GINC; gold notes may.
                        if ev.notes and "GINC-" in ev.notes:
                            ref_inc = ev.notes
                            break
                affects_corr_docs.append(
                    {
                        "document_id": doc_id,
                        "disposition": elig.disposition.value,
                        "scenarios": list(bundle.extraction.scenarios),
                        "reference_incident_hint": ref_inc,
                        "can_create_duplicate_docinc": True,
                        "intended_as_successful_corroboration": True,
                    }
                )

    report: dict[str, Any] = {
        "affects_corroboration_documents": affects_corr_docs,
        "n_affects_corroboration_documents": len(affects_corr_docs),
        "n_reference_incidents_involved": len(
            {d.get("reference_incident_hint") for d in affects_corr_docs if d.get("reference_incident_hint")}
        ),
        "duplicate_representation_risk": True if affects_corr_docs else False,
        "incorrect_corroboration_expectation": True if affects_corr_docs else False,
        "ambiguous_lead_time_documents_before": [],
        "replaced": [],
    }

    for doc_id in AMBIGUOUS_LT_DOCS:
        bundle = bundles_by_id[doc_id]
        for assertion in bundle.extraction.assertions:
            if assertion.predicate == Predicate.PRODUCES:
                attrs = assertion.relationship_attributes
                if hasattr(attrs, "model_dump"):
                    attrs_d = attrs.model_dump(mode="json")
                elif isinstance(attrs, dict):
                    attrs_d = attrs
                else:
                    attrs_d = dict(attrs) if attrs else {}
                report["ambiguous_lead_time_documents_before"].append(
                    {
                        "document_id": doc_id,
                        "lead_time_status": attrs_d.get("lead_time_status"),
                        "lead_time_days": attrs_d.get("lead_time_days"),
                        "disposition": next(
                            e.disposition.value
                            for e in bundle.eligibility
                            if e.assertion_id == assertion.assertion_id
                        ),
                        "note": (
                            "Ambiguous stated lead time correctly blocks under M4.1; "
                            "scenario was labeled unknown_lead_time but used ambiguous values."
                        ),
                    }
                )

    # Pairs already used by unchanged PRODUCES gold
    used_pairs: set[tuple[str, str]] = set()
    for doc_id, bundle in bundles_by_id.items():
        if doc_id in AFFECTS_CORR_DOCS or doc_id in AMBIGUOUS_LT_DOCS:
            continue
        for fact in bundle.canonical_facts:
            if fact.predicate == Predicate.PRODUCES:
                used_pairs.add((fact.subject_canonical_id, fact.object_canonical_id))

    available = [
        (p.facility_id, p.item_id)
        for p in recon.produces
        if (p.facility_id, p.item_id) not in used_pairs
        and (p.facility_id, p.item_id) in ctx.structured_produces
        and ctx.unique_fac(p.facility_id)
    ]
    Random(f"{M5_DOC_SEED}:preflight-pairs").shuffle(available)

    for i, doc_id in enumerate(AFFECTS_CORR_DOCS):
        if i >= len(available):
            raise RuntimeError("insufficient structured PRODUCES pairs for AFFECTS replacement")
        pair = available[i]
        used_pairs.add(pair)
        old = docs_by_id[doc_id]
        doc, bundle = _render_replacement(
            ctx=ctx,
            doc_id=doc_id,
            old=old,
            pair=pair,
            lead_time="stated",
            facility_city=facility_city,
        )
        docs_by_id[doc_id] = doc
        bundles_by_id[doc_id] = bundle
        report["replaced"].append(
            {
                "document_id": doc_id,
                "from": "corroboration_affects",
                "to": list(bundle.extraction.scenarios),
                "pair": list(pair),
                "disposition": bundle.eligibility[0].disposition.value if bundle.eligibility else None,
            }
        )

    for doc_id in AMBIGUOUS_LT_DOCS:
        bundle = bundles_by_id[doc_id]
        id_by_mention = {i.mention_id: i.canonical_id for i in bundle.identities if i.canonical_id}
        assertion = next(a for a in bundle.extraction.assertions if a.predicate == Predicate.PRODUCES)
        subj = assertion.subject_reference
        obj = assertion.object_reference
        fid = id_by_mention.get(getattr(subj, "mention_id", None) or "")
        iid = id_by_mention.get(getattr(obj, "mention_id", None) or "")
        if not fid or not iid:
            # Fall back to product_code on item mention attributes
            raise RuntimeError(f"{doc_id}: cannot recover facility/item pair from gold identities")
        pair = (fid, iid)
        old = docs_by_id[doc_id]
        doc, bundle = _render_replacement(
            ctx=ctx,
            doc_id=doc_id,
            old=old,
            pair=pair,
            lead_time="missing",
            facility_city=facility_city,
        )
        docs_by_id[doc_id] = doc
        bundles_by_id[doc_id] = bundle
        report["replaced"].append(
            {
                "document_id": doc_id,
                "from": "unknown_lead_time_ambiguous",
                "to": list(bundle.extraction.scenarios),
                "pair": list(pair),
                "disposition": bundle.eligibility[0].disposition.value if bundle.eligibility else None,
            }
        )

    # Persist documents + annotation copies
    for doc_id, doc in docs_by_id.items():
        bundle = bundles_by_id[doc_id]
        dump_json(root / M5_PARTITION / "documents" / f"{doc_id}.json", doc)
        dump_json(root / "reference" / "annotations" / f"{doc_id}.json", bundle)
        dump_json(root / "reference" / "corpus_eval_bundle" / "documents" / f"{doc_id}.json", doc)
        dump_json(root / "reference" / "corpus_eval_bundle" / "annotations" / f"{doc_id}.json", bundle)

    documents = [docs_by_id[k] for k in sorted(docs_by_id)]
    bundles = [bundles_by_id[k] for k in sorted(bundles_by_id)]
    _validate(documents, bundles, date.fromisoformat(M5_AS_OF_DATE))

    # Confirm no remaining AFFECTS corroboration gold
    remaining = []
    for bundle in bundles:
        for elig in bundle.eligibility:
            assertion = next(
                a for a in bundle.extraction.assertions if a.assertion_id == elig.assertion_id
            )
            if assertion.predicate == Predicate.AFFECTS and "corroboration" in elig.disposition.value:
                remaining.append(bundle.extraction.document_id)
    report["remaining_affects_corroboration"] = remaining

    # Review + pilot review artifacts (full rendered text for focus docs)
    old_review = json.loads((root / "reports" / "annotation_review_sample.json").read_text(encoding="utf-8"))
    review_ids = [r["document_id"] for r in old_review]
    for required in FOCUS_REVIEW_IDS:
        if required not in review_ids:
            review_ids.append(required)
    review = [_review_entry(docs_by_id[i], bundles_by_id[i]) for i in review_ids]
    dump_json(root / "reports" / "annotation_review_sample.json", review)
    dump_json(
        root / "reports" / "pilot_document_review.json",
        [_review_entry(docs_by_id[i], bundles_by_id[i]) for i in PILOT_DOCUMENT_IDS],
    )
    dump_json(
        root / "reports" / "preflight_focus_documents.json",
        [_review_entry(docs_by_id[i], bundles_by_id[i]) for i in FOCUS_REVIEW_IDS],
    )

    # Runtime manifest
    dump_json(
        root / M5_PARTITION / "manifest.json",
        {
            "partition": M5_PARTITION,
            "world_version": M5_WORLD_VERSION,
            "benchmark_as_of_date": M5_AS_OF_DATE,
            "n_documents": len(documents),
            "documents": [
                {
                    "document_id": d.document_id,
                    "relative_path": f"documents/{d.document_id}.json",
                    "document_type": d.document_type.value,
                    "content_hash": d.content_hash,
                }
                for d in documents
            ],
            "notes": (
                "Runtime inputs only. Stage B preflight corrected AFFECTS corroboration "
                "and ambiguous lead-time unknown scenarios."
            ),
            "preflight_corrected_at": datetime.now(timezone.utc).isoformat(),
        },
    )

    # Extraction plan with relative ledger path and pilot ceilings
    plan = build_extraction_runner_plan(
        document_ids=[d.document_id for d in documents],
        pilot_document_ids=list(PILOT_DOCUMENT_IDS),
        ledger_path=Path(DEFAULT_LEDGER_REL),
        max_cumulative_usd=1.0,
        max_paid_requests=42,
    )
    plan_dict = plan.to_dict()
    plan_dict["ledger_path"] = DEFAULT_LEDGER_REL
    (root / "reports" / "extraction_runner_plan.json").write_text(
        json.dumps(plan_dict, indent=2) + "\n", encoding="utf-8"
    )

    # Scenario count refresh for documentary section of suitability (lightweight)
    from collections import Counter

    tag_counts: Counter[str] = Counter()
    for bundle in bundles:
        for tag in bundle.extraction.scenarios:
            tag_counts[tag] += 1
    dump_json(
        root / "reports" / "documentary_scenario_counts.json",
        {"n_documents": len(documents), "scenario_tag_counts": dict(sorted(tag_counts.items()))},
    )

    fingerprints = _file_fingerprint(root)
    aggregate = hashlib.sha256(json.dumps(fingerprints, sort_keys=True).encode("utf-8")).hexdigest()
    dump_json(
        root / "integrity_manifest.json",
        {
            "world_version": M5_WORLD_VERSION,
            "aggregate_sha256": aggregate,
            "n_files": len(fingerprints),
            "files": fingerprints,
            "preflight": "stage_b_consistency_corrections",
        },
    )
    # Recompute after integrity write (integrity file is included in fingerprint)
    fingerprints = _file_fingerprint(root)
    aggregate = hashlib.sha256(json.dumps(fingerprints, sort_keys=True).encode("utf-8")).hexdigest()
    dump_json(
        root / "integrity_manifest.json",
        {
            "world_version": M5_WORLD_VERSION,
            "aggregate_sha256": aggregate,
            "n_files": len(fingerprints),
            "files": fingerprints,
            "preflight": "stage_b_consistency_corrections",
        },
    )
    # Final fingerprint excluding FREEZE only (integrity is part of aggregate body)
    fingerprints = _file_fingerprint(root)
    # Integrity file hash changes when we write aggregate self-reference; exclude integrity
    # from the aggregate body the same way FREEZE is excluded — but Stage A included it.
    # Match Stage A: fingerprint everything except FREEZE, write integrity with that aggregate
    # computed *before* writing integrity. So compute without integrity file:
    fps_no_integrity = {k: v for k, v in fingerprints.items() if k != "integrity_manifest.json"}
    # Actually Stage A fingerprints after writing all other files then writes integrity with
    # fingerprints that do NOT include integrity_manifest itself (because it didn't exist yet).
    # Replicate that: fingerprint excluding FREEZE and integrity, then write integrity.
    fps: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name in {"FREEZE.json", "integrity_manifest.json"}:
            continue
        fps[str(path.relative_to(root))] = _sha256_file(path)
    aggregate = hashlib.sha256(json.dumps(fps, sort_keys=True).encode("utf-8")).hexdigest()
    # Stage A included integrity in a second pass... Looking at build.py: fingerprints = all
    # except FREEZE, written AFTER integrity does not exist, so integrity is NOT in fingerprint.
    # Wait - order is: write integrity with fingerprints of everything except FREEZE. At that
    # moment integrity doesn't exist yet, so it's not in fingerprints. Then FREEZE uses same
    # aggregate. Good.
    dump_json(
        root / "integrity_manifest.json",
        {
            "world_version": M5_WORLD_VERSION,
            "aggregate_sha256": aggregate,
            "n_files": len(fps),
            "files": fps,
            "preflight": "stage_b_consistency_corrections",
        },
    )
    dump_json(
        root / "FREEZE.json",
        {
            "world_version": M5_WORLD_VERSION,
            "frozen_at": datetime.now(timezone.utc).isoformat(),
            "aggregate_sha256": aggregate,
            "stage": "A+B_preflight",
            "paid_extraction_executed": False,
            "notes": (
                "Stage B preflight: replaced unsupported AFFECTS corroboration with "
                "PRODUCES corroboration; unknown lead-time docs use missing (not ambiguous)."
            ),
        },
    )

    report["aggregate_sha256"] = aggregate
    report["pilot_document_ids"] = list(PILOT_DOCUMENT_IDS)
    report["corrected_at"] = datetime.now(timezone.utc).isoformat()
    dump_json(root / "reports" / "preflight_corrections.json", report)
    return report


def main() -> int:
    report = apply_preflight_corrections()
    print(json.dumps({
        "ok": not report.get("remaining_affects_corroboration"),
        "n_affects_corroboration_before": report["n_affects_corroboration_documents"],
        "n_replaced": len(report["replaced"]),
        "remaining_affects_corroboration": report["remaining_affects_corroboration"],
        "aggregate_sha256": report["aggregate_sha256"],
        "pilot_document_ids": report["pilot_document_ids"],
    }, indent=2))
    return 0 if not report.get("remaining_affects_corroboration") else 1


if __name__ == "__main__":
    raise SystemExit(main())
