"""Simulated generation and repair behavior (no paid API)."""

from __future__ import annotations

from supply_chain_kg.text_to_cypher.config import TextToCypherConfig
from supply_chain_kg.text_to_cypher.generator import CypherGenerator
from supply_chain_kg.text_to_cypher.models import GenerationStatus, ProviderCypherGeneration
from supply_chain_kg.text_to_cypher.prompt import build_prompt_bundle, prompt_material_hash


def test_prompt_bundle_is_versioned():
    bundle = build_prompt_bundle("Which items does FAC-001 produce?")
    assert bundle["prompt_hash"] == prompt_material_hash()
    assert "USED_IN" in bundle["messages"][1]["content"]
    assert len(bundle["messages"]) == 2


def test_simulated_generation_and_invalid_structured_output():
    def responder(q, meta):
        return {
            "status": "query_generated",
            "cypher": "MATCH (f:Facility {id: $facility_id}) RETURN f.name AS name",
            "parameters": {"facility_id": "FAC-001"},
        }

    gen = CypherGenerator(
        config=TextToCypherConfig(mode="simulated"),
        simulated_responder=responder,
    )
    attempt = gen.generate("name of FAC-001")
    assert attempt.status == GenerationStatus.QUERY_GENERATED.value
    assert attempt.cache_status == "simulated"
    assert attempt.parameters["facility_id"] == "FAC-001"


def test_abstention_states():
    def responder(q, meta):
        return {
            "status": "unsupported",
            "cypher": None,
            "parameters": {},
            "abstention_reason": "capacity unknown",
        }

    gen = CypherGenerator(
        config=TextToCypherConfig(mode="simulated"),
        simulated_responder=responder,
    )
    attempt = gen.generate("What is available capacity tomorrow?")
    assert attempt.status == "unsupported"
    assert attempt.cypher is None


def test_paid_mode_blocked_without_allow():
    gen = CypherGenerator(config=TextToCypherConfig(mode="cached_only", allow_paid_api=False))
    attempt = gen.generate("Anything")
    assert attempt.error
    assert "not authorized" in (attempt.error or "").lower() or "cache_miss" in (
        attempt.abstention_reason or ""
    )
