"""Interim colour, before calibration (spec 6.9). No percentages yet, and no grey: an engine without AI missing a
value does not prove the document lacks it.

- green: a passing sum, difference or balance covers the value, its inputs' readings agree, and no other candidate
  disagrees (an order check such as date_order cannot confirm a value)
- yellow: one unambiguous reading, nothing contradicts it (or checks chose it among readings that disagreed)
- red, readings_disagree: candidates differ and checks do not settle it
- red, document_does_not_add_up: one unambiguous reading per input on native text, and the check fails
- red, may_be_misread: a check fails and an input was read by OCR; one reading of the print cannot tell a
  misread from a document that does not add up
- no colour: not read
A failing warn-only check (no_duplicates: a charge may truly post twice) never makes a field red: it holds the field
at most yellow.
A document with any page that needs OCR never gets green from a check: an input may be on that page. A check whose
inputs lie on a page OCR read with low scores confirms nothing, and a table read by OCR is never green: a sum
confirms its amounts, not the descriptions beside them.
"""

from docparser.checks.signatures import WARN_ONLY
from docparser.contracts.result import CheckResult, Color, Reason


def color_for(
    *,
    read: bool,
    conflict: bool,
    settled: bool,
    checks: list[CheckResult],
    confirming: bool,
    unambiguous_inputs: bool,
    needs_ocr: bool,
    inputs_on_ocr: bool = False,
) -> tuple[Color | None, Reason | None]:
    if not read:
        return None, None
    failing = [c for c in checks if not c.passed and c.check not in WARN_ONLY]
    warned = any(not c.passed and c.check in WARN_ONLY for c in checks)
    if failing:
        if inputs_on_ocr:
            return Color.red, Reason.may_be_misread
        if unambiguous_inputs and not needs_ocr:
            return Color.red, Reason.document_does_not_add_up
        return Color.red, Reason.readings_disagree
    if conflict:
        return Color.red, Reason.readings_disagree
    if settled:
        return Color.yellow, Reason.likely
    if confirming and not needs_ocr and not warned:
        return Color.green, Reason.confirmed
    return Color.yellow, Reason.likely
