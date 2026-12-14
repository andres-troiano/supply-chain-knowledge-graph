"""Command-line interface for ingestion and competency queries."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from supply_chain_kg.config import Settings, get_settings
from supply_chain_kg.database import neo4j_session, verify_connectivity
from supply_chain_kg.ingestion import ingest_from_directory
from supply_chain_kg import queries


def _json_print(payload: Any) -> None:
    print(json.dumps(payload, indent=2, default=str))


def cmd_ping(settings: Settings) -> int:
    ok = verify_connectivity(settings)
    _json_print({"uri": settings.neo4j_uri, "connected": ok})
    return 0 if ok else 1


def cmd_ingest(settings: Settings) -> int:
    data_dir = settings.resolve_data_dir()
    with neo4j_session(settings) as session:
        stats = ingest_from_directory(session, data_dir)
    _json_print({"data_dir": str(data_dir), "stats": stats.__dict__})
    return 0


def cmd_query(settings: Settings, args: argparse.Namespace) -> int:
    depth = args.max_depth if args.max_depth is not None else settings.max_traversal_depth
    with neo4j_session(settings) as session:
        if args.question == "q1":
            result = queries.facility_production(session, args.facility_id)
        elif args.question == "q2":
            result = queries.direct_dependencies(session, args.item_id)
        elif args.question == "q3":
            result = queries.transitive_dependencies(session, args.item_id, max_depth=depth)
        elif args.question == "q4":
            result = queries.order_exposure(session, args.incident_id, max_depth=depth)
        elif args.question == "q5":
            result = queries.customer_exposure(session, args.incident_id, max_depth=depth)
        elif args.question == "q6":
            result = queries.alternative_sources(session, args.incident_id)
        elif args.question == "q7":
            result = queries.single_source_items(session)
        else:
            raise ValueError(f"Unknown question: {args.question}")
    _json_print(result)
    return 0


def cmd_relational(settings: Settings, args: argparse.Namespace) -> int:
    from supply_chain_kg.relational_baseline import (
        load_sqlite_from_dataset,
        pending_order_exposure_sql,
    )
    from supply_chain_kg.ingestion import prepare_dataset

    dataset = prepare_dataset(settings.resolve_data_dir())
    conn = load_sqlite_from_dataset(dataset)
    try:
        orders = pending_order_exposure_sql(conn, args.incident_id, max_depth=args.max_depth or 10)
    finally:
        conn.close()
    _json_print({"incident_id": args.incident_id, "orders": orders, "engine": "sqlite"})
    return 0


def cmd_integrate_fixture(settings: Settings, args: argparse.Namespace) -> int:
    """Resolve M1-derived heterogeneous sources with deployable matchers only."""
    from supply_chain_kg.evaluation.m1_fixture import (
        FIXTURE_ROOT,
        build_m1_heterogeneous_sources,
        write_m1_fixture,
    )
    from supply_chain_kg.entity_resolution.resolver import default_configurations, resolve_entities
    from supply_chain_kg.integration.adapters import (
        build_master_catalog,
        extract_matching_records,
        load_heterogeneous_sources,
    )
    from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
    from supply_chain_kg.provenance.structured import build_structured_provenance
    from supply_chain_kg.provenance.write import ingest_dataset_with_provenance

    write_m1_fixture(FIXTURE_ROOT)
    sources = (
        load_heterogeneous_sources(FIXTURE_ROOT)
        if args.from_files
        else build_m1_heterogeneous_sources()
    )
    catalog = build_master_catalog(sources.erp)
    records = extract_matching_records(sources)
    method = args.method.upper()
    if method == "E0":
        raise ValueError(
            "E0 oracle is evaluation-only and is not available from integrate-fixture. "
            "Use: supply-chain-kg-benchmark run --partition m1_fixture "
            "or supply-chain-kg evaluate-oracle-fixture"
        )
    configs = default_configurations()
    if method not in configs:
        raise ValueError(f"Unknown method {method}; expected E1-E4")
    bundle = resolve_entities(records, catalog, configs[method])
    result = reconstruct_canonical_dataset(sources, bundle)
    payload: dict[str, Any] = {
        "method": method,
        "accepted": sum(1 for d in bundle.decisions if d.decision_status.value == "accepted"),
        "ambiguous": sum(1 for d in bundle.decisions if d.decision_status.value == "ambiguous"),
        "unresolved": sum(1 for d in bundle.decisions if d.decision_status.value == "unresolved"),
        "quarantined": len(result.quarantined),
        "incomplete_incidents": result.incomplete_incidents,
        "dataset_incidents": len(result.dataset.incidents),
        "dataset_produces": len(result.dataset.produces),
    }
    if args.ingest:
        prov = build_structured_provenance(
            result, sources, resolution=bundle, dataset_id="m2_fixture"
        )
        with neo4j_session(settings) as session:
            stats = ingest_dataset_with_provenance(session, result.dataset, prov)
        payload["ingestion"] = {
            "canonical": stats.canonical.__dict__,
            "provenance": {
                "facts": stats.facts,
                "source_records": stats.source_records,
                "support_links": stats.support_links,
                "attribute_facts": stats.attribute_facts,
            },
        }
    _json_print(payload)
    return 0


def cmd_evaluate_oracle_fixture(settings: Settings, args: argparse.Namespace) -> int:
    """Evaluation-only oracle reconstruction of the M1-derived fixture."""
    from supply_chain_kg.evaluation.m1_fixture import (
        FIXTURE_ROOT,
        build_m1_ground_truth,
        build_m1_heterogeneous_sources,
        write_m1_fixture,
    )
    from supply_chain_kg.evaluation.oracle import resolve_with_oracle
    from supply_chain_kg.integration.adapters import (
        extract_matching_records,
        load_heterogeneous_sources,
    )
    from supply_chain_kg.integration.reconstruction import reconstruct_canonical_dataset
    from supply_chain_kg.provenance.structured import build_structured_provenance
    from supply_chain_kg.provenance.write import ingest_dataset_with_provenance

    write_m1_fixture(FIXTURE_ROOT)
    sources = (
        load_heterogeneous_sources(FIXTURE_ROOT)
        if args.from_files
        else build_m1_heterogeneous_sources()
    )
    bundle = resolve_with_oracle(extract_matching_records(sources), build_m1_ground_truth())
    result = reconstruct_canonical_dataset(sources, bundle)
    payload: dict[str, Any] = {
        "method": "E0",
        "evaluation_only": True,
        "accepted": sum(1 for d in bundle.decisions if d.decision_status.value == "accepted"),
        "unresolved": sum(
            1 for d in bundle.decisions if d.decision_status.value == "unresolved"
        ),
        "quarantined": len(result.quarantined),
        "dataset_incidents": len(result.dataset.incidents),
        "dataset_produces": len(result.dataset.produces),
    }
    if args.ingest:
        prov = build_structured_provenance(
            result, sources, resolution=bundle, dataset_id="m2_oracle_fixture"
        )
        with neo4j_session(settings) as session:
            stats = ingest_dataset_with_provenance(session, result.dataset, prov)
        payload["ingestion"] = {
            "canonical": stats.canonical.__dict__,
            "provenance": {
                "facts": stats.facts,
                "source_records": stats.source_records,
                "support_links": stats.support_links,
            },
        }
    _json_print(payload)
    return 0


def cmd_corpus(args: argparse.Namespace) -> int:
    """M3.1 corpus validation, statistics, and inspection (no Neo4j writes)."""
    from supply_chain_kg.evaluation.document_corpus.statistics import (
        corpus_statistics,
        partition_statistics,
    )
    from supply_chain_kg.evaluation.document_corpus.validation import (
        load_annotation_bundle,
        validate_corpus,
        validate_partition,
    )
    from supply_chain_kg.knowledge_extraction.corpus import (
        DOCUMENTS_ROOT,
        document_input_view,
        load_document,
        load_partition_documents,
        partition_root,
    )

    root = Path(args.root) if args.root else DOCUMENTS_ROOT
    action = args.corpus_action

    if action == "validate":
        if args.partition:
            result = validate_partition(args.partition, root=root)
        else:
            result = validate_corpus(root=root)
        payload = {
            "ok": result.ok,
            "errors": [e.__dict__ for e in result.errors],
            "warnings": [w.__dict__ for w in result.warnings],
        }
        _json_print(payload)
        return 0 if result.ok else 1

    if action == "stats":
        if args.partition:
            _json_print(partition_statistics(args.partition, root=root))
        else:
            _json_print(corpus_statistics(root=root))
        return 0

    if action == "list":
        partition = args.partition or "fixture"
        docs = load_partition_documents(partition, root=root)
        _json_print(
            {
                "partition": partition,
                "documents": [
                    {
                        "document_id": d.document_id,
                        "document_type": d.document_type.value,
                        "title": d.title,
                        "publication_date": d.publication_date.isoformat(),
                        "text_length": len(d.text),
                        "content_hash": d.content_hash,
                    }
                    for d in docs
                ],
            }
        )
        return 0

    if action == "inspect":
        partition = args.partition or "fixture"
        if not args.document_id:
            raise ValueError("inspect requires --document-id")
        if partition == "heldout_test" and not args.allow_heldout:
            raise ValueError(
                "Refusing to inspect held-out documents without --allow-heldout "
                "(experimental leakage control)."
            )
        doc_path = partition_root(partition, root) / "documents" / f"{args.document_id}.json"
        ann_path = partition_root(partition, root) / "annotations" / f"{args.document_id}.json"
        doc = load_document(doc_path)
        payload: dict[str, Any] = {"document": document_input_view(doc)}
        if args.with_annotations:
            payload["annotations"] = load_annotation_bundle(ann_path).model_dump(mode="json")
        _json_print(payload)
        return 0

    if action == "verify-hashes":
        from supply_chain_kg.evaluation.document_corpus.integrity import verify_integrity_manifest
        from supply_chain_kg.knowledge_extraction.corpus import load_partition_manifest
        from supply_chain_kg.knowledge_extraction.models import content_hash_for_text

        partitions = [args.partition] if args.partition else ["fixture", "development", "heldout_test"]
        mismatches = []
        for partition in partitions:
            manifest = load_partition_manifest(partition, root=root)
            for entry in manifest.documents:
                doc = load_document(partition_root(partition, root) / entry.relative_path)
                computed = content_hash_for_text(doc.text)
                if computed != entry.content_hash or computed != doc.content_hash:
                    mismatches.append(
                        {
                            "partition": partition,
                            "document_id": entry.document_id,
                            "manifest_hash": entry.content_hash,
                            "document_hash": doc.content_hash,
                            "computed_hash": computed,
                        }
                    )
        integrity_errors = verify_integrity_manifest(root) if args.partition is None else []
        _json_print(
            {
                "ok": not mismatches and not integrity_errors,
                "mismatches": mismatches,
                "integrity_errors": integrity_errors,
            }
        )
        return 0 if not mismatches and not integrity_errors else 1

    raise ValueError(f"Unknown corpus action: {action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="supply-chain-kg",
        description="Supply Chain Knowledge Graph — M1/M2/M3.1 CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ping", help="Verify Neo4j connectivity")
    sub.add_parser("ingest", help="Validate and ingest the synthetic dataset")

    q = sub.add_parser("query", help="Run a competency question")
    q.add_argument(
        "question",
        choices=["q1", "q2", "q3", "q4", "q5", "q6", "q7"],
        help="Competency question id",
    )
    q.add_argument("--facility-id", dest="facility_id")
    q.add_argument("--item-id", dest="item_id")
    q.add_argument("--incident-id", dest="incident_id")
    q.add_argument("--max-depth", type=int, default=None)

    r = sub.add_parser("relational", help="Run the SQLite relational baseline exposure query")
    r.add_argument("--incident-id", required=True)
    r.add_argument("--max-depth", type=int, default=10)

    integ = sub.add_parser(
        "integrate-fixture",
        help="Run M2 integration on the M1-derived heterogeneous fixture (E1–E4 only)",
    )
    integ.add_argument(
        "--method",
        default="E1",
        help="Deployable matching method: E1, E2, E3, or E4 (default: E1)",
    )
    integ.add_argument(
        "--from-files",
        action="store_true",
        help="Load fixture CSVs from data/heterogeneous/m1_fixture",
    )
    integ.add_argument(
        "--ingest",
        action="store_true",
        help="Ingest reconstructed canonical dataset into configured Neo4j",
    )

    oracle = sub.add_parser(
        "evaluate-oracle-fixture",
        help="EVALUATION-ONLY: oracle (E0) reconstruction of the M1-derived fixture",
    )
    oracle.add_argument("--from-files", action="store_true")
    oracle.add_argument(
        "--ingest",
        action="store_true",
        help="Ingest oracle-reconstructed dataset into configured Neo4j",
    )

    corpus = sub.add_parser(
        "corpus",
        help="M3.1 document corpus validate / stats / inspect (no graph writes)",
    )
    corpus_sub = corpus.add_subparsers(dest="corpus_action", required=True)
    for action, help_text in [
        ("validate", "Validate documents, annotations, evidence, and graphs"),
        ("stats", "Compute corpus statistics from artifacts"),
        ("list", "List documents in a partition"),
        ("inspect", "Inspect a fixture/development document"),
        ("verify-hashes", "Verify document content hashes against manifests"),
    ]:
        p = corpus_sub.add_parser(action, help=help_text)
        p.add_argument(
            "--partition",
            choices=["fixture", "development", "heldout_test"],
            default=None,
        )
        p.add_argument(
            "--root",
            default=None,
            help="Optional alternate data/documents root",
        )
        if action == "inspect":
            p.add_argument("--document-id", required=True)
            p.add_argument(
                "--with-annotations",
                action="store_true",
                help="Include evaluation-only gold annotations in output",
            )
            p.add_argument(
                "--allow-heldout",
                action="store_true",
                help="Permit inspecting held-out documents (discouraged before M3.4)",
            )

    export = sub.add_parser(
        "export-rdf",
        help="Read-only RDF export of an accepted canonical snapshot",
    )
    export.add_argument("--world", required=True, choices=["m1", "m5-development"])
    export.add_argument("--uri", required=True)
    export.add_argument("--user", default="neo4j")
    export.add_argument("--password", required=True)
    export.add_argument("--database", default="neo4j")
    export.add_argument("--snapshot-id", default=None)
    export.add_argument("--out", required=True)
    export.add_argument("--smoke", action="store_true")
    export.add_argument("--allow-development-read", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = get_settings()

    try:
        if args.command == "ping":
            return cmd_ping(settings)
        if args.command == "ingest":
            return cmd_ingest(settings)
        if args.command == "query":
            if args.question == "q1" and not args.facility_id:
                parser.error("q1 requires --facility-id")
            if args.question in {"q2", "q3"} and not args.item_id:
                parser.error(f"{args.question} requires --item-id")
            if args.question in {"q4", "q5", "q6"} and not args.incident_id:
                parser.error(f"{args.question} requires --incident-id")
            return cmd_query(settings, args)
        if args.command == "relational":
            return cmd_relational(settings, args)
        if args.command == "integrate-fixture":
            return cmd_integrate_fixture(settings, args)
        if args.command == "evaluate-oracle-fixture":
            return cmd_evaluate_oracle_fixture(settings, args)
        if args.command == "corpus":
            return cmd_corpus(args)
        if args.command == "export-rdf":
            from supply_chain_kg.ontology.export.__main__ import main as export_main

            forwarded = [
                "--world",
                args.world,
                "--uri",
                args.uri,
                "--user",
                args.user,
                "--password",
                args.password,
                "--database",
                args.database,
                "--out",
                args.out,
            ]
            if args.snapshot_id:
                forwarded.extend(["--snapshot-id", args.snapshot_id])
            if args.smoke:
                forwarded.append("--smoke")
            if args.allow_development_read:
                forwarded.append("--allow-development-read")
            return export_main(forwarded)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {exc}", file=sys.stderr)
        return 1

    parser.error(f"Unhandled command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
