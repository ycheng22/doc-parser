"""The checks a schema may name, in exact decimal arithmetic.

A reference is a field name ("gross_pay") or a table column ("earnings.amount", every row). A check whose
inputs are not all known is not run, except that a part named in `zero_if_absent` counts as zero.
"""

import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from docparser.contracts.result import CheckResult
from docparser.contracts.values import Value
from docparser.registry.model import CheckSpec, DocSchema

Values = dict[str, Value]


class _Missing(Exception):
    pass


def _numbers(reference: str, values: Values, zero_if_absent: frozenset[str]) -> list[Decimal]:
    field, _, column = reference.partition(".")
    value = values.get(field)
    if value is None or value == []:
        if field in zero_if_absent:
            return [Decimal(0)]
        raise _Missing(field)
    try:
        if column:
            if not isinstance(value, list) or any(row.get(column) is None for row in value):
                raise _Missing(reference)
            return [Decimal(row[column]) for row in value]
        if not isinstance(value, str):
            raise _Missing(field)
        return [Decimal(value)]
    except InvalidOperation as error:
        raise _Missing(reference) from error


def _one(reference: str, values: Values, zero: frozenset[str]) -> Decimal:
    numbers = _numbers(reference, values, zero)
    if len(numbers) != 1:
        raise _Missing(reference)
    return numbers[0]


def _names(arguments: dict[str, str | list[str]]) -> list[str]:
    references = [r for value in arguments.values() for r in ([value] if isinstance(value, str) else value)]
    return list(dict.fromkeys(r.partition(".")[0] for r in references))


def _sum_equals(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    parts = sum((n for ref in a["parts"] for n in _numbers(ref, v, z)), Decimal(0))
    total = _one(a["total"], v, z)
    return parts == total, f"parts add up to {parts}, total is {total}"


def _difference_equals(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    start, subtract, result = (_one(a[k], v, z) for k in ("from", "subtract", "result"))
    return start - subtract == result, f"{start} - {subtract} = {start - subtract}, printed {result}"


def _balance_equals(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    opening, closing = _one(a["opening"], v, z), _one(a["closing"], v, z)
    changes = sum(_numbers(a["changes"], v, z), Decimal(0))
    return opening + changes == closing, f"{opening} + {changes} = {opening + changes}, printed {closing}"


def _totals_balance(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    opening, money_in, money_out, closing = (_one(a[k], v, z) for k in ("opening", "in", "out", "closing"))
    result = opening + money_in - abs(money_out)
    return result == closing, f"{opening} + {money_in} - {abs(money_out)} = {result}, printed {closing}"


def _date_order(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    dates = []
    for reference in a["dates"]:
        value = v.get(reference)
        if not isinstance(value, str):
            raise _Missing(reference)
        dates.append(value)
    return dates == sorted(dates), " <= ".join(dates)


def _date(reference: str, values: Values) -> date:
    value = values.get(reference)
    if not isinstance(value, str):
        raise _Missing(reference)
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise _Missing(reference) from error


def _cents(number: Decimal) -> Decimal:
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _amortization(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    principal, apr, payment = (_one(a[k], v, z) for k in ("principal", "rate", "payment"))
    months = _one(a["months"], v, z)
    if months <= 0 or months != months.to_integral_value():
        raise _Missing(a["months"])
    with localcontext() as context:
        context.prec = 28
        monthly = apr / 1200
        expected = _cents(
            principal / months if monthly == 0 else principal * monthly / (1 - (1 + monthly) ** -int(months))
        )
    return abs(expected - payment) <= Decimal("0.01"), f"payment should be {expected}, printed {payment}"


class _NotChecked(Exception):
    """The inputs are read but the check cannot judge them: its result warns (CheckResult.warn), with this note."""


ABOVE_WAGE_BASE = "above wage base, not checked"


def _rate_of(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    """part is rate% of base, within a cent or a tenth of a percent of the part, whichever is more: a year's
    withholding is the sum of each paycheck's rounded amount. When the base exceeds `skip_above` (Medicare wages over
    200,000 add a 0.9% tax the rate leaves out) the check warns "above wage base, not checked" instead of passing
    or failing, so a base misread over the limit is not skipped silently: its fields stay at most yellow. A pass only inside that tolerance is not exact
    (`_rate_of_exact`): it is never red, and it confirms nothing."""
    base, part = _one(a["base"], v, z), _one(a["part"], v, z)
    if "skip_above" in a and base > Decimal(a["skip_above"]):
        raise _NotChecked(f"{ABOVE_WAGE_BASE}: {base} is over {a['skip_above']}")
    rate = Decimal(a["rate"])
    exact = base * rate / 100
    tolerance = max(Decimal("0.01"), abs(exact) * Decimal("0.001"))
    return abs(
        part - exact
    ) <= tolerance, f"{rate}% of {base} is {_cents(exact)} (within {_cents(tolerance)}), printed {part}"


def _rate_of_exact(a: dict, v: Values, z: frozenset[str]) -> bool:
    """part is within a cent of rate% of base, rounded to cents."""
    base, part = _one(a["base"], v, z), _one(a["part"], v, z)
    return abs(part - _cents(base * Decimal(a["rate"]) / 100)) <= Decimal("0.01")


def _date_offset(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    start, target = _date(a["from"], v), _date(a["to"], v)
    days = _one(a["days"], v, z)
    if days != days.to_integral_value():
        raise _Missing(a["days"])
    expected = start + timedelta(days=int(days))
    return expected == target, f"{start} + {days} days = {expected}, printed {target}"


def _dates_within(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    field, _, column = a["dates"].partition(".")
    rows = v.get(field)
    if not column or not isinstance(rows, list) or not rows or any(row.get(column) is None for row in rows):
        raise _Missing(a["dates"])
    start, end = _date(a["start"], v), _date(a["end"], v)
    try:
        dates = [date.fromisoformat(row[column]) for row in rows]
    except (ValueError, TypeError) as error:
        raise _Missing(a["dates"]) from error
    outside = [d for d in dates if not start <= d <= end]
    return not outside, f"{len(outside)} of {len(dates)} dates fall outside {start} to {end}"


def _no_duplicates(a: dict, v: Values, z: frozenset[str]) -> tuple[bool, str]:
    rows = v.get(a["rows"])
    if not isinstance(rows, list) or not rows:
        raise _Missing(a["rows"])
    keys = [tuple(sorted(row.items())) for row in rows]
    same: dict[tuple, list[int]] = {}
    for number, key in enumerate(keys, 1):
        same.setdefault(key, []).append(number)
    groups = [numbers for numbers in same.values() if len(numbers) > 1]
    if not groups:
        return True, f"no repeated rows among {len(keys)}"

    def shown(numbers: list[int]) -> str:
        return "rows " + ", ".join(map(str, numbers[:-1])) + f" and {numbers[-1]}"

    return False, "possible duplicate rows: " + "; ".join(map(shown, groups))


CHECKS: dict[str, Callable[[dict, Values, frozenset[str]], tuple[bool, str]]] = {
    "sum_equals": _sum_equals,
    "difference_equals": _difference_equals,
    "balance_equals": _balance_equals,
    "totals_balance": _totals_balance,
    "date_order": _date_order,
    "amortization": _amortization,
    "rate_of": _rate_of,
    "date_offset": _date_offset,
    "dates_within": _dates_within,
    "no_duplicates": _no_duplicates,
}
# checks whose pass may be tolerant: whether a pass is also exact, so that it may confirm a value (green)
EXACT: dict[str, Callable[[dict, Values, frozenset[str]], bool]] = {"rate_of": _rate_of_exact}


def run_check(
    check: CheckSpec, values: Values, zero_if_absent: frozenset[str] = frozenset()
) -> CheckResult | None:
    """None when the check is not implemented yet or an input is unknown. A check that cannot judge inputs it has
    (rate_of above skip_above) gives a result that warns (`warn`), not None."""
    run = CHECKS.get(check.use)
    if run is None:
        return None
    try:
        arguments = {**check.args, **check.constants}
        passed, detail = run(arguments, values, zero_if_absent)
        exact = passed and (check.use not in EXACT or EXACT[check.use](arguments, values, zero_if_absent))
    except _NotChecked as note:
        return CheckResult(
            check=check.use, passed=False, detail=str(note), fields=_names(check.args), exact=False, warn=True
        )
    except (_Missing, ArithmeticError):  # a value too large or odd to compute with (decimal or date overflow)
        return None
    return CheckResult(check=check.use, passed=passed, detail=detail, fields=_names(check.args), exact=exact)


def run_checks(
    schema: DocSchema, values: Values, zero_if_absent: frozenset[str] = frozenset()
) -> list[CheckResult]:
    found = (run_check(check, values, zero_if_absent) for check in schema.checks)
    return [result for result in found if result is not None]


def absent_parts(schema: DocSchema, values: Values, document_text: str) -> frozenset[str]:
    """Optional parts of a sum (tip, tax) that may count as zero: unread, and no label of theirs appears anywhere in
    the document, hidden text included."""
    text = " ".join(document_text.lower().split())
    found = set()
    for check in schema.checks:
        if check.use != "sum_equals":
            continue
        for part in check.args.get("zero_if_absent", []):
            if values.get(part) is not None:
                continue
            names = [label.lower() for label in schema.field(part).labels] + [part.replace("_", " ")]
            if not any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) for name in names):
                found.add(part)
    return frozenset(found)
