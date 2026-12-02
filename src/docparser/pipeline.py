"""One document, start to finish, without AI: intake, parse, engines, resolver."""

import time
from pathlib import Path
from typing import Literal

from docparser.contracts.result import RunResult
from docparser.engines.native import run_native
from docparser.engines.rules import run_rules
from docparser.intake.inspect import Rejected, inspect
from docparser.parsers.base import parse
from docparser.registry.model import DocSchema
from docparser.resolve.resolver import resolve

Engines = Literal["native", "rules"]


def parse_document(path: Path, schema: DocSchema, *, engines: Engines = "rules") -> RunResult:
    """engines="native" runs the native engine alone; "rules" runs native and then rules."""
    started = time.perf_counter()
    try:
        inspected = inspect(path)
    except Rejected as error:
        return RunResult(
            run_id=f"{engines}-rejected",
            document_id="",
            document_type=schema.id,
            schema_id=schema.key,
            system=f"no-ai-{engines}",
            fields={},
            error=f"{error.reason}: {error.message}",
        )
    document = parse(inspected)
    runs = [run_native(document, schema)]
    if engines == "rules":
        runs.append(run_rules(document, schema))
    fields = resolve(document, schema, runs)
    return RunResult(
        run_id=f"{engines}-{document.document_id[:12]}",
        document_id=document.document_id,
        document_type=schema.id,
        schema_id=schema.key,
        system=f"no-ai-{engines}",
        fields=fields,
        ms=round((time.perf_counter() - started) * 1000),
        warnings=document.warnings,
    )
