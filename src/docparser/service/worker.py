"""The worker: claim a run, execute it while a timer renews its lease, finish or fail it. Between claims it waits on
LISTEN runs (an enqueue sends NOTIFY) with a short timeout, so a run whose backoff ended is still picked up."""

import logging
import socket
import threading
import time
import uuid

import psycopg

from docparser.service import jobs, logs
from docparser.service.db import migrate
from docparser.service.settings import get_settings
from docparser.service.steps import execute

log = logging.getLogger("docparser.worker")
WAIT_SECONDS = 5
# error codes the engine raises on purpose (ValueError messages); anything else is logged by its type name only,
# since an exception message can carry document text
KNOWN_CODES = {"unknown_type"}


def _renewing(run: dict, worker_id: str, stop: threading.Event) -> None:
    """Renews the lease and sends the heartbeat while the run executes. A database error skips one renewal, never
    ends the loop."""
    every = max(5, get_settings().lease_seconds // 5)
    while not stop.wait(every):
        try:
            jobs.renew(run)
            jobs.heartbeat(worker_id)
        except Exception as error:
            log.warning("lease renewal failed", extra={"run_id": run["id"], "code": type(error).__name__})


def _code(error: Exception) -> str:
    text = str(error) if isinstance(error, ValueError) else ""
    return text if text in KNOWN_CODES else type(error).__name__


def work_one(worker_id: str, run_id: str | None = None) -> bool:
    """Claim and execute one run (with run_id, that run); False when none was waiting."""
    run = jobs.claim(worker_id, run_id)
    if run is None:
        return False
    extra = {"run_id": run["id"], "attempt": run["attempts"], "worker": worker_id}
    log.info("run claimed", extra=extra)
    stop = threading.Event()
    renewer = threading.Thread(target=_renewing, args=(run, worker_id, stop), daemon=True)
    renewer.start()
    started = time.perf_counter()
    try:
        result = execute(run)
        if not jobs.finish(run, result):
            log.warning("run lost its lease", extra=extra)
            return True
    except Exception as error:  # the type name only: a message can carry document text
        code = _code(error)
        try:
            jobs.event(run["id"], "run", "failed", code=code)
            state = jobs.fail(run, code)
        except Exception as again:
            state = "unrecorded"
            log.warning("run failure not recorded", extra={**extra, "code": type(again).__name__})
        log.warning("run failed", extra={**extra, "code": code, "state": state})
    else:
        log.info(
            "run done",
            extra={
                **extra,
                "ms": round((time.perf_counter() - started) * 1000),
                "cost_usd": result.cost_usd,
                "ai_calls": sum(result.ai_calls.values()),
                "code": result.error and result.error.split(":", 1)[0],
            },
        )
    finally:
        stop.set()
    return True


def run_inline(run_id: str) -> None:
    """Inline jobs (no worker): execute this run, retrying at once rather than after a backoff, until it is done or
    failed."""
    for _ in range(jobs.MAX_ATTEMPTS):
        if not work_one("inline", run_id):
            return


def run_forever() -> None:
    logs.setup("worker")
    migrate()
    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    log.info("worker started", extra={"worker": worker_id})
    listener = None
    while True:
        try:
            if listener is None or listener.closed:
                listener = psycopg.connect(get_settings().database_url, autocommit=True)
                listener.execute("listen runs")
            jobs.heartbeat(worker_id)
            if work_one(worker_id):
                continue
            for _ in listener.notifies(timeout=WAIT_SECONDS, stop_after=1):
                pass
        except Exception as error:  # a database blip: log the type, wait, go on
            log.warning("worker loop error", extra={"worker": worker_id, "code": type(error).__name__})
            if listener is not None:
                listener.close()
            listener = None
            time.sleep(WAIT_SECONDS)
