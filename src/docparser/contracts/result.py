"""What a run returns for a document."""

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from docparser.contracts.base import Model
from docparser.contracts.candidate import Candidate, Evidence
from docparser.contracts.classification import Classification
from docparser.contracts.values import FieldType, Value


class Color(StrEnum):
    green = "green"
    yellow = "yellow"
    red = "red"
    grey = "grey"


class Reason(StrEnum):
    confirmed = "confirmed"
    likely = "likely"
    readings_disagree = "readings_disagree"
    document_does_not_add_up = "document_does_not_add_up"
    may_be_misread = "may_be_misread"  # a check fails and an input was read by OCR: misread or wrong print
    not_in_document = "not_in_document"
    files_disagree = (
        "files_disagree"  # a cross-file check failed: no matching deposit or charge in the bank statements
    )


class Step(StrEnum):
    classify = "classify"  # first in every path: how the document's type was chosen
    native = "native"
    ocr = "ocr"
    rules = "rules"
    column_map = "column_map"
    ai_text = "ai_text"
    ai_vision = "ai_vision"
    checks = "checks"
    cap = "cap"  # last, only when something holds the field to at most yellow: says why


class PathStep(Model):
    step: Step
    status: Literal["used", "skipped", "failed"]
    detail: str | None = None


class CheckResult(Model):
    check: str
    passed: bool
    detail: str
    fields: list[str] = []  # the fields whose values the check covered
    exact: bool = (
        True  # False for a pass only inside a check's tolerance (rate_of): it never confirms a value
    )
    # a check that could not judge its inputs (rate_of above its skip_above, such as Medicare wages over the wage
    # base): passed is False and it warns like a warn-only check, holding its fields at most yellow, never red
    warn: bool = False


class Confidence(Model):
    """Measured rate at which values with this evidence pattern were right."""

    rate: float
    support: int
    pattern: str


class FieldResult(Model):
    field: str
    type: FieldType
    value: Value
    raw: str | None = None
    color: Color | None = None
    reason: Reason | None = None
    confidence: Confidence | None = None
    candidates: list[Candidate] = []
    path: list[PathStep] = []
    checks: list[CheckResult] = []
    evidence: list[Evidence] = []  # of the reading that was chosen
    pattern: list[str] = []  # evidence pattern levels, most specific first; [] = not measurable


class RunResult(Model):
    run_id: str
    document_id: str
    document_type: str
    schema_id: str
    system: str
    fields: dict[str, FieldResult]
    cost_usd: Decimal = Decimal(0)
    ms: int = 0
    error: str | None = None
    warnings: list[str] = []  # from parsing, such as hidden_content or needs_ocr:2
    ai_calls: dict[str, int] = {}  # AI engine task -> requests made for this document, replayed or paid
    ai_cost_usd: dict[str, Decimal] = {}  # AI engine task -> what its answers cost at list prices
    classification: Classification | None = None
    draft_notes: list[str] = []  # an unknown document's drafted schema: what was dropped or trimmed, and why
    draft_file: str | None = (
        None  # its file name in the drafts folder (~/.docparser/drafts/); None when not saved
    )
    custom: list[str] = []  # the fields that answer a user's own questions (q1, q2...), in the order asked
