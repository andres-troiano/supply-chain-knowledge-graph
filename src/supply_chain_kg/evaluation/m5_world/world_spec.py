"""Injectable Stage A/B world build specification.

M5 defaults preserve historical behaviour; M6 supplies a distinct instance.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.generator import GeneratorConfig


@dataclass(frozen=True)
class WorldBuildSpec:
    """Parameters for offline Stage A generation and Stage B path resolution."""

    world_version: str
    dataset_root_name: str
    partition: str
    as_of_date: str
    generator_config: GeneratorConfig
    coverage_seed: int
    alias_seed: int
    topology_seed: int
    document_seed: int
    target_documents: int
    document_id_prefix: str
    item_catalog_version: str
    annotation_version: str
    topology_extension_version: str
    ledger_rel: str
    extraction_out_rel: str
    structured_dataset_id: str
    n_doc_only_produces: int = 20
    n_doc_only_incidents: int = 18
    n_corroboration: int = 20
    n_topology_families: int = 12

    def default_root(self) -> Path:
        return REPO_ROOT / "data" / self.dataset_root_name

    def ledger_path(self) -> Path:
        return REPO_ROOT / self.ledger_rel

    def extraction_out_dir(self) -> Path:
        return REPO_ROOT / self.extraction_out_rel

    def archive_dir(self, world_root: Path | None = None) -> Path:
        root = world_root or self.default_root()
        return root / "archives" / "l2_extraction"


def m5_world_spec() -> WorldBuildSpec:
    """Historical M5.0 specification (unchanged seeds and paths)."""
    from supply_chain_kg.evaluation.m5_world.config import (
        M5_ALIAS_SEED,
        M5_AS_OF_DATE,
        M5_COVERAGE_SEED,
        M5_DATASET_ROOT_NAME,
        M5_DEV_CONFIG,
        M5_DOC_SEED,
        M5_PARTITION,
        M5_TARGET_DOCUMENTS,
        M5_TOPOLOGY_SEED,
        M5_WORLD_VERSION,
        TOPOLOGY_EXTENSION_VERSION,
    )

    return WorldBuildSpec(
        world_version=M5_WORLD_VERSION,
        dataset_root_name=M5_DATASET_ROOT_NAME,
        partition=M5_PARTITION,
        as_of_date=M5_AS_OF_DATE,
        generator_config=M5_DEV_CONFIG,
        coverage_seed=M5_COVERAGE_SEED,
        alias_seed=M5_ALIAS_SEED,
        topology_seed=M5_TOPOLOGY_SEED,
        document_seed=M5_DOC_SEED,
        target_documents=M5_TARGET_DOCUMENTS,
        document_id_prefix="GDOC",
        item_catalog_version="m5.0-item-catalog-1.0.0",
        annotation_version="m5.0-annotations-1.0.0",
        topology_extension_version=TOPOLOGY_EXTENSION_VERSION,
        ledger_rel="extraction_output/m5_usage_ledger.json",
        extraction_out_rel="extraction_output/m5_full",
        structured_dataset_id="m5_development",
    )


def resolve_world_spec(world_root: Path) -> WorldBuildSpec:
    """Map a world root directory name to its build specification."""
    name = world_root.resolve().name
    if name == "m6_world":
        from supply_chain_kg.evaluation.m6_world.config import M6_WORLD_SPEC

        return M6_WORLD_SPEC
    return m5_world_spec()
