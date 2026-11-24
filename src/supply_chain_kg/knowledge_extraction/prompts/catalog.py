"""Prompt configuration catalog for L1 (zero-shot) and L2 (few-shot)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Literal

from supply_chain_kg.knowledge_extraction.prompts.common import (
    COMMON_EXTRACTION_INSTRUCTIONS,
    DOCUMENT_USER_TEMPLATE,
)
from supply_chain_kg.knowledge_extraction.prompts.demos import (
    DEMOS_VERSION,
    L2_DEMO_DOCUMENT_IDS,
    demos_content_hash,
    load_l2_demos,
)

PROMPT_L1_ZERO_SHOT = "L1-zero-shot-v1"
PROMPT_L2_FEW_SHOT = "L2-few-shot-v1"


@dataclass(frozen=True)
class PromptConfiguration:
    configuration_id: str
    kind: Literal["zero_shot", "few_shot"]
    version: str
    hypothesis: str
    instructions: str
    demo_document_ids: tuple[str, ...] = ()
    demo_partition: str | None = None
    demos_version: str | None = None
    excluded_from_eval_document_ids: tuple[str, ...] = ()

    def prompt_hash(self, *, demos_hash: str | None = None) -> str:
        material = "\n".join(
            [
                self.configuration_id,
                self.kind,
                self.version,
                self.instructions,
                demos_hash or "",
                ",".join(self.demo_document_ids),
            ]
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def build_input_messages(
        self,
        *,
        document_type: str,
        title: str,
        publication_date: str,
        source_name: str,
        text: str,
        demos: list[Any] | None = None,
    ) -> list[dict[str, str]]:
        """Build Responses API input messages (system/developer + optional demos + user)."""
        messages: list[dict[str, str]] = [
            {"role": "developer", "content": self.instructions},
        ]
        if self.kind == "few_shot":
            if demos is None:
                demos = load_l2_demos()
            for demo in demos:
                messages.append({"role": "user", "content": demo.user_text})
                messages.append({"role": "assistant", "content": demo.assistant_json})
        user = DOCUMENT_USER_TEMPLATE.format(
            document_type=document_type,
            title=title,
            publication_date=publication_date,
            source_name=source_name,
            text=text,
        )
        messages.append({"role": "user", "content": user})
        return messages


_CONFIGS: dict[str, PromptConfiguration] = {
    PROMPT_L1_ZERO_SHOT: PromptConfiguration(
        configuration_id=PROMPT_L1_ZERO_SHOT,
        kind="zero_shot",
        version="1.0.0",
        hypothesis=(
            "Clear semantic guidelines and schema alone recover qualified assertions "
            "without annotated demonstrations."
        ),
        instructions=COMMON_EXTRACTION_INSTRUCTIONS,
    ),
    PROMPT_L2_FEW_SHOT: PromptConfiguration(
        configuration_id=PROMPT_L2_FEW_SHOT,
        kind="few_shot",
        version="1.0.0",
        hypothesis=(
            "Fixture demonstrations covering negation, stance, modality, and multi-span "
            "phenomena improve qualified assertion F1 versus zero-shot."
        ),
        instructions=COMMON_EXTRACTION_INSTRUCTIONS,
        demo_document_ids=L2_DEMO_DOCUMENT_IDS,
        demo_partition="fixture",
        demos_version=DEMOS_VERSION,
        # Demos are fixture-only; development comparative eval is unaffected.
        excluded_from_eval_document_ids=(),
    ),
}


def get_prompt_configuration(configuration_id: str) -> PromptConfiguration:
    if configuration_id not in _CONFIGS:
        raise KeyError(f"unknown prompt configuration: {configuration_id}")
    return _CONFIGS[configuration_id]


def list_prompt_configurations() -> list[str]:
    return sorted(_CONFIGS)


def prompt_material_hash(configuration_id: str) -> str:
    cfg = get_prompt_configuration(configuration_id)
    demos_hash = None
    if cfg.kind == "few_shot":
        demos_hash = demos_content_hash(load_l2_demos())
    return cfg.prompt_hash(demos_hash=demos_hash)
