"""M5.0 development world configuration (Option B).

Independent seed and identity prefix from historical M2 (D/T) and M3 (M3D/M3T).
"""

from __future__ import annotations

from supply_chain_kg.evaluation.generator import GeneratorConfig

M5_WORLD_VERSION = "m5.0-world-1.0.0"
M5_DATASET_ROOT_NAME = "m5_world"
M5_PARTITION = "development"
M5_AS_OF_DATE = "2026-06-01"

# New moderate configuration: smaller than historical M2 DEV, richer than M3.
M5_DEV_CONFIG = GeneratorConfig(
    partition=M5_PARTITION,
    seed=20261125,
    n_suppliers=40,
    facilities_per_supplier_min=1,
    facilities_per_supplier_max=2,
    n_items=200,
    n_customers=40,
    n_orders=350,
    n_incidents=40,
    n_no_match_suppliers=6,
    n_no_match_facilities=8,
    id_prefix="G",
    multi_facility_incident_rate=0.25,
)

# Documentary corpus targets
M5_TARGET_DOCUMENTS = 110
M5_COVERAGE_SEED = 20261125
M5_ALIAS_SEED = 20261126
M5_TOPOLOGY_SEED = 20261127
M5_DOC_SEED = 20261128

TOPOLOGY_EXTENSION_VERSION = "m5.0-topology-ext-1.0.0"
