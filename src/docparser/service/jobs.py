"""The job queue in Postgres: files, runs, events. A run is claimed with FOR UPDATE SKIP LOCKED and held by a lease; a
run whose lease ran out (a killed worker) is claimable again. Rows are plain dicts."""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from docparser.contracts.result import RunResult
from docparser.service.db import pool
from docparser.service.settings import get_settings

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = {1: 10, 2: 60}


class QuestionIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    text: str = Field(min_length=1, max_length=300)
    as_: str = Field("auto", alias="as")


class RunOptions(BaseModel):
    type: str | None = None
    engines: Literal["native", "rules", "text", "vision"] = "vision"
    ocr: bool = True
    questions: list[QuestionIn] = []
    fresh: bool = False


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def add_file(data: bytes, name: str) -> dict:
    """Stored under home/uploads/<sha256>; the same bytes give the same file row."""
    sha = hashlib.sha256(data).hexdigest()
    folder = get_settings().home / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    suffix = Path(name).suffix.lower()[:10]
    path = folder / f"{sha}{suffix}"
    if not path.exists():
        partial = path.with_suffix(f".{uuid.uuid4().hex}.partial")
        partial.write_bytes(data)
        partial.replace(path)
    return file_for(path, name)


def file_for(path: Path, name: str) -> dict:
    """A file row for a file already on disk (an upload, or a bundled sample)."""
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    with pool().connection() as conn:
        conn.execute(
            "insert into files (id, sha256, name, size, stored_path) values (%s, %s, %s, %s, %s) "
            "on conflict (sha256) do nothing",
            (new_id(), sha, Path(name).name[:200], path.stat().st_size, str(path)),
        )
        row = conn.execute("select * from files where sha256 = %s", (sha,)).fetchone()
        if not Path(row["stored_path"]).exists():  # the stored copy is gone (a wiped volume): use this one
            row = conn.execute(
                "update files set stored_path = %s where id = %s returning *", (str(path), row["id"])
            ).fetchone()
        return row


def get_file(file_id: str) -> dict | None:
    with pool().connection() as conn:
        return conn.execute("select * from files where id = %s", (file_id,)).fetchone()


def idempotency_key(sha: str, options: RunOptions) -> str:
    from docparser.confidence.rates import RATES, code_hash

    rates = RATES.read_bytes() if RATES.exists() else b""
    body = json.dumps(options.model_dump(by_alias=True, exclude={"fresh"}), sort_keys=True)
    key = hashlib.sha256(f"{sha}|{body}|{code_hash()}|".encode() + rates).hexdigest()
    return f"{key}-{uuid.uuid4().hex[:8]}" if options.fresh else key


def enqueue(file_id: str, options: RunOptions, reuse_document_of: str | None = None) -> dict:
    """One run per file, options, engine code and rates: the same request returns the existing run."""
    file = get_file(file_id)
    if file is None:
        raise KeyError(file_id)
    key = idempotency_key(file["sha256"], options)
    with pool().connection() as conn:
        row = conn.execute(
            "insert into runs (id, file_id, options, idempotency_key, reuse_document_of) "
            "values (%s, %s, %s, %s, %s) on conflict (idempotency_key) do nothing returning *",
            (new_id(), file_id, Jsonb(options.model_dump(by_alias=True)), key, reuse_document_of),
        ).fetchone()
        if row is None:
            return conn.execute("select * from runs where idempotency_key = %s", (key,)).fetchone()
        for position, q in enumerate(options.questions, 1):
            conn.execute(
                "insert into questions (run_id, position, text, answer_type) values (%s, %s, %s, %s)",
                (row["id"], position, q.text, q.as_),
            )
        conn.execute("notify runs")
        return row


def claim(worker_id: str) -> dict | None:
    lease = get_settings().lease_seconds
    with pool().connection() as conn, conn.transaction():
        row = conn.execute(
            "select id from runs where next_attempt_at <= now() and "
            "(state = 'queued' or (state = 'running' and lease_until < now())) "
            "order by created_at for update skip locked limit 1"
        ).fetchone()
        if row is None:
            return None
        return conn.execute(
            "update runs set state = 'running', attempts = attempts + 1, "
            "lease_until = now() + make_interval(secs => %s) where id = %s returning *",
            (lease, row["id"]),
        ).fetchone()


def renew(run_id: str) -> None:
    lease = get_settings().lease_seconds
    with pool().connection() as conn:
        conn.execute(
            "update runs set lease_until = now() + make_interval(secs => %s) where id = %s and state = 'running'",
            (lease, run_id),
        )


def finish(run_id: str, result: RunResult) -> None:
    with pool().connection() as conn:
        conn.execute(
            "update runs set state = 'done', result = %s, finished_at = now(), lease_until = null, error_code = null "
            "where id = %s",
            (Jsonb(json.loads(result.model_dump_json())), run_id),
        )


def fail(run_id: str, code: str) -> str:
    """Back to the queue with a backoff, or failed after the last attempt; returns the new state."""
    with pool().connection() as conn:
        attempts = conn.execute("select attempts from runs where id = %s", (run_id,)).fetchone()["attempts"]
        if attempts >= MAX_ATTEMPTS:
            conn.execute(
                "update runs set state = 'failed', error_code = %s, finished_at = now(), lease_until = null "
                "where id = %s",
                (code, run_id),
            )
            return "failed"
        conn.execute(
            "update runs set state = 'queued', error_code = %s, lease_until = null, "
            "next_attempt_at = now() + make_interval(secs => %s) where id = %s",
            (code, BACKOFF_SECONDS[attempts], run_id),
        )
        return "queued"


def retry(run_id: str) -> dict | None:
    """A failed run goes back to the queue with fresh attempts."""
    with pool().connection() as conn:
        row = conn.execute(
            "update runs set state = 'queued', attempts = 0, next_attempt_at = now(), error_code = null "
            "where id = %s and state = 'failed' returning *",
            (run_id,),
        ).fetchone()
        if row is not None:
            conn.execute("notify runs")
        return row


def event(
    run_id: str, step: str, kind: str, *, ms: int = 0, cost_usd=0, ai_calls: int = 0, code: str | None = None
):
    with pool().connection() as conn:
        conn.execute(
            "insert into events (run_id, step, kind, ms, cost_usd, ai_calls, code) values (%s, %s, %s, %s, %s, %s, %s)",
            (run_id, step, kind, ms, cost_usd, ai_calls, code),
        )


def get_run(run_id: str) -> dict | None:
    with pool().connection() as conn:
        return conn.execute("select * from runs where id = %s", (run_id,)).fetchone()


def list_runs(limit: int = 100) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(
            "select r.id, r.file_id, f.name, r.options, r.state, r.attempts, r.created_at, r.finished_at, "
            "r.error_code, r.result->>'cost_usd' as cost_usd, r.result->>'ms' as ms, "
            "r.result->>'document_type' as document_type from runs r join files f on f.id = r.file_id "
            "order by r.created_at desc limit %s",
            (limit,),
        ).fetchall()


def events_of(run_id: str, after: int = 0) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(
            "select * from events where run_id = %s and id > %s order by id", (run_id, after)
        ).fetchall()


def questions_of(run_id: str) -> list[dict]:
    with pool().connection() as conn:
        return conn.execute(
            "select position, text, answer_type from questions where run_id = %s order by position", (run_id,)
        ).fetchall()


def heartbeat(worker_id: str) -> None:
    with pool().connection() as conn:
        conn.execute(
            "insert into workers (id) values (%s) on conflict (id) do update set seen_at = now()",
            (worker_id,),
        )
