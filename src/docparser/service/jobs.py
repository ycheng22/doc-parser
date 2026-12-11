"""The job queue in Postgres: files, runs, events. A run is claimed with FOR UPDATE SKIP LOCKED and held by a lease; a
run whose lease ran out (a killed worker) is claimable again. Rows are plain dicts."""

import hashlib
import json
import uuid
from pathlib import Path
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from docparser.contracts.result import RunResult
from docparser.service.db import pool
from docparser.service.settings import get_settings

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = {1: 10, 2: 60}


class QuestionIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    text: str = Field(min_length=1, max_length=300)
    as_: str = Field("auto", alias="as")

    @field_validator("text")
    @classmethod
    def _no_nul_text(cls, text: str) -> str:  # Postgres refuses NUL in text and jsonb
        return text.replace("\x00", "")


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
    """Also holds whether paid AI is on and the model, so switching paid AI on gives a new run rather than the old
    one with AI unavailable."""
    from docparser.confidence.rates import RATES, code_hash

    settings = get_settings()
    rates = RATES.read_bytes() if RATES.exists() else b""
    body = json.dumps(options.model_dump(by_alias=True, exclude={"fresh"}), sort_keys=True)
    ai = f"{settings.paid_ai}|{settings.model}"
    key = hashlib.sha256(f"{sha}|{body}|{code_hash()}|{ai}|".encode() + rates).hexdigest()
    return f"{key}-{uuid.uuid4().hex[:8]}" if options.fresh else key


# the AI runtime's notes (ai/runtime.py) as they reach a field's failed ai_* step: the call never gave an answer
_AI_DOWN = ("AI call failed (", "project spending cap reached", "not recorded")


def ai_failed(run: dict) -> bool:
    """With paid AI on, a finished run where an AI call itself failed (a timeout, an outage, the spending ceiling) on
    any field, the user's questions included: not worth serving again, since a new run may now succeed. A field the
    AI answered 'no value found', or whose answer was rejected, is not this."""
    if not get_settings().paid_ai:
        return False
    fields = ((run.get("result") or {}).get("fields")) or {}
    return any(
        step.get("status") == "failed"
        and str(step.get("step", "")).startswith("ai_")
        and str(step.get("detail") or "").startswith(_AI_DOWN)
        for field in fields.values()
        if isinstance(field, dict)
        for step in field.get("path") or []
    )


def existing_run(file_id: str, options: RunOptions) -> dict | None:
    """The run enqueue would return for these options, if there is one; public mode serves it without counting. A
    finished run whose AI failed is not returned, and options.fresh is set so the next enqueue makes a new run."""
    file = get_file(file_id)
    if file is None or options.fresh:
        return None
    with pool().connection() as conn:
        run = conn.execute(
            "select * from runs where idempotency_key = %s", (idempotency_key(file["sha256"], options),)
        ).fetchone()
    if run is not None and run["state"] == "done" and ai_failed(run):
        options.fresh = True
        return None
    return run


def enqueue(file_id: str, options: RunOptions, reuse_document_of: str | None = None) -> tuple[dict, bool]:
    """One run per file, options, engine code and rates: the same request returns the existing run. Also says
    whether this call created the run (public mode counts only those)."""
    file = get_file(file_id)
    if file is None:
        raise KeyError(file_id)
    key = idempotency_key(file["sha256"], options)
    with pool().connection() as conn, conn.transaction():  # the run and its questions appear together
        row = conn.execute(
            "insert into runs (id, file_id, options, idempotency_key, reuse_document_of) "
            "values (%s, %s, %s, %s, %s) on conflict (idempotency_key) do nothing returning *",
            (new_id(), file_id, Jsonb(options.model_dump(by_alias=True)), key, reuse_document_of),
        ).fetchone()
        if row is None:
            return conn.execute("select * from runs where idempotency_key = %s", (key,)).fetchone(), False
        for position, q in enumerate(options.questions, 1):
            conn.execute(
                "insert into questions (run_id, position, text, answer_type) values (%s, %s, %s, %s)",
                (row["id"], position, q.text, q.as_),
            )
        conn.execute("notify runs")
        return row, True


def _expire_dead(conn) -> None:
    """A run whose lease ran out on its last attempt killed its worker each time (out of memory, say): it fails
    instead of being claimed again."""
    dead = conn.execute(
        "update runs set state = 'failed', error_code = 'lease_expired', finished_at = now(), lease_until = null "
        "where state = 'running' and lease_until < now() and attempts >= %s returning id",
        (MAX_ATTEMPTS,),
    ).fetchall()
    for row in dead:
        conn.execute(
            "insert into events (run_id, step, kind, code) values (%s, 'run', 'failed', 'lease_expired')",
            (row["id"],),
        )


def claim(worker_id: str, run_id: str | None = None) -> dict | None:
    """The oldest claimable run; or, with run_id (inline jobs), that run whatever its backoff."""
    lease = get_settings().lease_seconds
    with pool().connection() as conn, conn.transaction():
        _expire_dead(conn)
        claimable = "(state = 'queued' or (state = 'running' and lease_until < now()))"
        if run_id is None:
            row = conn.execute(
                f"select id from runs where next_attempt_at <= now() and {claimable} "
                "order by created_at for update skip locked limit 1"
            ).fetchone()
        else:
            row = conn.execute(
                f"select id from runs where id = %s and {claimable} for update skip locked", (run_id,)
            ).fetchone()
        if row is None:
            return None
        return conn.execute(
            "update runs set state = 'running', attempts = attempts + 1, "
            "lease_until = now() + make_interval(secs => %s) where id = %s returning *",
            (lease, row["id"]),
        ).fetchone()


# finish, fail and renew act only while the run is still this claim's: same attempt, still running. A worker whose
# lease ran out and was claimed again by another changes nothing.
_HELD = "id = %s and attempts = %s and state = 'running'"


def renew(run: dict) -> bool:
    lease = get_settings().lease_seconds
    with pool().connection() as conn:
        held = conn.execute(
            f"update runs set lease_until = now() + make_interval(secs => %s) where {_HELD} returning id",
            (lease, run["id"], run["attempts"]),
        ).fetchone()
    return held is not None


def _no_nul(value):
    """Postgres text and jsonb refuse NUL characters, which a text file can carry past the intake sniff."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {_no_nul(k): _no_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_nul(v) for v in value]
    return value


def finish(run: dict, result: RunResult) -> bool:
    """False when the run is no longer this claim's."""
    with pool().connection() as conn:
        held = conn.execute(
            "update runs set state = 'done', result = %s, finished_at = now(), lease_until = null, "
            f"error_code = null where {_HELD} returning id",
            (Jsonb(_no_nul(json.loads(result.model_dump_json()))), run["id"], run["attempts"]),
        ).fetchone()
    return held is not None


def fail(run: dict, code: str) -> str:
    """Back to the queue with a backoff, or failed after the last attempt; returns the new state ('lost' when the
    run is no longer this claim's)."""
    attempts = run["attempts"]
    with pool().connection() as conn:
        if attempts >= MAX_ATTEMPTS:
            held = conn.execute(
                "update runs set state = 'failed', error_code = %s, finished_at = now(), lease_until = null "
                f"where {_HELD} returning id",
                (code, run["id"], attempts),
            ).fetchone()
            return "failed" if held else "lost"
        held = conn.execute(
            "update runs set state = 'queued', error_code = %s, lease_until = null, "
            f"next_attempt_at = now() + make_interval(secs => %s) where {_HELD} returning id",
            (code, BACKOFF_SECONDS[attempts], run["id"], attempts),
        ).fetchone()
        return "queued" if held else "lost"


def give_up_stale(run_id: str) -> dict | None:
    """Inline jobs only: a run still running after its lease, or still queued a lease after it was due, lost its
    request; it fails (lease_expired) so it can be retried. None when the run is not stale."""
    lease = get_settings().lease_seconds
    with pool().connection() as conn, conn.transaction():
        row = conn.execute(
            "update runs set state = 'failed', error_code = 'lease_expired', finished_at = now(), lease_until = null "
            "where id = %s and ((state = 'running' and lease_until < now()) or "
            "(state = 'queued' and next_attempt_at < now() - make_interval(secs => %s))) returning *",
            (run_id, lease),
        ).fetchone()
        if row is not None:
            conn.execute(
                "insert into events (run_id, step, kind, code) values (%s, 'run', 'failed', 'lease_expired')",
                (run_id,),
            )
        return row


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


def list_runs(limit: int = 100, public: bool = False) -> list[dict]:
    """In public mode, runs made by adding questions are left out: a visitor's questions are seen only by its id."""
    only = "where r.reuse_document_of is null " if public else ""
    with pool().connection() as conn:
        return conn.execute(
            "select r.id, r.file_id, f.name, r.options, r.state, r.attempts, r.created_at, r.finished_at, "
            "r.error_code, r.result->>'cost_usd' as cost_usd, r.result->>'ms' as ms, "
            "r.result->>'document_type' as document_type from runs r join files f on f.id = r.file_id "
            f"{only}order by r.created_at desc limit %s",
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
