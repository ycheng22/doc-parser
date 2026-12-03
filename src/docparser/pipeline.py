"""One document, start to finish: intake, parse (with OCR where a page needs it), engines, resolver. With AI, the
column map, text AI and vision are each asked only for what the cheaper engines left open."""

import time
from decimal import Decimal
from pathlib import Path
from typing import Literal

from docparser.ai.runtime import AIRuntime
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult, RunResult
from docparser.engines.base import NOT_ASKED, EngineRun, period_from
from docparser.engines.column_map import run_column_map
from docparser.engines.native import run_native
from docparser.engines.rules import run_rules
from docparser.engines.text_ai import run_text_ai
from docparser.engines.vision_ai import run_vision
from docparser.intake.inspect import Reason, Rejected, inspect
from docparser.parsers.base import parse
from docparser.registry.model import DocSchema
from docparser.resolve.escalate import Escalation, escalate
from docparser.resolve.resolver import resolve

Engines = Literal["native", "rules", "text", "vision"]
AI_UNAVAILABLE = "ai_unavailable"


def system_name(engines: Engines, ocr: bool = True) -> str:
    if engines in ("text", "vision"):
        return f"ai-{engines}"
    return f"no-ai-{'ocr' if ocr and engines == 'rules' else engines}"


def _rejected(schema: DocSchema, system: str, error: str) -> RunResult:
    return RunResult(
        run_id=f"{system}-rejected",
        document_id="",
        document_type=schema.id,
        schema_id=schema.key,
        system=system,
        fields={},
        error=error,
    )


def _with_ai(
    document: CanonicalDocument,
    schema: DocSchema,
    runs: list[EngineRun],
    fields: dict[str, FieldResult],
    path: Path,
    ai: AIRuntime | None,
    vision: bool,
) -> dict[str, FieldResult]:
    runs.append(run_column_map(document, schema, ai, period_from(runs[-1].candidates)))
    fields = resolve(document, schema, runs)
    asked = escalate(document, schema, fields)
    runs.append(_explained(run_text_ai(document, schema, asked.text, ai), asked, asked.vision, asked.text))
    fields = resolve(document, schema, runs)
    if vision:
        asked = escalate(document, schema, fields)
        runs.append(
            _explained(
                run_vision(document, schema, asked.vision, fields, path, ai), asked, asked.text, asked.vision
            )
        )
        fields = resolve(document, schema, runs)
    return fields


def _explained(
    run: EngineRun, asked: Escalation, elsewhere: dict[str, str], mine: dict[str, str]
) -> EngineRun:
    """A field the engine was not asked about says why: settled, or left to the other AI engine; one it was asked
    about keeps why it was asked."""
    run.asked = dict(mine)
    for name, why in run.skipped.items():
        if why == NOT_ASKED:
            run.skipped[name] = asked.skipped.get(name) or (
                f"left to the other AI engine: {elsewhere[name]}" if name in elsewhere else why
            )
    return run


def parse_document(
    path: Path,
    schema: DocSchema,
    *,
    engines: Engines = "rules",
    ocr: bool = True,
    ai: AIRuntime | None = None,
) -> RunResult:
    """engines="native" runs the native engine alone; "rules" adds rules; "text" adds the column map and text AI;
    "vision" adds vision crops. `ocr=False` leaves scans and photos unread, for the layer comparison. Without `ai`
    the AI engines are off and the result is marked ai_unavailable."""
    started = time.perf_counter()
    system = system_name(engines, ocr)
    try:
        document = parse(inspect(path), ocr=ocr)
    except Rejected as error:
        return _rejected(schema, system, f"{error.reason}: {error.message}")
    except Exception:  # a damaged file that passed intake; the message never carries document text
        return _rejected(schema, system, f"{Reason.corrupt}: the file is damaged or too complex to read")
    runs = [run_native(document, schema)]
    if engines != "native":
        runs.append(run_rules(document, schema))
    fields = resolve(document, schema, runs)
    warnings, cost, calls, costs = list(document.warnings), Decimal(0), {}, {}
    if engines in ("text", "vision"):
        if ai is not None:
            ai.start_document()
        fields = _with_ai(document, schema, runs, fields, path, ai, vision=engines == "vision")
        if ai is None or ai.notes:
            warnings.append(AI_UNAVAILABLE)
        cost = ai.spent_usd if ai is not None else Decimal(0)
        calls = dict(ai.by_task) if ai is not None else {}
        costs = dict(ai.cost_by_task) if ai is not None else {}
    return RunResult(
        run_id=f"{system.removeprefix('no-ai-')}-{document.document_id[:12]}",
        document_id=document.document_id,
        document_type=schema.id,
        schema_id=schema.key,
        system=system,
        fields=fields,
        cost_usd=cost,
        ai_calls=calls,
        ai_cost_usd=costs,
        ms=round((time.perf_counter() - started) * 1000),
        warnings=warnings,
    )
