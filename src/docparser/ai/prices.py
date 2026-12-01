"""Model prices and cost arithmetic."""

import json
from decimal import Decimal
from functools import cache
from pathlib import Path

import yaml

from docparser.ai.types import AIRequest, ImagePart, TextPart
from docparser.contracts.base import Model

MODELS = Path(__file__).parents[3] / "config" / "models.yaml"
MILLION = Decimal(1_000_000)


class Price(Model):
    input: Decimal
    cached_input: Decimal
    output: Decimal
    image_tokens_estimate: int
    reasoning_effort: str


@cache
def prices() -> dict[str, Price]:
    raw = yaml.safe_load(MODELS.read_text(encoding="utf-8"))
    return {name: Price.model_validate(values) for name, values in raw.items()}


def price(model: str) -> Price:
    if model not in prices():
        raise ValueError(f"model '{model}' has no price in {MODELS.name}")
    return prices()[model]


def actual_usd(model: str, input_tokens: int, cached_tokens: int, output_tokens: int) -> Decimal:
    p = price(model)
    fresh = input_tokens - cached_tokens
    return (fresh * p.input + cached_tokens * p.cached_input + output_tokens * p.output) / MILLION


def worst_case_usd(request: AIRequest) -> Decimal:
    """Every character counted at half a token, every image at its high estimate, all output used."""
    p = price(request.model)
    characters = len(request.instructions) + len(json.dumps(request.output_schema))
    characters += sum(len(part.text) for part in request.parts if isinstance(part, TextPart))
    images = sum(isinstance(part, ImagePart) for part in request.parts)
    tokens = characters // 2 + 200 + images * p.image_tokens_estimate
    return (tokens * p.input + request.max_output_tokens * p.output) / MILLION
