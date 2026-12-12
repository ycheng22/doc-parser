"""Gemini generateContent (REST, no SDK) behind its own ledger, answering the same AIRequest as OpenAI.

The request maps one to one: instructions become the system instruction, text and image parts the user turn, the
output schema a JSON schema the reply must follow. Thinking tokens are billed as output, so the output allowance is
the request's own plus THINKING_TOKENS, and the reservation covers both.
"""

import base64
import json
import os
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import jsonschema

from docparser.ai.ledger import Ledger
from docparser.ai.prices import MILLION, actual_usd, price, worst_case_usd
from docparser.ai.types import AIError, AIRequest, AIResponse, ErrorKind, ImagePart

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
KEY_VARIABLE = "GEME_API_KEY"
TIMEOUT_SECONDS = 120
MAX_ATTEMPTS = 3
THINKING_TOKENS = (
    4096  # output allowance for thinking, on top of the request's own; raise if replies end MAX_TOKENS
)
# gpt-6-luna's $0.002 scaled by the price ratio (15x) is $0.03; thinking adds up to THINKING_TOKENS at the output
# price per call (about 2.6 calls a document on the test sample), so Gemini may make the same requests per document
PER_DOCUMENT_USD = Decimal("0.10")


class GeminiProvider:
    def __init__(
        self,
        ledger: Ledger,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        key: str | None = None,
    ):
        self._ledger = ledger
        self._key = (key if key is not None else os.environ.get(KEY_VARIABLE, "")).strip()
        if not self._key:
            raise RuntimeError(f"{KEY_VARIABLE} is not set")
        self._client = client or httpx.Client(timeout=TIMEOUT_SECONDS)
        self._sleep = sleep

    def complete(self, request: AIRequest) -> AIResponse:
        lost = Decimal(0)  # reserved by attempts whose billing is unknown
        for attempt in range(1, MAX_ATTEMPTS + 1):
            estimate = reserve_usd(request)
            reservation = self._ledger.reserve(estimate, f"{request.task} {request.model}")
            started = time.monotonic()
            try:
                response = self._client.post(
                    URL.format(model=request.model),
                    headers={"x-goog-api-key": self._key},
                    json=_body(request),
                )
                response.raise_for_status()
            except httpx.HTTPStatusError as error:
                code = error.response.status_code
                if 400 <= code < 500 and code not in {408, 429}:
                    self._ledger.settle(reservation, Decimal(0))  # refused before any work, so not billed
                    raise AIError("unavailable", lost, f"HTTP {code}") from error
                if code == 429:
                    self._ledger.settle(reservation, Decimal(0))
                else:
                    lost += estimate
                if attempt == MAX_ATTEMPTS:
                    raise AIError("unavailable", lost, f"HTTP {code}") from error
            except httpx.TimeoutException as error:
                lost += estimate  # maybe billed, so the reservation stays
                if attempt == MAX_ATTEMPTS:
                    raise AIError("timeout", lost) from error
            except httpx.TransportError as error:
                lost += estimate
                if attempt == MAX_ATTEMPTS:
                    raise AIError("unavailable", lost, type(error).__name__) from error
            else:
                return self._finish(request, response.json(), reservation, lost, started)
            self._sleep(2.0**attempt)
        raise AssertionError("unreachable")

    def _finish(
        self, request: AIRequest, body: dict, reservation: str, lost: Decimal, started: float
    ) -> AIResponse:
        usage = body.get("usageMetadata") or {}
        if "promptTokenCount" not in usage:
            raise AIError("invalid", lost + reserve_usd(request), "no usage reported")
        input_tokens = usage.get("promptTokenCount", 0)
        cached = usage.get("cachedContentTokenCount", 0)
        output_tokens = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        cost = actual_usd(request.model, input_tokens, cached, output_tokens)
        self._ledger.settle(reservation, cost)

        def failed(kind: ErrorKind, detail: str = "") -> AIError:
            return AIError(
                kind,
                lost + cost,
                detail,
                input_tokens=input_tokens,
                cached_input_tokens=cached,
                output_tokens=output_tokens,
            )

        if (body.get("promptFeedback") or {}).get("blockReason"):
            raise failed("refused", body["promptFeedback"]["blockReason"])
        candidates = body.get("candidates") or []
        if not candidates:
            raise failed("invalid", "no candidate")
        finish = candidates[0].get("finishReason", "")
        if finish in {"SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}:
            raise failed("refused", finish)
        if finish != "STOP":
            raise failed("incomplete", finish)
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        try:
            output = json.loads(text)
            jsonschema.validate(output, request.output_schema)
        except (ValueError, TypeError, jsonschema.ValidationError) as error:
            raise failed("invalid") from error
        return AIResponse(
            output=output,
            input_tokens=input_tokens,
            cached_input_tokens=cached,
            output_tokens=output_tokens,
            cost_usd=cost + lost,
            ms=round((time.monotonic() - started) * 1000),
            replayed=False,
        )


def reserve_usd(request: AIRequest) -> Decimal:
    """The worst case of the request plus the model's whole thinking allowance at the output price."""
    return worst_case_usd(request) + THINKING_TOKENS * price(request.model).output / MILLION


def _body(request: AIRequest) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    for part in request.parts:
        if isinstance(part, ImagePart):
            parts.append(
                {"inlineData": {"mimeType": part.media_type, "data": base64.b64encode(part.data).decode()}}
            )
        else:
            parts.append({"text": part.text})
    return {
        "systemInstruction": {"parts": [{"text": request.instructions}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": request.output_schema,
            "maxOutputTokens": request.max_output_tokens + THINKING_TOKENS,
            "thinkingConfig": {"thinkingLevel": request.reasoning_effort},
        },
    }
