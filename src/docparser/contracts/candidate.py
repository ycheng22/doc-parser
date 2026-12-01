"""One engine's reading of one field, with its evidence."""

from decimal import Decimal
from enum import StrEnum

from docparser.contracts.base import Model
from docparser.contracts.locations import Location
from docparser.contracts.values import Value


class Engine(StrEnum):
    native = "native"
    rules = "rules"
    column_map = "column_map"
    text_ai = "text_ai"
    vision_ai = "vision_ai"
    baseline_ai = "baseline_ai"
    oracle = "oracle"


class Evidence(Model):
    block_ids: list[str] = []
    quote: str | None = None
    location: Location | None = None


class Candidate(Model):
    field: str
    raw: str | None
    value: Value
    engine: Engine
    engine_version: str
    evidence: list[Evidence] = []
    model: str | None = None
    prompt_version: str | None = None
    cost_usd: Decimal = Decimal(0)
    ms: int = 0
    rejected_reason: str | None = None
