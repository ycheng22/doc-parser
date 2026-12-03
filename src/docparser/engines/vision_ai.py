"""Vision: reads crops of the original page where OCR is weak."""

from pathlib import Path

from docparser.ai.runtime import AIRuntime
from docparser.contracts.candidate import Engine
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult
from docparser.engines.base import EngineRun, not_asked
from docparser.registry.model import DocSchema

PROMPT_VERSION = "vision.v1"


def run_vision(
    document: CanonicalDocument,
    schema: DocSchema,
    asked: dict[str, str],
    results: dict[str, FieldResult],
    path: Path,
    ai: AIRuntime | None,
) -> EngineRun:
    if ai is None:
        return not_asked(Engine.vision_ai, schema, "AI off")
    return not_asked(Engine.vision_ai, schema, "not built yet")
