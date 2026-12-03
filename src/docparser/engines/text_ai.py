"""Text AI: one call per document for the open fields, answered from retrieved lines with a quote."""

from docparser.ai.runtime import AIRuntime
from docparser.contracts.candidate import Engine
from docparser.contracts.document import CanonicalDocument
from docparser.engines.base import EngineRun, not_asked
from docparser.registry.model import DocSchema

PROMPT_VERSION = "text_ai.v1"


def run_text_ai(
    document: CanonicalDocument, schema: DocSchema, asked: dict[str, str], ai: AIRuntime | None
) -> EngineRun:
    if ai is None:
        return not_asked(Engine.text_ai, schema, "AI off")
    return not_asked(Engine.text_ai, schema, "not built yet")
