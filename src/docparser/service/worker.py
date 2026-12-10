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


def _renewing(run_id: str, stop: threading.Event) -> None:
    every = max(5, get_settings().lease_seconds // 5)
    while not stop.wait(every):
        jobs.renew(run_id)


def work_one(worker_id: str) -> bool:
    """Claim and execute one run; False when none was waiting."""
    run = jobs.claim(worker_id)
    if run is None:
        return False
    extra = {"run_id": run["id"], "attempt": run["attempts"], "worker": worker_id}
    log.info("run claimed", extra=extra)
    stop = threading.Event()
    renewer = threading.Thread(target=_renewing, args=(run["id"], stop), daemon=True)
    renewer.start()
    started = time.perf_counter()
    try:
        result = execute(run)
    except Exception as error:  # the type name only: a message can carry document text
        code = type(error).__name__ if not isinstance(error, ValueError) else str(error)[:40]
        if not code.replace("_", "").isalnum():
            code = type(error).__name__
        jobs.event(run["id"], "run", "failed", code=code)
        state = jobs.fail(run["id"], code)
        log.warning("run failed", extra={**extra, "code": code, "state": state})
    else:
        jobs.finish(run["id"], result)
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


def run_forever() -> None:
    logs.setup("worker")
    migrate()
    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    log.info("worker started", extra={"worker": worker_id})
    listener = psycopg.connect(get_settings().database_url, autocommit=True)
    listener.execute("listen runs")
    while True:
        jobs.heartbeat(worker_id)
        if work_one(worker_id):
            continue
        for _ in listener.notifies(timeout=WAIT_SECONDS, stop_after=1):
            pass
