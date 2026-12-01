"""Record answers so that nothing is paid for twice.

Only the answer or failure kind, and token counts, are kept. A billed failure is replayed as the same failure;
delete its file to try again.
"""

import json
import os
import uuid
from decimal import Decimal
from pathlib import Path

from docparser.ai.ledger import home
from docparser.ai.types import AIError, AIRequest, AIResponse, NoRecording, Provider, request_key

TOKENS = ("input_tokens", "cached_input_tokens", "output_tokens")
BILLED_FAILURES = {"refused", "incomplete", "invalid"}


class RecordingProvider:
    """Replays a recorded answer, otherwise asks `inner` and records. inner=None means replay only."""

    def __init__(self, inner: Provider | None, folder: Path | None = None):
        self._inner = inner
        self._folder = folder or home() / "recordings"

    def has(self, request: AIRequest) -> bool:
        return self._path(request).exists()

    def _path(self, request: AIRequest) -> Path:
        key = request_key(request)
        return self._folder / key[:2] / f"{key}.json"

    def complete(self, request: AIRequest) -> AIResponse:
        path = self._path(request)
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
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
                self._save(path, request, None, error.kind, error)
            raise
        self._save(path, request, response.output, None, response)
        return response

    def _save(
        self,
        path: Path,
        request: AIRequest,
        output: dict | None,
        error: str | None,
        tokens: AIResponse | AIError,
    ) -> None:
        saved = {
            "key": path.stem,
            "model": request.model,
            "prompt_version": request.prompt_version,
            "task": request.task,
            "output": output,
            "error": error,
            **{name: getattr(tokens, name) for name in TOKENS},
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(f".{uuid.uuid4().hex}.partial")
        partial.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        os.replace(partial, path)
