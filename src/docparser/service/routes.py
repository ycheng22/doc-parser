"""The API's routes, under /api. Document text is served only to the local app (the document view) and never
logged."""

import asyncio
import io
import json
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from docparser.service import jobs
from docparser.service.jobs import QuestionIn, RunOptions
from docparser.service.limits import MAX_UPLOAD
from docparser.service.logs import log
from docparser.service.settings import ROOT, get_settings

router = APIRouter(prefix="/api")

MAX_NEW_QUESTIONS = 3  # public mode: per request
MAX_RUN_QUESTIONS = 10  # public mode: per run, earlier ones included


def _not_public() -> None:
    if get_settings().public:
        raise HTTPException(403, "not available on the public demo")


@contextmanager
def _ai_slot(request: Request):
    """Public mode: take a slot before starting a run, and give it back unless the body sets made[0] (a run was
    created). Outside public mode, nothing is counted."""
    from docparser.service import ratelimit

    s = get_settings()
    made = [False]
    if not s.public:
        yield made
        return
    try:
        slot = ratelimit.take(ratelimit.client_key(request, s.ip_salt))
    except ratelimit.Limited as limited:
        log.info("ai run refused", extra={"code": f"limit:{limited.reason}"})
        detail = (
            f"{s.ai_per_ip} AI runs per {s.ai_window_seconds // 60} minutes from one address; "
            f"try again in {limited.retry_after} s"
            if limited.reason == "ip"
            else f"the demo's {s.ai_per_day} AI runs for today are used up; they reset at midnight UTC"
        )
        raise HTTPException(429, detail, headers={"Retry-After": str(limited.retry_after)}) from None
    try:
        yield made
    finally:
        if not made[0]:
            ratelimit.give_back(slot)


def _run_view(run: dict) -> dict:
    file = jobs.get_file(run["file_id"]) or {}
    return {
        **run,
        "file": {"name": file.get("name"), "size": file.get("size")},
        "events": jobs.events_of(run["id"]),
        "questions": jobs.questions_of(run["id"]),
    }


async def _started(run: dict) -> dict:
    """With inline jobs (Cloud Run: no worker), the run is executed in the request."""
    if get_settings().inline_jobs and run["state"] == "queued":
        from docparser.service.worker import run_inline

        await run_in_threadpool(run_inline, run["id"])
        run = jobs.get_run(run["id"])
    return _run_view(run)


# files


@router.post("/files")
async def upload(file: UploadFile) -> dict:
    _not_public()
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "a file is at most 25 MB")
    row = await run_in_threadpool(jobs.add_file, data, file.filename or "upload")
    return {k: row[k] for k in ("id", "sha256", "name", "size")}


@router.get("/files/{file_id}/pages/{page}.png")
def page_png(file_id: str, page: int) -> Response:
    from PIL import Image

    from docparser.intake.inspect import inspect
    from docparser.parsers.ocr import page_image

    file = jobs.get_file(file_id)
    if file is None or page < 1:
        raise HTTPException(404)
    path = Path(file["stored_path"])
    try:
        media = inspect(path).media_type
        if media != "application/pdf" and not media.startswith("image/"):
            raise HTTPException(404, "no page images for this file type")
        image = Image.fromarray(page_image(path, media, page))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(404, "no such page") from None
    image.thumbnail((1400, 1800))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


# runs


class StartRun(RunOptions):
    file_id: str


@router.post("/runs")
async def start_run(body: StartRun) -> dict:
    _not_public()
    _check_type(body.type)
    run, _ = jobs.enqueue(body.file_id, RunOptions(**body.model_dump(by_alias=True, exclude={"file_id"})))
    return await _started(run)


@router.get("/runs")
def runs() -> list[dict]:
    return jobs.list_runs(public=get_settings().public)


@router.get("/runs/{run_id}")
def run(run_id: str) -> dict:
    found = jobs.get_run(run_id)
    if found is None:
        raise HTTPException(404)
    if get_settings().inline_jobs and found["state"] in ("queued", "running"):
        # no worker: a run whose request died with its instance (out of memory, a deploy, the timeout) would show as
        # running forever; once its lease is over it fails, and the page offers Retry
        found = jobs.give_up_stale(run_id) or found
    return _run_view(found)


@router.get("/runs/{run_id}/events")
async def events(run_id: str, stream: bool = False, after: int = 0):
    if jobs.get_run(run_id) is None:
        raise HTTPException(404)
    if not stream:
        return jobs.events_of(run_id, after)

    async def feed():
        last = after
        while True:
            for row in await run_in_threadpool(jobs.events_of, run_id, last):
                last = row["id"]
                yield f"data: {json.dumps(row, default=str)}\n\n"
            state = (await run_in_threadpool(jobs.get_run, run_id))["state"]
            if state in ("done", "failed"):
                yield f"event: end\ndata: {json.dumps({'state': state})}\n\n"
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(feed(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/runs/{run_id}/document")
def document(run_id: str) -> dict:
    """The saved document's pages and blocks, for the evidence view."""
    from docparser.service.steps import read_and_save, saved_document

    found = jobs.get_run(run_id)
    if found is None:
        raise HTTPException(404)
    file = jobs.get_file(found["file_id"])
    ocr = found["options"].get("ocr", True)
    text = saved_document(file["sha256"], ocr)
    if (
        text is None
    ):  # none saved (a fresh cloud instance, a cleared bucket): read the file again if it is here
        if not Path(file["stored_path"]).exists():
            raise HTTPException(404, "not read yet")
        try:
            text = read_and_save(file, ocr).model_dump_json()
        except Exception:
            raise HTTPException(404, "not read yet") from None
    saved = json.loads(text)
    return {
        "pages": saved["pages"],
        "media_type": saved["media_type"],
        "blocks": [
            {k: b.get(k) for k in ("id", "kind", "text", "location", "origin", "hidden")}
            for b in saved["blocks"]
        ],
    }


class Questions(BaseModel):
    questions: list[QuestionIn]


@router.post("/runs/{run_id}/questions")
async def add_questions(run_id: str, body: Questions, request: Request) -> dict:
    found = jobs.get_run(run_id)
    if found is None:
        raise HTTPException(404)
    if found["state"] != "done":
        raise HTTPException(409, "questions can be added to a finished run")
    if not body.questions:
        raise HTTPException(422, "no questions")
    options = RunOptions(**found["options"])
    if options.engines not in ("text", "vision"):
        options.engines = "vision"
    earlier = [QuestionIn(text=q["text"], as_=q["answer_type"]) for q in jobs.questions_of(run_id)]
    seen = {q.text.strip().lower() for q in earlier}
    added = []
    for q in body.questions:  # a repeat of an earlier question, in any case or type, is not asked twice
        if q.text.strip().lower() not in seen:
            seen.add(q.text.strip().lower())
            added.append(q)
    if get_settings().public:
        if len(body.questions) > MAX_NEW_QUESTIONS:
            raise HTTPException(422, f"at most {MAX_NEW_QUESTIONS} questions at a time")
        if len(earlier) + len(added) > MAX_RUN_QUESTIONS:
            raise HTTPException(422, f"at most {MAX_RUN_QUESTIONS} questions on one run")
    options.questions = earlier + added  # the new run answers the earlier questions too
    options.fresh = False
    run = jobs.existing_run(found["file_id"], options)  # an existing run is served without counting
    if run is None:
        with _ai_slot(request) as made:
            run, made[0] = jobs.enqueue(found["file_id"], options, reuse_document_of=run_id)
    return await _started(run)


@router.post("/runs/{run_id}/retry")
async def retry(run_id: str, request: Request) -> dict:
    with _ai_slot(request) as made:
        found = jobs.retry(run_id)
        if found is None:
            raise HTTPException(409, "only a failed run can be retried")
        made[0] = True
    return await _started(found)


# samples


def _samples() -> list[dict]:
    listed = get_settings().samples / "samples.yaml"
    if not listed.exists():
        return []
    return yaml.safe_load(listed.read_text(encoding="utf-8")) or []


@router.get("/samples")
def samples() -> list[dict]:
    return _samples()


@router.post("/samples/{name}/run")
async def run_sample(name: str, request: Request) -> dict:
    sample = next((s for s in _samples() if s["name"] == name), None)
    if sample is None:
        raise HTTPException(404)
    path = get_settings().samples / "files" / sample["file"]
    file = await run_in_threadpool(jobs.file_for, path, sample["file"])
    options = RunOptions(
        type=sample.get("type"),
        engines=sample.get("engines", "vision"),
        ocr=sample.get("ocr", True),
        questions=[QuestionIn(**q) for q in sample.get("questions", [])],
    )
    run = jobs.existing_run(file["id"], options)  # an existing run is served without counting
    if run is None:
        with _ai_slot(request) as made:
            run, made[0] = jobs.enqueue(file["id"], options)
    return await _started(run)


# schemas


def _check_type(type_id: str | None) -> None:
    from docparser.service.steps import registry, schema_for

    try:
        schema_for(type_id, registry())
    except ValueError:
        raise HTTPException(422, "unknown document type") from None


@router.get("/schemas")
def schemas() -> list[dict]:
    from docparser.classify.classifier import latest
    from docparser.service.steps import registry

    return [
        {
            "id": s.id,
            "key": s.key,
            "origin": s.origin,
            "fields": [{"name": f.name, "type": str(f.type)} for f in s.fields],
        }
        for s in latest(registry()).values()
    ]


@router.get("/schemas/drafts")
def drafts() -> list[dict]:
    from docparser.registry.loader import read_schema

    folder = get_settings().home / "drafts"
    out = []
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        try:
            s = read_schema(path)
            out.append({"name": path.name, "key": s.key, "fields": [f.name for f in s.fields], "error": None})
        except Exception as error:
            out.append({"name": path.name, "key": None, "fields": [], "error": type(error).__name__})
    return out


class Approve(BaseModel):
    type_id: str


@router.post("/schemas/drafts/{name}/approve")
def approve_draft(name: str, body: Approve) -> dict:
    from docparser.privacy import private_pattern
    from docparser.registry.draft import approve
    from docparser.registry.loader import SchemaError

    _not_public()
    s = get_settings()
    path = s.home / "drafts" / Path(name).name
    if not path.exists():
        raise HTTPException(404)
    target = s.home / "schemas"
    target.mkdir(parents=True, exist_ok=True)
    has_list = private_pattern() is not None
    try:
        saved = approve(path, body.type_id, root=target, private_scan=has_list)
    except SchemaError as error:
        raise HTTPException(422, str(error)) from None
    warning = (
        None if has_list else "no private word list here, so the schema was not scanned for private words"
    )
    return {"saved": saved.name, "warning": warning}


# report and health


@router.get("/report")
def report() -> dict:
    from docparser.confidence.rates import RATES

    rates = json.loads(RATES.read_text(encoding="utf-8")) if RATES.exists() else None
    results = sorted(p.name for p in (ROOT / "docs" / "results").glob("*.md"))
    summary = None
    if rates:
        counts = rates.get("counts", {})
        summary = {
            "fingerprint": rates.get("fingerprint"),
            "runs": rates.get("runs"),
            "levels": len(counts),
            "patterns": [
                {"level": k, "right": v[0], "total": v[1]}
                for k, v in sorted(counts.items())
                if k.count("|") == 1
            ],
        }
    return {"rates": summary, "results": results}


@router.get("/report/results/{name}")
def result_doc(name: str) -> Response:
    path = ROOT / "docs" / "results" / Path(name).name
    if not path.exists() or path.suffix != ".md":
        raise HTTPException(404)
    return Response(path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")


@router.get("/health")
def health() -> dict:
    from docparser.service.db import pool
    from docparser.service.stores import make_ledger

    s = get_settings()
    db, seen = False, None
    try:
        with pool().connection() as conn:
            row = conn.execute(
                "select extract(epoch from now() - max(seen_at))::int as ago from workers"
            ).fetchone()
            db, seen = True, row["ago"]
    except Exception:
        pass
    try:
        spent = str(make_ledger(s).spent().quantize(Decimal("0.0001")))
    except Exception:
        spent = None
    return {
        "db": db,
        "worker_seen_seconds_ago": seen,
        "inline_jobs": s.inline_jobs,
        "paid_ai": s.paid_ai,
        "ledger_usd": spent,
        "ceiling_usd": str(min(Decimal("4.50"), s.ceiling_usd)),
        "model": s.model,
        "public": s.public,
        "ai_runs_left_today": _left_today() if s.public else None,
    }


def _left_today() -> int | None:
    from docparser.service.ratelimit import left_today

    try:
        return left_today()
    except Exception:
        return None
