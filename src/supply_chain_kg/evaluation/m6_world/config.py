"""M6.0 evaluation world configuration.

Separate seeds, identity prefix, and root from the frozen M5.0 development world.
Generator scale matches M5.0; construction configurations remain frozen.
"""

from __future__ import annotations

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.generator import GeneratorConfig
from supply_chain_kg.evaluation.m5_world.world_spec import WorldBuildSpec

M6_WORLD_VERSION = "m6.0-world-1.0.0"
M6_DATASET_ROOT_NAME = "m6_world"
M6_PARTITION = "development"
M6_AS_OF_DATE = "2026-06-01"
M6_TARGET_DOCUMENTS = 110

M6_DEV_CONFIG = GeneratorConfig(
    partition=M6_PARTITION,
    seed=20261201,
    n_suppliers=40,
    facilities_per_supplier_min=1,
    facilities_per_supplier_max=2,
    n_items=200,
    n_customers=40,
    n_orders=350,
    n_incidents=40,
    n_no_match_suppliers=6,
    n_no_match_facilities=8,
    id_prefix="E",
    multi_facility_incident_rate=0.25,
)

M6_COVERAGE_SEED = 20261201
M6_ALIAS_SEED = 20261202
M6_TOPOLOGY_SEED = 20261203
M6_DOC_SEED = 20261204

M6_WORLD_SPEC = WorldBuildSpec(
    world_version=M6_WORLD_VERSION,
    dataset_root_name=M6_DATASET_ROOT_NAME,
    partition=M6_PARTITION,
    as_of_date=M6_AS_OF_DATE,
    generator_config=M6_DEV_CONFIG,
    coverage_seed=M6_COVERAGE_SEED,
    alias_seed=M6_ALIAS_SEED,
    topology_seed=M6_TOPOLOGY_SEED,
    document_seed=M6_DOC_SEED,
    target_documents=M6_TARGET_DOCUMENTS,
    document_id_prefix="EDOC",
    item_catalog_version="m6.0-item-catalog-1.0.0",
    annotation_version="m6.0-annotations-1.0.0",
    topology_extension_version="m6.0-topology-ext-1.0.0",
    ledger_rel="extraction_output/m6_usage_ledger.json",
    extraction_out_rel="extraction_output/m6_full",
    structured_dataset_id="m6_development",
)


def default_m6_root():
    return REPO_ROOT / "data" / M6_DATASET_ROOT_NAME
