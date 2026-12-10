"""The evidence pattern of a field result (spec 6.9): what a measured rate is looked up by.

A pattern is colour | kind | source | engines | check:

- colour: the interim colour, after the yellow cap and before rates: green, yellow, red, grey
- kind: the field type: text, date, money, number, percent, yes_no, table
- source: where the chosen reading's evidence is: native (text from the file), ocr (OCR blocks), vision (only vision
  read it), none (grey: nothing was read; or a yes/no UNKNOWN that cites no block). Handwriting cannot be told from
  print at run time: it counts as ocr.
- engines: the engines whose accepted readings equal the chosen value, sorted and joined by "+" (rules+text_ai);
  none for grey
- check: check_fail (a check over the field failed), warn (only a check that warns: a warn-only check failed, or a
  check could not judge its inputs), check_pass (an equality over the field passed exactly), no_check (anything
  else, a pass only inside a tolerance included)

Levels go from specific to broad, dropping engines, then source, then kind:
green|money|native|rules+text_ai|check_pass, green|money|native|check_pass, green|money|check_pass, green|check_pass.
A field with no colour, or one held to at most yellow (classifier, draft, custom question), has no pattern: [].
"""

import re
from decimal import Decimal
from typing import Literal

from docparser.checks.signatures import EQUALITIES, fails, warns
from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import CanonicalDocument, Origin
from docparser.contracts.result import Color, FieldResult
from docparser.contracts.values import FieldType, Value
from docparser.evaluation.compare import _canonical

Source = Literal["native", "ocr", "vision", "none"]
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")  # a canonical money, number or percent cell


def _cell(value: object) -> str:
    """A table cell compared by its typed value: a number by its amount (12.50 is 12.5), other text with spaces and
    case folded."""
    text = " ".join(str(value).split())
    return str(Decimal(text).normalize()) if NUMBER.fullmatch(text) else text.casefold()


def _same(kind: FieldType, a: Value, b: Value) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        if not (isinstance(a, list) and isinstance(b, list)):
            return False

        def rows(value: list) -> list:
            return sorted(
                tuple(sorted((k, _cell(v)) for k, v in row.items() if v is not None))
                for row in value
                if isinstance(row, dict)
            )

        return rows(a) == rows(b)
    return _canonical(kind, a) == _canonical(kind, b)


def _backing(result: FieldResult) -> list[Candidate]:
    """The accepted readings equal to the chosen value."""
    if result.value in (None, []):
        return []
    return [
        c for c in result.candidates if not c.rejected_reason and _same(result.type, c.value, result.value)
    ]


def source_of(result: FieldResult, document: CanonicalDocument) -> Source:
    if result.color is Color.grey:
        return "none"
    backing = _backing(result)
    if backing and all(c.engine is Engine.vision_ai for c in backing):
        return "vision"
    by_id = {b.id: b for b in document.blocks}
    cited = [
        by_id[i]
        for c in backing
        if c.engine is not Engine.vision_ai
        for e in c.evidence
        for i in e.block_ids
        if i in by_id
    ]
    if not cited and result.type is FieldType.yes_no and result.value == "UNKNOWN":
        # a yes/no UNKNOWN cites no block: no reading to place
        return "none"
    if not cited:
        cited = [b for b in document.blocks if not b.hidden]
    return "ocr" if any(b.origin is Origin.ocr for b in cited) else "native"


def _check(result: FieldResult) -> str:
    if any(fails(c) for c in result.checks):
        return "check_fail"
    if any(warns(c) for c in result.checks):
        return "warn"
    if any(c.passed and c.exact and c.check in EQUALITIES for c in result.checks):
        return "check_pass"
    return "no_check"


def pattern_levels(result: FieldResult, document: CanonicalDocument) -> list[str]:
    if result.color is None:
        return []
    colour, kind, check = result.color.value, result.type.value, _check(result)
    source = source_of(result, document)
    engines = "+".join(sorted({c.engine.value for c in _backing(result)})) or "none"
    return [
        f"{colour}|{kind}|{source}|{engines}|{check}",
        f"{colour}|{kind}|{source}|{check}",
        f"{colour}|{kind}|{check}",
        f"{colour}|{check}",
    ]
