"""M6.1 evaluation-only benchmark reference helpers (R-source / thin structural ops)."""

from supply_chain_kg.evaluation.m6_world.benchmark.r_source import (
    M6_BOM_DEPTH,
    load_structured_r_source,
    with_admissible_documentary_produces,
)

__all__ = [
    "M6_BOM_DEPTH",
    "load_structured_r_source",
    "with_admissible_documentary_produces",
]
