"""One document, start to finish: intake, parse (with OCR where a page needs it), engines, resolver. With AI, the
column map, text AI and vision are each asked only for what the cheaper engines left open."""

import time
from decimal import Decimal
from pathlib import Path
from typing import Literal

from docparser.ai.runtime import AIRuntime
from docparser.classify.classifier import classify, given, latest, path_step, yellow_reasons
from docparser.contracts.classification import Classification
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
from docparser.registry.loader import load_registry
from docparser.registry.model import DocSchema
from docparser.resolve.escalate import Escalation, escalate
from docparser.resolve.resolver import finish, resolve

Engines = Literal["native", "rules", "text", "vision"]
AI_UNAVAILABLE = "ai_unavailable"
UNKNOWN_TYPE = "unknown_type"


def system_name(engines: Engines, ocr: bool = True) -> str:
    if engines in ("text", "vision"):
        return f"ai-{engines}"
    return f"no-ai-{'ocr' if ocr and engines == 'rules' else engines}"


def _rejected(schema: DocSchema | None, system: str, error: str) -> RunResult:
    return RunResult(
        run_id=f"{system}-rejected",
        document_id="",
        document_type=schema.id if schema else "",
        schema_id=schema.key if schema else "",
        system=system,
        fields={},
        error=error,
    )


def _ai_totals(ai: AIRuntime | None) -> tuple[Decimal, dict[str, int], dict[str, Decimal]]:
    if ai is None:
        return Decimal(0), {}, {}
    return ai.spent_usd, dict(ai.by_task), dict(ai.cost_by_task)


def _unknown(
    document: CanonicalDocument,
    classification: Classification,
    system: str,
    ai: AIRuntime | None,
    started: float,
) -> RunResult:
    """No registered type fits. The seam for unknown documents (spec 6.7): for now the run stops here and says so."""
    cost, calls, costs = _ai_totals(ai)
    return RunResult(
        run_id=f"{system.removeprefix('no-ai-')}-{document.document_id[:12]}",
        document_id=document.document_id,
        document_type="unknown",
        schema_id="",
        system=system,
        fields={},
        cost_usd=cost,
        ai_calls=calls,
        ai_cost_usd=costs,
        ms=round((time.perf_counter() - started) * 1000),
        error=f"{UNKNOWN_TYPE}: the document type is unknown ({path_step(classification).detail})",
        warnings=[*document.warnings, *classification.warnings],
        classification=classification,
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
    schema: DocSchema | None,
    *,
    engines: Engines = "rules",
    ocr: bool = True,
    ai: AIRuntime | None = None,
    registry: dict[str, DocSchema] | None = None,
) -> RunResult:
    """engines="native" runs the native engine alone; "rules" adds rules; "text" adds the column map and text AI;
    "vision" adds vision crops. `ocr=False` leaves scans and photos unread, for the layer comparison. Without `ai`
    the AI engines are off and the result is marked ai_unavailable. With `schema=None` the document is classified
    against `registry` (the schema files by default), with an AI tie-break when `ai` is given; a type that was not
    a clear rules decision holds every value to at most yellow."""
    started = time.perf_counter()
    system = system_name(engines, ocr)
    try:
        document = parse(inspect(path), ocr=ocr)
    except Rejected as error:
        return _rejected(schema, system, f"{error.reason}: {error.message}")
    except Exception:  # a damaged file that passed intake; the message never carries document text
        return _rejected(schema, system, f"{Reason.corrupt}: the file is damaged or too complex to read")
    if ai is not None:
        ai.start_document()
    if schema is None:
        registry = registry if registry is not None else load_registry()
        classification = classify(document, registry, ai)
        if classification.type is None:
            return _unknown(document, classification, system, ai, started)
        schema = latest(registry)[classification.type]
    else:
        classification = given(schema)
    runs = [run_native(document, schema)]
    if engines != "native":
        runs.append(run_rules(document, schema))
    fields = resolve(document, schema, runs)
    warnings = [*document.warnings, *classification.warnings]
    if engines in ("text", "vision"):
        fields = _with_ai(document, schema, runs, fields, path, ai, vision=engines == "vision")
        if ai is None or ai.notes:
            warnings.append(AI_UNAVAILABLE)
    fields = finish(fields, path_step(classification), yellow_reasons(classification))
    cost, calls, costs = _ai_totals(ai)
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
        classification=classification,
    )
