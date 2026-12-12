"""What each check in the library needs: its arguments, what each argument must name, and its constants.

Schema validation uses this table, so a check that would fail at run time for a missing argument, a missing constant
or a reference of the wrong kind is refused when the schema is read (a registry file) or dropped (an AI draft).

Argument kinds:
- number: one field of a numeric type (money, number, percent)
- numbers: a list of numeric fields or numeric table columns ("lines.amount"), at least one
- numeric: one numeric field or numeric table column
- date: one date field
- dates: a list of date fields, at least two
- date_column: one date column of a table ("transactions.date")
- table: one table field
- parts: a list of numeric fields that are also among the check's `parts` (sum_equals' zero_if_absent)
"""

NUMERIC = {"money", "number", "percent"}

REQUIRED: dict[str, dict[str, str]] = {
    "sum_equals": {"parts": "numbers", "total": "number"},
    "difference_equals": {"from": "number", "subtract": "number", "result": "number"},
    "balance_equals": {"opening": "number", "changes": "numeric", "closing": "number"},
    "totals_balance": {"opening": "number", "in": "number", "out": "number", "closing": "number"},
    "date_order": {"dates": "dates"},
    "amortization": {"principal": "number", "rate": "number", "months": "number", "payment": "number"},
    "rate_of": {"base": "number", "part": "number"},
    "date_offset": {"from": "date", "days": "number", "to": "date"},
    "dates_within": {"dates": "date_column", "start": "date", "end": "date"},
    "no_duplicates": {"rows": "table"},
}
OPTIONAL: dict[str, dict[str, str]] = {"sum_equals": {"zero_if_absent": "parts"}}
CONSTANTS: dict[str, set[str]] = {"rate_of": {"rate"}}
# constants a schema may add; left out of the AI draft's request, which offers CONSTANTS only
OPTIONAL_CONSTANTS: dict[str, set[str]] = {"rate_of": {"skip_above"}}  # warns, unchecked, above it
# a failing warn-only check keeps its fields at most yellow and never makes them red; it never confirms or chooses
WARN_ONLY = {"no_duplicates"}
# checks that tie a value to others; only these confirm one (an order check such as date_order cannot)
EQUALITIES = {
    "sum_equals",
    "difference_equals",
    "balance_equals",
    "totals_balance",
    "amortization",
    "rate_of",
    "date_offset",
}
LISTS = {"numbers", "dates", "parts"}
SHOWN = {
    "number": "numeric field",
    "numbers": "numeric field or column",
    "numeric": "numeric field or column",
    "date": "date field",
    "dates": "date field",
    "date_column": "date column of a table",
    "table": "table",
    "parts": "numeric field",
}


def _fits(kind: str, reference: str, types: dict[str, str]) -> bool:
    column = "." in reference
    found = types.get(reference)
    if kind == "number":
        return not column and found in NUMERIC
    if kind in ("numbers", "numeric"):
        return found in NUMERIC
    if kind in ("date", "dates"):
        return not column and found == "date"
    if kind == "date_column":
        return column and found == "date"
    if kind == "table":
        return not column and found == "table"
    if kind == "parts":
        return not column and found in NUMERIC
    return False


def problems(use: str, args: dict, constants: dict, types: dict[str, str]) -> list[str]:
    """Why this check cannot run on a schema whose references have these types ({"field": "money",
    "table.column": "date", "table": "table"}); empty when it can."""
    if use not in REQUIRED:
        return [f"unknown check '{use}'"]
    wanted = REQUIRED[use] | OPTIONAL.get(use, {})
    found = [f"check '{use}' needs argument '{a}'" for a in REQUIRED[use] if a not in args]
    found += [f"check '{use}' has no argument '{a}'" for a in args if a not in wanted]
    found += [
        f"check '{use}' needs constant '{c}'" for c in sorted(CONSTANTS.get(use, set())) if c not in constants
    ]
    allowed = CONSTANTS.get(use, set()) | OPTIONAL_CONSTANTS.get(use, set())
    found += [f"check '{use}' has no constant '{c}'" for c in constants if c not in allowed]
    for name, value in args.items():
        kind = wanted.get(name)
        if kind is None:
            continue
        if (kind in LISTS) != isinstance(value, list):
            found.append(
                f"check '{use}': argument '{name}' should be {'a list' if kind in LISTS else 'one name'}"
            )
            continue
        references = value if isinstance(value, list) else [value]
        if not references or (kind == "dates" and len(references) < 2):
            found.append(f"check '{use}': argument '{name}' names too few fields")
        for reference in references:
            if reference not in types:
                found.append(f"check '{use}' names unknown field '{reference}'")
            elif not _fits(kind, reference, types):
                found.append(f"check '{use}': '{reference}' ({types[reference]}) is not a {SHOWN[kind]}")
        if kind == "parts":
            parts = args.get("parts")
            if isinstance(parts, list) and any(r not in parts for r in references):
                found.append(f"check '{use}': zero_if_absent names a field that is not a part")
    return found


def warns(check) -> bool:
    """A CheckResult that warns rather than fails: a failing warn-only check (WARN_ONLY), or a check that could not
    judge its inputs (`warn`, such as rate_of above its skip_above). It holds its fields at most yellow, never makes
    them red, and never confirms or chooses a value."""
    return not check.passed and (check.check in WARN_ONLY or check.warn)


def fails(check) -> bool:
    """A CheckResult that fails: not passed, and not a warning."""
    return not check.passed and not warns(check)
