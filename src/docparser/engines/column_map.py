"""Column map: names unfamiliar table headers; code then reads every row."""

from docparser.ai.runtime import AIRuntime
from docparser.contracts.candidate import Engine
from docparser.contracts.document import CanonicalDocument
from docparser.engines.base import EngineRun, not_asked
from docparser.registry.model import DocSchema

PROMPT_VERSION = "column_map.v1"


def run_column_map(document: CanonicalDocument, schema: DocSchema, ai: AIRuntime | None) -> EngineRun:
    if ai is None:
        return not_asked(Engine.column_map, schema, "AI off")
    return not_asked(Engine.column_map, schema, "not built yet")
