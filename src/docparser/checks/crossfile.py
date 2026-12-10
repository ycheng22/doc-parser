"""Cross-file checks (spec 6.8): the files of one household checked against each other.

- pay_to_deposit: a pay stub's net pay is deposited into the bank account (a credit of the same amount) within
  DEPOSIT_DAYS days after its pay date.
- receipt_to_charge: a receipt's total is charged to the bank account (a debit of the same amount) within
  CHARGE_DAYS days after its date.

A link is tried only when every day of its window lies inside the period of a bank statement given; otherwise the
deposit or charge may sit in a statement that was not given. Rows are matched one-to-one: sources in date order, each
taking the earliest unused row that fits, so two equal pay stubs never share one deposit.

A match adds a passing CheckResult to both sides and never raises a colour. No match turns the source value red
(files_disagree, unless it is red already), with a failing CheckResult and a checks step; its measured rate is
cleared, since that evidence pattern was not measured with a disagreeing file (its `pattern` stays as computed).
Runs with an error, and values or tables not read, are skipped. Details carry amounts and dates only.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal, NamedTuple

from docparser.contracts.base import Model
from docparser.contracts.result import CheckResult, Color, FieldResult, PathStep, Reason, RunResult, Step
from docparser.contracts.values import Value

DEPOSIT_DAYS = 1  # generator/bank_statement.py: the deposit posts on the pay date or the day after
CHARGE_DAYS = 2  # generator/bank_statement.py: a charge posts on the receipt's date or up to two days later

Check = Literal["pay_to_deposit", "receipt_to_charge"]


class Link(NamedTuple):
    """What a cross-file check ties: a source document type's amount and date fields to a bank row of that amount
    (times `sign`: +1 a credit, -1 a debit) within `days` days after the date; `word` names the bank row."""

    kind: str
    amount_field: str
    date_field: str
    days: int
    sign: int
    word: str


LINKS: dict[Check, Link] = {
    "pay_to_deposit": Link("pay_stub", "net_pay", "pay_date", DEPOSIT_DAYS, 1, "deposit"),
    "receipt_to_charge": Link("receipt", "total", "date", CHARGE_DAYS, -1, "charge"),
}
BANK = "bank_statement"
TABLE = "transactions"


class CrossFileResult(Model):
    check: Check
    passed: bool
    source: tuple[str, str]  # (document id, field) on the pay stub or receipt
    target: tuple[str, int] | None  # (bank document id, transaction row index) matched, None if unmatched
    detail: str  # amounts and dates only, never descriptions


@dataclass(frozen=True)
class Source:
    document: str
    amount: Decimal
    day: date


@dataclass(frozen=True)
class Row:
    document: str
    index: int
    day: date
    amount: Decimal


@dataclass
class Statement:
    document: str
    start: date
    end: date
    rows: list[Row] = field(default_factory=list)


def _day(value: Value) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _amount(value: Value) -> Decimal | None:
    try:
        return Decimal(value) if isinstance(value, str) else None
    except InvalidOperation:
        return None


def statement_of(document: str, values: dict[str, Value]) -> Statement | None:
    """A bank statement's period and dated, signed rows; None when its period or its rows were not read."""
    start, end, table = _day(values.get("period_start")), _day(values.get("period_end")), values.get(TABLE)
    if start is None or end is None or end < start or not isinstance(table, list) or not table:
        return None
    rows = [
        Row(document, n, day, amount)
        for n, row in enumerate(table)
        if isinstance(row, dict)
        and (day := _day(row.get("date"))) is not None
        and (amount := _amount(row.get("amount"))) is not None
    ]
    return Statement(document, start, end, rows)


def source_of(document: str, check: Check, values: dict[str, Value]) -> Source | None:
    link = LINKS[check]
    amount, day = _amount(values.get(link.amount_field)), _day(values.get(link.date_field))
    return Source(document, amount, day) if amount is not None and day is not None else None


def _plural(days: int) -> str:
    return f"{days} day" if days == 1 else f"{days} days"


def match(
    check: Check, sources: list[Source], statements: list[Statement]
) -> list[tuple[Source, Row | None, str]]:
    """Every link tried, in date order: (source, the row it took or None, detail)."""
    link = LINKS[check]
    days, sign, word = link.days, link.sign, link.word
    used: set[tuple[str, int]] = set()
    rows = sorted((r for s in statements for r in s.rows), key=lambda r: (r.day, r.document, r.index))
    tried = []
    for source in sorted(sources, key=lambda s: (s.day, s.document)):
        last = source.day + timedelta(days=days)
        window = [source.day + timedelta(days=n) for n in range(days + 1)]
        if not all(any(s.start <= d <= s.end for s in statements) for d in window):
            continue  # part of the window lies outside every statement given
        found = next(
            (
                r
                for r in rows
                if source.day <= r.day <= last
                and r.amount == sign * source.amount
                and (r.document, r.index) not in used
            ),
            None,
        )
        periods = " and ".join(
            f"{s.start.isoformat()} to {s.end.isoformat()}"
            for s in sorted(statements, key=lambda s: s.start)
            if s.start <= last and source.day <= s.end
        )
        if found is None:
            detail = (
                f"no {word} of {source.amount:,.2f} within {_plural(days)} of {source.day.isoformat()} "
                f"in statement {periods}"
            )
        else:
            used.add((found.document, found.index))
            detail = (
                f"{word} of {source.amount:,.2f} on {found.day.isoformat()} (row {found.index}) for "
                f"{source.day.isoformat()}, statement {periods}"
            )
        tried.append((source, found, detail))
    return tried


def _usable(run: RunResult) -> bool:
    return run.error is None and bool(run.fields)


def _values(run: RunResult) -> dict[str, Value]:
    return {name: f.value for name, f in run.fields.items()}


def links(results: list[RunResult]) -> list[CrossFileResult]:
    """The cross-file checks over these results, as if they were one household's files."""
    statements = [
        s
        for run in results
        if _usable(run) and run.document_type == BANK
        if (s := statement_of(run.document_id, _values(run))) is not None
    ]
    found: list[CrossFileResult] = []
    for check, link in LINKS.items():
        sources = [
            s
            for run in results
            if _usable(run) and run.document_type == link.kind
            if (s := source_of(run.document_id, check, _values(run))) is not None
        ]
        for source, row, detail in match(check, sources, statements):
            found.append(
                CrossFileResult(
                    check=check,
                    passed=row is not None,
                    source=(source.document, link.amount_field),
                    target=(row.document, row.index) if row is not None else None,
                    detail=detail,
                )
            )
    return found


def _checked(result: FieldResult, link: CrossFileResult, name: str) -> FieldResult:
    check = CheckResult(check=link.check, passed=link.passed, detail=link.detail, fields=[name])
    if link.passed:
        return result.model_copy(update={"checks": [*result.checks, check]})
    step = PathStep(step=Step.checks, status="failed", detail=f"{link.check} failed: {link.detail}")
    tail = len(result.path)
    while tail and result.path[tail - 1].step is Step.cap:  # cap stays last
        tail -= 1
    return result.model_copy(
        update={
            "color": Color.red,
            "reason": result.reason if result.color is Color.red else Reason.files_disagree,
            "confidence": None,  # ruling C: a cross-file red is not a measured pattern
            "checks": [*result.checks, check],
            "path": [*result.path[:tail], step, *result.path[tail:]],
        }
    )


def apply(results: list[RunResult], found: list[CrossFileResult]) -> list[RunResult]:
    """The results with each link's CheckResult added (and a red on each unmatched source), in the same order."""
    changes: dict[tuple[str, str], list[CrossFileResult]] = {}
    for link in found:
        changes.setdefault(link.source, []).append(link)
        if link.target is not None:
            changes.setdefault((link.target[0], TABLE), []).append(link)
    out = []
    for run in results:
        touched = {k[1]: v for k, v in changes.items() if k[0] == run.document_id} if _usable(run) else {}
        if not touched:
            out.append(run)
            continue
        fields = dict(run.fields)
        for name, its in touched.items():
            for link in its:
                fields[name] = _checked(fields[name], link, name)
        out.append(run.model_copy(update={"fields": fields}))
    return out


def cross_file(results: list[RunResult]) -> tuple[list[CrossFileResult], list[RunResult]]:
    """Run the cross-file checks over one household's results (after rates) and apply them."""
    found = links(results)
    return found, apply(results, found)
