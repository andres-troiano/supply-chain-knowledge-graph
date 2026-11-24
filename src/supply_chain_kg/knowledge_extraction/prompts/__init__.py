"""Versioned extraction prompts for M3.2."""

from supply_chain_kg.knowledge_extraction.prompts.catalog import (
    PROMPT_L1_ZERO_SHOT,
    PROMPT_L2_FEW_SHOT,
    get_prompt_configuration,
    list_prompt_configurations,
)

__all__ = [
    "PROMPT_L1_ZERO_SHOT",
    "PROMPT_L2_FEW_SHOT",
    "get_prompt_configuration",
    "list_prompt_configurations",
]
