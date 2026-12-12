"""One document, start to finish: intake, parse (with OCR where a page needs it), classify, engines, resolver. With
AI, the column map, text AI and vision are each asked only for what the cheaper engines left open; a document of no
registered type gets an AI-drafted schema and then the same engines; a user's own questions are answered last, by
text AI alone (spec 6.7)."""

import time
from decimal import Decimal
from pathlib import Path
from typing import Literal

from docparser.ai.runtime import AIRuntime
from docparser.classify.classifier import classify, given, latest, path_step, yellow_reasons
from docparser.confidence.rates import Rates, RatesChoice, Thresholds, settle
from docparser.contracts.candidate import Engine
from docparser.contracts.classification import Classification
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult, PathStep, RunResult, Step
from docparser.engines.base import NOT_ASKED, EngineRun, not_asked, period_from
from docparser.engines.column_map import run_column_map
from docparser.engines.custom import NOT_MEASURED as CUSTOM_NOT_MEASURED
from docparser.engines.custom import answer_questions
from docparser.engines.native import run_native
from docparser.engines.rules import run_rules
from docparser.engines.table_ai import add_table_answers
from docparser.engines.text_ai import run_text_ai
from docparser.engines.vision_ai import run_vision
from docparser.intake.inspect import Reason, Rejected, inspect
from docparser.parsers.base import parse
from docparser.registry.draft import DRAFT_USD, draft_schema, save_draft
from docparser.registry.loader import load_registry
from docparser.registry.model import DocSchema, FieldSpec
from docparser.resolve.escalate import Escalation, escalate
from docparser.resolve.resolver import finish, resolve

Engines = Literal["native", "rules", "text", "vision"]
AI_UNAVAILABLE = "ai_unavailable"
NO_DRAFT = "unknown: no usable draft"
NO_VISION = "the schema is not from the registry, and a vision reading has no line or quote to check"
NOT_MEASURED = {
    "draft": "the schema was drafted by AI and is not measured",
    "approved": "the schema was approved from an AI draft and is not measured",
}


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
    notes: list[str],
) -> RunResult:
    """No registered type fits and no usable schema could be drafted: the run stops with no values."""
    cost, calls, costs = _ai_totals(ai)
    warnings = [*document.warnings, *classification.warnings]
    if ai is None or ai.notes:
        warnings.append(AI_UNAVAILABLE)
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
        error=NO_DRAFT,
        warnings=warnings,
        classification=classification,
        draft_notes=notes,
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
    add_table_answers(runs[-1], document, schema, fields, ai)  # tables code and the column map left unread
    fields = resolve(document, schema, runs)
    if vision and schema.origin != "registry":
        runs.append(not_asked(Engine.vision_ai, schema, NO_VISION))
        fields = resolve(document, schema, runs)
    elif vision:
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
    questions: list[FieldSpec] | None = None,
    rates: Rates | None | RatesChoice = "default",
    thresholds: Thresholds | None = None,
) -> RunResult:
    """engines="native" runs the native engine alone; "rules" adds rules; "text" adds the column map and text AI;
    "vision" adds vision crops. `ocr=False` leaves scans and photos unread, for the layer comparison. Without `ai`
    the AI engines are off and the result is marked ai_unavailable. With `schema=None` the document is classified
    against `registry` (the schema files by default), with an AI tie-break when `ai` is given; a type that was not
    a clear rules decision holds every value to at most yellow. A document of no registered type gets a schema drafted
    by AI (with AI only), saved to ~/.docparser/drafts/, and the same engines; a schema that is not from the registry
    (drafted, or approved from a draft) holds every value to at most yellow, and skips vision, whose readings have no
    line or quote to check. `questions` (custom fields, engines/custom.py) are answered after everything else, in a
    text AI request of their own, so the schema's own fields are the same with and without them; each answer is at
    most yellow. Last, measured rates (confidence/rates.py): `rates` "default" uses config/rates.json if present
    (without it no value is green), "interim" keeps the colours before measurement, without percentages; a Rates or
    None is used as given (None: no rates). Rates never change what is asked of AI."""
    started = time.perf_counter()
    try:
        document = read_document(path, ocr=ocr)
    except Rejected as error:
        return _rejected(schema, system_name(engines, ocr), f"{error.reason}: {error.message}")
    return extract(
        document,
        path,
        schema,
        engines=engines,
        ocr=ocr,
        ai=ai,
        registry=registry,
        questions=questions,
        rates=rates,
        thresholds=thresholds,
        started=started,
    )


def read_document(path: Path, *, ocr: bool = True) -> CanonicalDocument:
    """Intake and parse, OCR included: the slow, deterministic step. Raises Rejected; any other failure becomes
    Rejected(corrupt), whose message never carries document text."""
    try:
        return parse(inspect(path), ocr=ocr)
    except Rejected:
        raise
    except Exception:  # a damaged file that passed intake
        raise Rejected(Reason.corrupt, "the file is damaged or too complex to read") from None


def extract(
    document: CanonicalDocument,
    path: Path,
    schema: DocSchema | None,
    *,
    engines: Engines = "rules",
    ocr: bool = True,
    ai: AIRuntime | None = None,
    registry: dict[str, DocSchema] | None = None,
    questions: list[FieldSpec] | None = None,
    rates: Rates | None | RatesChoice = "default",
    thresholds: Thresholds | None = None,
    started: float | None = None,
) -> RunResult:
    """Everything parse_document does after reading, on a read (or saved) document; `path` is the original file, for
    vision crops; `started` is perf_counter() from before the read (None: now)."""
    started = time.perf_counter() if started is None else started
    system = system_name(engines, ocr)
    if ai is not None:
        ai.start_document()
    notes: list[str] = []
    draft_file: str | None = None
    if schema is None:
        registry = registry if registry is not None else load_registry()
        classification = classify(document, registry, ai)
        if classification.type is None:
            if ai is None:
                return _unknown(
                    document, classification, system, ai, started, ["AI is off: no schema drafted"]
                )
            ai.extra_usd = DRAFT_USD
            try:
                schema, notes = draft_schema(document, ai)
            except Exception as error:  # a draft is AI-authored input: nothing in it may stop the run
                schema, notes = None, [f"drafting failed ({type(error).__name__})"]
            if schema is None:
                return _unknown(document, classification, system, ai, started, notes)
            try:
                saved = save_draft(schema)
            except OSError as error:  # the reason only, never the path (it names the home folder)
                notes.append(f"the draft could not be saved ({error.strerror or type(error).__name__})")
            else:
                draft_file = saved.name
                if saved.name != f"{schema.key}.yaml":
                    notes.append(
                        f"a different {schema.key}.yaml was already saved and was kept; "
                        f"this draft was saved beside it as {saved.name}"
                    )
        else:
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
    custom: dict[str, FieldResult] = {}
    if questions:
        on = engines in ("text", "vision")
        custom = answer_questions(document, schema, questions, ai if on else None, vision=engines == "vision")
        fields = {**fields, **custom}
    first, reasons = path_step(classification), yellow_reasons(classification)
    if schema.origin == "draft":
        first = PathStep(
            step=Step.classify, status="used", detail=f"unknown: drafted schema {schema.id} ({first.detail})"
        )
    if schema.origin != "registry":
        reasons.append(NOT_MEASURED[schema.origin])
    fields = finish(fields, first, reasons, document, {name: [CUSTOM_NOT_MEASURED] for name in custom})
    cost, calls, costs = _ai_totals(ai)
    result = RunResult(
        run_id=f"{system.removeprefix('no-ai-')}-{document.document_id[:12]}",
        document_id=document.document_id,
        document_type="unknown" if schema.origin == "draft" else schema.id,
        schema_id=schema.key,
        system=system,
        fields=fields,
        cost_usd=cost,
        ai_calls=calls,
        ai_cost_usd=costs,
        ms=round((time.perf_counter() - started) * 1000),
        warnings=warnings,
        classification=classification,
        draft_notes=notes,
        draft_file=draft_file,
        custom=list(custom),
    )
    return settle(result, rates, ai.model if ai is not None else None, thresholds)
