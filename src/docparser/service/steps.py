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
from docparser.service.documents import document_name, make_documents
from docparser.service.settings import get_settings


def registry() -> dict[str, DocSchema]:
    """The repo's schemas plus the ones approved in the service's home; the repo wins on a clash."""
    s = get_settings()
    found: dict[str, DocSchema] = {}
    approved = s.home / "schemas"
    # an empty folder (every draft rejected, or made by hand) holds nothing to add, and load_registry refuses one
    if approved.is_dir() and approved.resolve() != s.repo_schemas.resolve() and any(approved.glob("*.yaml")):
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


def saved_document(sha: str, ocr: bool) -> str | None:
    """For the document view: this code's copy, else the newest older one (a run made before a code change)."""
    store = make_documents(get_settings())
    return store.read(document_name(sha, ocr)) or store.newest(sha, ocr)


def read_and_save(file: dict, ocr: bool) -> CanonicalDocument:
    """Read the stored file and save the canonical document; raises Rejected for a file intake refuses."""
    document = read_document(Path(file["stored_path"]), ocr=ocr)
    make_documents(get_settings()).write(document_name(file["sha256"], ocr), document.model_dump_json())
    return document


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

    saved = make_documents(s).read(document_name(file["sha256"], options.ocr))
    if saved is not None:
        document = CanonicalDocument.model_validate_json(saved)
        jobs.event(run["id"], "read", "skipped", code="saved_document")
    else:
        jobs.event(run["id"], "read", "started")
        try:
            document = read_and_save(file, options.ocr)
        except Rejected as error:
            if isinstance(error.__context__, MemoryError):  # not a damaged file: let the run be retried
                raise MemoryError from None
            jobs.event(run["id"], "read", "finished", ms=_ms(started), code=f"rejected:{error.reason}")
            return _rejected(
                schema, system_name(options.engines, options.ocr), f"{error.reason}: {error.message}"
            )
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
