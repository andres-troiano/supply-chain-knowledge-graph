"""Documentary generation layer for M5.0 Stage A."""

from supply_chain_kg.evaluation.m5_world.documents.generate import (
    DocumentaryCorpusResult,
    generate_documentary_corpus,
)
from supply_chain_kg.evaluation.m5_world.documents.scenarios import (
    DocumentScenario,
    plan_scenarios,
)

__all__ = [
    "DocumentScenario",
    "DocumentaryCorpusResult",
    "generate_documentary_corpus",
    "plan_scenarios",
]
