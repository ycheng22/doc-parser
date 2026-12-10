"""A run's two steps. read: intake and parse, saving the canonical document so a retry or a new question skips it.
extract: classify, engines, resolver, checks, rates and custom questions. Each step writes events (the trace); events
carry times, costs and codes, never document text."""

import time
from pathlib import Path

from docparser.classify.classifier import latest
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import RunResult
from docparser.contracts.values import FieldType
from docparser.engines.custom import custom_field
from docparser.intake.inspect import Rejected
from docparser.pipeline import _rejected, extract, read_document, system_name
from docparser.registry.loader import load_registry
from docparser.registry.model import DocSchema
from docparser.service import jobs
from docparser.service.settings import get_settings


def registry() -> dict[str, DocSchema]:
    """The repo's schemas plus the ones approved in the service's home; the repo wins on a clash."""
    s = get_settings()
    found: dict[str, DocSchema] = {}
    approved = s.home / "schemas"
    if approved.is_dir() and approved.resolve() != s.repo_schemas.resolve():
        found.update(load_registry(approved))
    found.update(load_registry(s.repo_schemas))
    return found


def schema_for(type_id: str | None, schemas: dict[str, DocSchema]) -> DocSchema | None:
    if type_id is None:
        return None
    chosen = latest(schemas).get(type_id)
    if chosen is None:
        raise ValueError("unknown_type")
    return chosen


def document_path(sha: str, ocr: bool) -> Path:
    """Keyed by the engine code too, so a parser or OCR fix reads the file again rather than reusing the old parse."""
    from docparser.confidence.rates import code_hash

    return get_settings().home / "documents" / f"{sha}.{code_hash()}.{'ocr' if ocr else 'no-ocr'}.json"


def saved_document(sha: str, ocr: bool) -> Path | None:
    """For the document view: this code's copy, else the newest older one (a run made before a code change)."""
    current = document_path(sha, ocr)
    if current.exists():
        return current
    older = sorted(
        current.parent.glob(f"{sha}.*.{'ocr' if ocr else 'no-ocr'}.json"), key=lambda p: p.stat().st_mtime
    )
    return older[-1] if older else None


def _questions(run_id: str) -> list:
    out = []
    for q in jobs.questions_of(run_id):
        kind = None if q["answer_type"] == "auto" else FieldType(q["answer_type"])
        out.append(custom_field(q["text"], kind, q["position"]))
    return out


def execute(run: dict) -> RunResult:
    s = get_settings()
    options = jobs.RunOptions(**run["options"])
    file = jobs.get_file(run["file_id"])
    path = Path(file["stored_path"])
    schemas = registry()
    schema = schema_for(options.type, schemas)
    started = time.perf_counter()

    saved = document_path(file["sha256"], options.ocr)
    if saved.exists():
        document = CanonicalDocument.model_validate_json(saved.read_text(encoding="utf-8"))
        jobs.event(run["id"], "read", "skipped", code="saved_document")
    else:
        jobs.event(run["id"], "read", "started")
        try:
            document = read_document(path, ocr=options.ocr)
        except Rejected as error:
            if isinstance(error.__context__, MemoryError):  # not a damaged file: let the run be retried
                raise MemoryError from None
            jobs.event(run["id"], "read", "finished", ms=_ms(started), code=f"rejected:{error.reason}")
            return _rejected(
                schema, system_name(options.engines, options.ocr), f"{error.reason}: {error.message}"
            )
        saved.parent.mkdir(parents=True, exist_ok=True)
        partial = saved.with_suffix(f".{run['id']}.partial")
        partial.write_text(document.model_dump_json(), encoding="utf-8")
        partial.replace(saved)
        jobs.event(run["id"], "read", "finished", ms=_ms(started), code=f"pages:{document.pages}")

    step_started = time.perf_counter()
    jobs.event(run["id"], "extract", "started")
    ai = None
    if options.engines in ("text", "vision"):
        from docparser.service.ai import make_service_runtime

        ai = make_service_runtime(s)
    result = extract(
        document,
        path,
        schema,
        engines=options.engines,
        ocr=options.ocr,
        ai=ai,
        registry=schemas,
        questions=_questions(run["id"]) or None,
        started=started,
    )
    jobs.event(
        run["id"],
        "extract",
        "finished",
        ms=_ms(step_started),
        cost_usd=result.cost_usd,
        ai_calls=sum(result.ai_calls.values()),
        code=result.error and result.error.split(":", 1)[0],
    )
    return result


def _ms(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)
