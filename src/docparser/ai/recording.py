"""Record answers so that nothing is paid for twice.

Only the answer or failure kind, and token counts, are kept. A billed failure is replayed as the same failure;
delete its file to try again. Where answers live is a RecordingStore: folders on disk by default, a table in the
service's Postgres for the cloud (service/stores.py).
"""

import json
import os
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from docparser.ai.ledger import home
from docparser.ai.types import AIError, AIRequest, AIResponse, NoRecording, Provider, request_key

TOKENS = ("input_tokens", "cached_input_tokens", "output_tokens")
BILLED_FAILURES = {"refused", "incomplete", "invalid"}


class RecordingStore(Protocol):
    def read(self, key: str) -> dict | None: ...
    def write(self, key: str, saved: dict) -> None: ...


class FileRecordings:
    """<folder>/<key[:2]>/<key>.json. Reads try `folder`, then each fallback (such as the bundled samples'
    recordings); writes go to `folder` only."""

    def __init__(self, folder: Path, fallbacks: list[Path] | None = None):
        self.folder = folder
        self.fallbacks = list(fallbacks or [])

    def _path(self, folder: Path, key: str) -> Path:
        return folder / key[:2] / f"{key}.json"

    def read(self, key: str) -> dict | None:
        for folder in (self.folder, *self.fallbacks):
            path = self._path(folder, key)
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        return None

    def write(self, key: str, saved: dict) -> None:
        path = self._path(self.folder, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(f".{uuid.uuid4().hex}.partial")
        partial.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        os.replace(partial, path)


class RecordingProvider:
    """Replays a recorded answer, otherwise asks `inner` and records. inner=None means replay only. `used` holds every
    key read or written, so the answers a set of documents needs can be copied (scripts/bundle_samples.py)."""

    def __init__(
        self, inner: Provider | None, folder: Path | None = None, store: RecordingStore | None = None
    ):
        self._inner = inner
        self._store = store or FileRecordings(folder or home() / "recordings")
        self.used: set[str] = set()

    def has(self, request: AIRequest) -> bool:
        return self._store.read(request_key(request)) is not None

    def complete(self, request: AIRequest) -> AIResponse:
        key = request_key(request)
        saved = self._store.read(key)
        if saved is not None:
            self.used.add(key)
            if saved["error"]:
                raise AIError(saved["error"], detail="replayed", **{k: saved[k] for k in TOKENS})
            return AIResponse(
                output=saved["output"],
                input_tokens=saved["input_tokens"],
                cached_input_tokens=saved["cached_input_tokens"],
                output_tokens=saved["output_tokens"],
                cost_usd=Decimal(0),
                ms=0,
                replayed=True,
            )
        if self._inner is None:
            raise NoRecording(f"{request.task} {request.model}")
        try:
            response = self._inner.complete(request)
        except AIError as error:
            if error.kind in BILLED_FAILURES and error.output_tokens:
                self._save(key, request, None, error.kind, error)
            raise
        self._save(key, request, response.output, None, response)
        return response

    def _save(
        self,
        key: str,
        request: AIRequest,
        output: dict | None,
        error: str | None,
        tokens: AIResponse | AIError,
    ) -> None:
        saved = {
            "key": key,
            "model": request.model,
            "prompt_version": request.prompt_version,
            "task": request.task,
            "output": output,
            "error": error,
            **{name: getattr(tokens, name) for name in TOKENS},
        }
        self._store.write(key, saved)
        self.used.add(key)
