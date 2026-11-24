"""Mocked LLM extractor tests (no paid API calls)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from supply_chain_kg.knowledge_extraction.budget import BudgetLimits, UsageLedger
from supply_chain_kg.knowledge_extraction.cache import ExtractionCache, cache_key_material
from supply_chain_kg.knowledge_extraction.extractors.llm import (
    LLMExtractor,
    LLMInferenceConfig,
    _classify_error,
    _redact,
)
from supply_chain_kg.knowledge_extraction.models import Document, DocumentType
from supply_chain_kg.knowledge_extraction.provider_schema import (
    ProviderAssertion,
    ProviderEndpoint,
    ProviderEvidenceQuote,
    ProviderExtraction,
    ProviderMention,
    provider_schema_hash,
    provider_to_raw,
)
from supply_chain_kg.knowledge_extraction.pricing import DEFAULT_MODEL_SNAPSHOT
from supply_chain_kg.knowledge_extraction.prompts.catalog import (
    PROMPT_L1_ZERO_SHOT,
    prompt_material_hash,
)


def _doc(text: str = "Acme Corp. operates Denver Plant.") -> Document:
    return Document(
        document_id="LLM01",
        document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
        title="LLM test",
        publication_date=date(2026, 4, 1),
        source_name="mock",
        text=text,
    )


class _Usage(SimpleNamespace):
    pass


def _success_response(parsed: ProviderExtraction) -> SimpleNamespace:
    usage = _Usage(input_tokens=100, output_tokens=50)
    usage.input_tokens_details = SimpleNamespace(cached_tokens=0)
    usage.output_tokens_details = SimpleNamespace(reasoning_tokens=0)
    return SimpleNamespace(
        status="completed",
        output_parsed=parsed,
        model="gpt-test",
        usage=usage,
    )


def _minimal_provider_extraction() -> ProviderExtraction:
    return ProviderExtraction(
        mentions=[
            ProviderMention(
                mention_id="M1",
                entity_type="Supplier",
                surface_form="Acme Corp.",
                evidence_quotes=[ProviderEvidenceQuote(quote="Acme Corp.")],
            ),
            ProviderMention(
                mention_id="M2",
                entity_type="Facility",
                surface_form="Denver Plant",
                evidence_quotes=[ProviderEvidenceQuote(quote="Denver Plant")],
            ),
        ],
        assertions=[
            ProviderAssertion(
                assertion_id="A1",
                subject=ProviderEndpoint(
                    kind="mention", entity_type="Supplier", mention_id="M1"
                ),
                predicate="OPERATES",
                object=ProviderEndpoint(
                    kind="mention", entity_type="Facility", mention_id="M2"
                ),
                polarity="positive",
                modality="asserted",
                temporal_scope="current_at_publication",
                evidence_quotes=[
                    ProviderEvidenceQuote(quote="Acme Corp. operates Denver Plant.")
                ],
            ),
        ],
    )


@pytest.fixture
def tmp_cache(tmp_path: Path) -> ExtractionCache:
    return ExtractionCache(root=tmp_path / "cache")


@pytest.fixture
def tmp_ledger(tmp_path: Path) -> UsageLedger:
    return UsageLedger(path=tmp_path / "ledger.json")


def test_no_api_by_default_cache_miss(
    tmp_cache: ExtractionCache, tmp_ledger: UsageLedger
) -> None:
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=False,
        mode="cached_only",
    )
    result = extractor.extract(_doc())
    assert result.availability == "operational_failure"
    assert result.operational_error_code in {"cache_miss_paid_disabled", "cached_only_cache_miss"}


def test_success_structured_response_mocked(
    tmp_cache: ExtractionCache, tmp_ledger: UsageLedger
) -> None:
    client = MagicMock()
    client.responses.parse.return_value = _success_response(_minimal_provider_extraction())
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=client,
        limits=BudgetLimits(max_cumulative_usd=10.0, max_paid_requests=5),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", "sk-test-key-not-real")
        result = extractor.extract(_doc())
    assert result.availability in {"available", "partial", "empty_success"}
    assert result.raw is not None
    assert result.grounded is not None
    assert client.responses.parse.call_count == 1


def test_refusal_unparsed_mocked(tmp_cache: ExtractionCache, tmp_ledger: UsageLedger) -> None:
    client = MagicMock()
    client.responses.parse.return_value = SimpleNamespace(
        status="incomplete",
        output_parsed=None,
        output_text="refused",
        model="gpt-test",
        usage=None,
    )
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=client,
        limits=BudgetLimits(max_cumulative_usd=10.0),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", "sk-test")
        result = extractor.extract(_doc())
    assert result.availability == "parse_failure"
    assert result.operational_error_code == "unparsed_or_refusal"


def test_authentication_error_mocked(tmp_cache: ExtractionCache, tmp_ledger: UsageLedger) -> None:
    client = MagicMock()
    client.responses.parse.side_effect = Exception("Invalid API key unauthorized")

    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=client,
        max_retries=0,
        limits=BudgetLimits(max_cumulative_usd=10.0),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", "sk-bad")
        result = extractor.extract(_doc())
    assert result.availability == "operational_failure"
    assert result.operational_error_code == "authentication_error"


def test_timeout_error_classified() -> None:
    assert _classify_error(TimeoutError("request timed out")) == "timeout"


def test_rate_limit_retries_then_fails(
    tmp_cache: ExtractionCache, tmp_ledger: UsageLedger
) -> None:
    client = MagicMock()
    client.responses.parse.side_effect = Exception("Rate limit exceeded")

    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=client,
        max_retries=0,
        limits=BudgetLimits(max_cumulative_usd=10.0),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", "sk-test")
        result = extractor.extract(_doc())
    assert result.operational_error_code == "rate_limit"


def test_cache_hit_skips_api(tmp_cache: ExtractionCache, tmp_ledger: UsageLedger) -> None:
    doc = _doc()
    parsed = _minimal_provider_extraction()
    raw = provider_to_raw(parsed, document_id=doc.document_id)
    prompt_hash = prompt_material_hash(PROMPT_L1_ZERO_SHOT)
    schema_hash = provider_schema_hash()
    from supply_chain_kg.knowledge_extraction.corpus import document_input_view
    from supply_chain_kg.knowledge_extraction.provider_schema import PROVIDER_SCHEMA_VERSION

    meta = document_input_view(doc)
    key = cache_key_material(
        document_text=doc.text,
        document_metadata={k: meta[k] for k in (
            "document_id", "document_type", "title", "publication_date",
            "source_name", "language", "content_hash",
        )},
        model=DEFAULT_MODEL_SNAPSHOT,
        prompt_hash=prompt_hash,
        demos_hash=None,
        schema_hash=schema_hash,
        inference_config={"reasoning_effort": "none", "max_output_tokens": 4096},
        provider_config={
            "api": "responses.parse",
            "schema_version": PROVIDER_SCHEMA_VERSION,
            "structured_output": True,
        },
        sample_id="0",
    )
    tmp_cache.put(
        key,
        {
            "status": "success",
            "parsed_raw_extraction": raw.model_dump(mode="json"),
        },
    )
    client = MagicMock()
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=client,
        prompt_configuration_id=PROMPT_L1_ZERO_SHOT,
        inference=LLMInferenceConfig(model=DEFAULT_MODEL_SNAPSHOT),
    )
    result = extractor.extract(doc)
    assert result.metadata.get("cache_status") == "hit"
    assert client.responses.parse.call_count == 0


def test_missing_api_key_operational_failure(
    tmp_cache: ExtractionCache, tmp_ledger: UsageLedger
) -> None:
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=tmp_ledger,
        allow_paid_api=True,
        mode="paid",
        client=MagicMock(),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("OPENAI_API_KEY", raising=False)
        result = extractor.extract(_doc())
    assert result.operational_error_code == "missing_credentials"


def test_spending_limit_blocks_request(tmp_cache: ExtractionCache, tmp_path: Path) -> None:
    ledger = UsageLedger(
        path=tmp_path / "full.json",
        estimated_spend_usd=100.0,
        paid_requests=0,
    )
    extractor = LLMExtractor(
        cache=tmp_cache,
        ledger=ledger,
        allow_paid_api=True,
        mode="paid",
        client=MagicMock(),
        limits=BudgetLimits(max_cumulative_usd=0.01, max_paid_requests=10),
    )
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", "sk-test")
        result = extractor.extract(_doc())
    assert result.operational_error_code == "budget_exhausted"


def test_credential_redaction() -> None:
    secret = "sk-super-secret-key-xyz"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("OPENAI_API_KEY", secret)
        redacted = _redact(f"Error calling API with {secret}")
    assert secret not in redacted
    assert "***REDACTED***" in redacted


def test_provider_schema_conversion_roundtrip() -> None:
    parsed = _minimal_provider_extraction()
    raw = provider_to_raw(parsed, document_id="X")
    assert len(raw.assertions) == 1
    assert raw.mentions[0].surface_form == "Acme Corp."


def test_provider_to_raw_maps_surface_form_contextual_refs() -> None:
    parsed = ProviderExtraction(
        mentions=[
            ProviderMention(
                mention_id="M1",
                entity_type="Supplier",
                surface_form="Acme Corp.",
                evidence_quotes=[ProviderEvidenceQuote(quote="Acme Corp.")],
            ),
            ProviderMention(
                mention_id="M2",
                entity_type="Facility",
                surface_form="Denver Plant",
                evidence_quotes=[ProviderEvidenceQuote(quote="Denver Plant")],
                contextual_references=["Acme Corp.", "M1", "unknown name"],
            ),
        ],
        assertions=[],
    )
    raw = provider_to_raw(parsed, document_id="X")
    assert raw.mentions[1].contextual_references == ["M1"]


def test_provider_schema_openai_strict_compatible() -> None:
    """Regression: free-form dict fields broke OpenAI Structured Outputs."""
    from supply_chain_kg.knowledge_extraction.provider_schema import openai_strict_schema

    schema = openai_strict_schema()

    def _walk(obj: object) -> None:
        if isinstance(obj, dict):
            if obj.get("type") == "object" and "properties" in obj:
                assert obj.get("additionalProperties") is False
                assert set(obj.get("required", [])) == set(obj["properties"])
            for value in obj.values():
                _walk(value)
        elif isinstance(obj, list):
            for value in obj:
                _walk(value)

    _walk(schema)
    dumped = json.dumps(schema, separators=(",", ":"))
    assert "attribute_notes" in dumped
    # Must not emit free-form map schemas under OpenAI strict mode
    assert '"additionalProperties":{"type":"string"}' not in dumped