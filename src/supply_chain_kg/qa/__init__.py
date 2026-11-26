"""M5.4 Question Answering — strategy-explicit retrieval + grounded generation."""

from supply_chain_kg.qa.assemble import assemble_context
from supply_chain_kg.qa.catalog import OPERATION_CATALOG, catalog_for_prompt, get_operation
from supply_chain_kg.qa.config import ContextConfig, GenerationConfig, RetrievalConfig
from supply_chain_kg.qa.generate import generate_answer
from supply_chain_kg.qa.models import (
    AssembledContext,
    GeneratedAnswer,
    QAStrategy,
    QuestionAnsweringResult,
    ReferenceRegistry,
    ValidationOutcome,
)
from supply_chain_kg.qa.pipeline import (
    answer_question,
    assemble_from_retrieval,
    generate_from_context,
    retrieve_knowledge,
    validate_and_render,
)
from supply_chain_kg.qa.structured import (
    ProviderOperationSelection,
    select_and_retrieve_structured,
)
from supply_chain_kg.qa.validate import validate_generated_answer

__all__ = [
    "OPERATION_CATALOG",
    "AssembledContext",
    "ContextConfig",
    "GeneratedAnswer",
    "GenerationConfig",
    "ProviderOperationSelection",
    "QAStrategy",
    "QuestionAnsweringResult",
    "ReferenceRegistry",
    "RetrievalConfig",
    "ValidationOutcome",
    "answer_question",
    "assemble_context",
    "assemble_from_retrieval",
    "catalog_for_prompt",
    "generate_answer",
    "generate_from_context",
    "get_operation",
    "retrieve_knowledge",
    "select_and_retrieve_structured",
    "validate_and_render",
    "validate_generated_answer",
]
