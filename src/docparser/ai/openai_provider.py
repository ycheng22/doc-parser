"""OpenAI Responses API behind the ledger."""

import base64
import json
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import jsonschema
import openai

from docparser.ai.ledger import Ledger
from docparser.ai.prices import actual_usd, worst_case_usd
from docparser.ai.types import AIError, AIRequest, AIResponse, ErrorKind, ImagePart

TIMEOUT_SECONDS = 90
MAX_ATTEMPTS = 3


class OpenAIProvider:
    def __init__(self, ledger: Ledger, client: Any = None, sleep: Callable[[float], None] = time.sleep):
        self._ledger = ledger
        self._client = client or openai.OpenAI(timeout=TIMEOUT_SECONDS, max_retries=0)
        self._sleep = sleep

    def complete(self, request: AIRequest) -> AIResponse:
        lost = Decimal(0)  # reserved by attempts whose billing is unknown
        for attempt in range(1, MAX_ATTEMPTS + 1):
            estimate = worst_case_usd(request)
            reservation = self._ledger.reserve(estimate, f"{request.task} {request.model}")
            started = time.monotonic()
            try:
                response = self._client.responses.create(**_arguments(request))
            except openai.APIStatusError as error:
                code = error.status_code
                if 400 <= code < 500 and code != 408:
                    self._ledger.settle(reservation, Decimal(0))  # refused before any work, so not billed
                else:
                    lost += estimate
                retry = code in {408, 429} or code >= 500
                if not retry or attempt == MAX_ATTEMPTS:
                    raise AIError("unavailable", lost, f"HTTP {code}") from error
            except openai.APIConnectionError as error:  # includes timeouts
                lost += estimate  # maybe billed, so the reservation stays
                if attempt == MAX_ATTEMPTS:
                    kind = "timeout" if isinstance(error, openai.APITimeoutError) else "unavailable"
                    raise AIError(kind, lost) from error
            except openai.APIError as error:
                raise AIError("invalid", lost + estimate, type(error).__name__) from error
            else:
                return self._finish(request, response, reservation, lost, started)
            self._sleep(2.0**attempt)
        raise AssertionError("unreachable")

    def _finish(
        self, request: AIRequest, response: Any, reservation: str, lost: Decimal, started: float
    ) -> AIResponse:
        usage = response.usage
        if usage is None:
            raise AIError("invalid", lost + worst_case_usd(request), "no usage reported")
        cached = getattr(usage.input_tokens_details, "cached_tokens", 0) or 0
        cost = actual_usd(request.model, usage.input_tokens, cached, usage.output_tokens)
        self._ledger.settle(reservation, cost)

        def failed(kind: ErrorKind) -> AIError:
            return AIError(
                kind,
                lost + cost,
                input_tokens=usage.input_tokens,
                cached_input_tokens=cached,
                output_tokens=usage.output_tokens,
            )

        contents = [c for item in (response.output or []) for c in (getattr(item, "content", None) or [])]
        if any(getattr(c, "type", "") == "refusal" for c in contents):
            raise failed("refused")
        if response.status != "completed":
            raise failed("incomplete")
        try:
            output = json.loads(response.output_text)
            jsonschema.validate(output, request.output_schema)
        except (ValueError, TypeError, jsonschema.ValidationError) as error:
            raise failed("invalid") from error
        return AIResponse(
            output=output,
            input_tokens=usage.input_tokens,
            cached_input_tokens=cached,
            output_tokens=usage.output_tokens,
            cost_usd=cost + lost,
            ms=round((time.monotonic() - started) * 1000),
            replayed=False,
        )


def _arguments(request: AIRequest) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    for part in request.parts:
        if isinstance(part, ImagePart):
            data = base64.b64encode(part.data).decode()
            content.append(
                {
                    "type": "input_image",
                    "image_url": f"data:{part.media_type};base64,{data}",
                    "detail": request.image_detail,
                }
            )
        else:
            content.append({"type": "input_text", "text": part.text})
    return {
        "model": request.model,
        "instructions": request.instructions,
        "input": [{"role": "user", "content": content}],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "answer",
                "schema": request.output_schema,
                "strict": True,
            }
        },
        "reasoning": {"effort": request.reasoning_effort},
        "max_output_tokens": request.max_output_tokens,
        "store": False,
    }
