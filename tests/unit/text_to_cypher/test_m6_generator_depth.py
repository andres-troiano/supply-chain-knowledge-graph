"""C2 generator receives M6 depth while validator ceiling stays 17."""

from __future__ import annotations

from supply_chain_kg.text_to_cypher.models import ExecutionLimits, GenerationAttempt, GenerationStatus
from supply_chain_kg.text_to_cypher.pipeline import retrieve_text_to_cypher


class RecordingGenerator:
    def __init__(self) -> None:
        self.depths: list[int] = []
        self.config = type("Cfg", (), {"prompt_configuration_id": "test", "inference": type("Inf", (), {"model": "test"})(), "configuration_id": "test"})()

    def generate(self, question, **kwargs):  # noqa: ANN001
        self.depths.append(int(kwargs.get("max_variable_length_depth")))
        return GenerationAttempt(
            attempt_index=0,
            status=GenerationStatus.ABSTAINED.value
            if hasattr(GenerationStatus, "ABSTAINED")
            else GenerationStatus.UNSUPPORTED.value,
            cypher=None,
            parameters={},
            abstention_reason="recorded",
            cache_status="simulated",
        )


def test_generator_depth_can_differ_from_validator_ceiling(monkeypatch):
    class DummySession:
        pass

    gen = RecordingGenerator()
    monkeypatch.setattr(
        "supply_chain_kg.text_to_cypher.pipeline.retrieve_entity_candidates",
        lambda session, question: [],
    )
    limits = ExecutionLimits(max_variable_length_depth=17, allow_live_generated_execution=False)
    retrieve_text_to_cypher(
        DummySession(),  # type: ignore[arg-type]
        "Which items are used in ITM1?",
        generator=gen,  # type: ignore[arg-type]
        execution_limits=limits,
        generator_max_variable_length_depth=10,
        source_is_model_generated=False,
    )
    assert gen.depths == [10]
    assert limits.max_variable_length_depth == 17
    assert ExecutionLimits().allow_live_generated_execution is False
