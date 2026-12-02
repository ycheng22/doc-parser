"""Requests, responses and errors shared by every provider."""

import hashlib
import json
from decimal import Decimal
from typing import Annotated, Literal, Protocol

from pydantic import Field

from docparser.contracts.base import Model


class TextPart(Model):
    kind: Literal["text"] = "text"
    text: str


class ImagePart(Model):
    kind: Literal["image"] = "image"
    media_type: Literal["image/png", "image/jpeg"]
    data: bytes


class AIRequest(Model):
    task: str
    model: str
    prompt_version: str
    instructions: str
    parts: list[Annotated[TextPart | ImagePart, Field(discriminator="kind")]]
    output_schema: dict
    max_output_tokens: int
    reasoning_effort: str
    image_detail: Literal["low", "high", "original", "auto"] = "high"
    sample: int = 0  # asks the same thing again as a new request; never sent to the model


class AIResponse(Model):
    output: dict
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    ms: int
    replayed: bool


ErrorKind = Literal["refused", "incomplete", "invalid", "timeout", "unavailable"]


class AIError(Exception):
    """The call produced no usable answer.

    cost_usd is what it added to the ledger: billed, or reserved when billing is unknown.
    Token counts are known only when the model did answer.
    """

    def __init__(
        self,
        kind: ErrorKind,
        cost_usd: Decimal = Decimal(0),
        detail: str = "",
        *,
        input_tokens: int = 0,
        cached_input_tokens: int = 0,
        output_tokens: int = 0,
    ):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.cost_usd = cost_usd
        self.input_tokens = input_tokens
        self.cached_input_tokens = cached_input_tokens
        self.output_tokens = output_tokens


class BudgetExceeded(Exception):
    """The call was not made because it could pass the spending cap."""


class NoRecording(Exception):
    """Replay only, and this request was never recorded."""


class Provider(Protocol):
    def complete(self, request: AIRequest) -> AIResponse: ...


def request_key(request: AIRequest) -> str:
    """SHA-256 over every field; images enter by their own hash."""
    parts = [
        ["text", p.text]
        if isinstance(p, TextPart)
        else ["image", p.media_type, hashlib.sha256(p.data).hexdigest()]
        for p in request.parts
    ]
    everything = {
        "task": request.task,
        "model": request.model,
        "prompt_version": request.prompt_version,
        "instructions": request.instructions,
        "parts": parts,
        "output_schema": request.output_schema,
        "max_output_tokens": request.max_output_tokens,
        "reasoning_effort": request.reasoning_effort,
        "image_detail": request.image_detail,
    }
    if request.sample:
        everything["sample"] = request.sample
    return hashlib.sha256(json.dumps(everything, sort_keys=True).encode()).hexdigest()
