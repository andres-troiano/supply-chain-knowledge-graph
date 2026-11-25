"""Prepare combined structured + documentary provenance for Stage B materialization.

Stage A verifies the merge path with controlled (mock) documentary bundles.
The actual L2-derived ConstructionRunResult is produced in Stage B.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from supply_chain_kg.integration.reconstruction import ReconstructionResult
from supply_chain_kg.knowledge_construction.models import ConstructionRunResult
from supply_chain_kg.knowledge_extraction.models import Document
from supply_chain_kg.provenance.documentary import (
    build_documentary_provenance,
    merge_provenance_bundles,
)
from supply_chain_kg.provenance.models import ProvenanceBundle
from supply_chain_kg.provenance.structured import build_structured_provenance


def prepare_combined_provenance(
    *,
    reconstruction: ReconstructionResult,
    sources,
    documents: list[Document],
    construction_run: ConstructionRunResult,
    dataset_id: str = "m5_development",
) -> ProvenanceBundle:
    """Build and merge structured + documentary provenance bundles."""
    structured = build_structured_provenance(
        reconstruction, sources, dataset_id=dataset_id
    )
    documentary = build_documentary_provenance(construction_run, documents)
    return merge_provenance_bundles(structured, documentary)


def write_construction_run_json(path: Path, run: ConstructionRunResult) -> None:
    """Persist ConstructionRunResult for materialize --construction-run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_construction_run_json(path: Path) -> ConstructionRunResult:
    return ConstructionRunResult.model_validate_json(path.read_text(encoding="utf-8"))


def provenance_bundle_summary(bundle: ProvenanceBundle) -> dict[str, Any]:
    return {
        "documents": len(bundle.documents),
        "assertions": len(bundle.assertions),
        "decisions": len(bundle.decisions),
        "facts": len(bundle.facts),
        "attribute_facts": len(bundle.attribute_facts),
        "source_records": len(bundle.source_records),
        "support_links": len(bundle.support_links),
        "relationship_fact_bindings": len(bundle.relationship_fact_bindings),
        "metadata": dict(bundle.metadata),
    }


def write_provenance_summary(path: Path, bundle: ProvenanceBundle) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(provenance_bundle_summary(bundle), indent=2) + "\n",
        encoding="utf-8",
    )
