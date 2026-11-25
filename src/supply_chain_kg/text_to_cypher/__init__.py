"""M5.2 Controlled Text-to-Cypher retrieval (offline implementation stage)."""

from supply_chain_kg.text_to_cypher.candidates import (
    retrieve_entity_candidates,
    verify_known_entities,
)
from supply_chain_kg.text_to_cypher.config import TextToCypherConfig
from supply_chain_kg.text_to_cypher.execute import execute_validated_query, open_read_session
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import (
    EntityCandidate,
    ExecutionLimits,
    KnownEntity,
    ProviderCypherGeneration,
)
from supply_chain_kg.text_to_cypher.pipeline import retrieve_text_to_cypher
from supply_chain_kg.text_to_cypher.prompt import build_prompt_bundle
from supply_chain_kg.text_to_cypher.schema import SCHEMA_VERSION, schema_document
from supply_chain_kg.text_to_cypher.validate import subset_documentation, validate_cypher

__all__ = [
    "SCHEMA_VERSION",
    "TextToCypherConfig",
    "CypherGenerator",
    "KnownEntity",
    "EntityCandidate",
    "ExecutionLimits",
    "ProviderCypherGeneration",
    "retrieve_text_to_cypher",
    "retrieve_entity_candidates",
    "verify_known_entities",
    "validate_cypher",
    "execute_validated_query",
    "open_read_session",
    "build_prompt_bundle",
    "schema_document",
    "subset_documentation",
]
