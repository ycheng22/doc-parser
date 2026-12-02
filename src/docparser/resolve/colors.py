"""Interim colour, before calibration (spec 6.9). No percentages yet, and no grey: an engine without AI missing a
value does not prove the document lacks it.

- green: a passing sum, difference or balance covers the value, its inputs' readings agree, and no other candidate
  disagrees (an order check such as date_order cannot confirm a value)
- yellow: one unambiguous reading, nothing contradicts it (or checks chose it among readings that disagreed)
- red, readings_disagree: candidates differ and checks do not settle it
- red, document_does_not_add_up: one unambiguous reading per input on native text, and the check fails
- no colour: not read
A document with any page that needs OCR never gets green from a check: an input may be on that page.
"""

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
) -> tuple[Color | None, Reason | None]:
    if not read:
        return None, None
    failing = [c for c in checks if not c.passed]
    if failing:
        if unambiguous_inputs and not needs_ocr:
            return Color.red, Reason.document_does_not_add_up
        return Color.red, Reason.readings_disagree
    if conflict:
        return Color.red, Reason.readings_disagree
    if settled:
        return Color.yellow, Reason.likely
    if confirming and not needs_ocr:
        return Color.green, Reason.confirmed
    return Color.yellow, Reason.likely
