"""JSON lines on stdout. Only allow-listed fields are written, and an exception is written as its type name, never its
message or a traceback: either can carry document text (a pydantic error echoes its input)."""

import json
import logging
import sys
import time

ALLOWED = (
    "run_id",
    "file_id",
    "step",
    "attempt",
    "ms",
    "cost_usd",
    "ai_calls",
    "code",
    "state",
    "count",
    "worker",
)


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    @staticmethod
    def _event(record: logging.LogRecord) -> str:
        """Our own loggers write fixed text; uvicorn's are its own fixed messages; any other library's message (which
        could quote data) is replaced by its logger name."""
        plain = isinstance(record.msg, str) and not record.args
        if plain and record.name.split(".")[0] in ("docparser", "uvicorn"):
            return record.msg
        return record.name

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname.lower(),
            "service": self.service,
            "event": self._event(record),
        }
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            _, method, path, _, status = record.args
            line.update(event="http", method=str(method), path=str(path).split("?", 1)[0], status=str(status))
        for key in ALLOWED:
            if key in record.__dict__:
                line[key] = str(record.__dict__[key])
        if record.exc_info and record.exc_info[0] is not None:
            line["error"] = record.exc_info[0].__name__
        return json.dumps(line)


def setup(service: str) -> None:
    """Route every logger through the JSON formatter; uvicorn's access log is kept (paths and status only)."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers[:] = []
        logger.propagate = True


log = logging.getLogger("docparser")
