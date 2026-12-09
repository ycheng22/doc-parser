"""Compare one value with the truth."""

import string
from collections import Counter
from enum import StrEnum

from docparser.contracts.base import Model
from docparser.contracts.result import RunResult
from docparser.contracts.truth import Truth
from docparser.contracts.values import FieldType, Value
from docparser.registry.model import DocSchema, FieldSpec


class Outcome(StrEnum):
    correct = "correct"
    correct_absent = "correct_absent"
    wrong = "wrong"
    missed = "missed"
    invented = "invented"


class TableScore(Model):
    expected: int
    predicted: int
    matched: int
    exact: bool


class FieldScore(Model):
    field: str
    outcome: Outcome
    table: TableScore | None = None


def _canonical(field_type: FieldType, value: str | None) -> str | None:
    if value is None or field_type is not FieldType.text:
        return value
    return " ".join(value.split()).strip(string.punctuation + " ").casefold()


def _absent(value: Value) -> bool:
    return value is None or value == [] or value == "UNKNOWN"


def _compare_rows(spec: FieldSpec, truth: list[dict], predicted: list[dict]) -> TableScore:
    """Rows are a multiset: order is ignored, repeats count."""

    def keys(rows: list[dict]) -> Counter:
        return Counter(tuple(_canonical(c.type, row.get(c.name)) for c in spec.columns) for row in rows)

    matched = sum((keys(truth) & keys(predicted)).values())
    exact = matched == len(truth) == len(predicted)
    return TableScore(expected=len(truth), predicted=len(predicted), matched=matched, exact=exact)


def compare_field(spec: FieldSpec, truth: Value, predicted: Value) -> FieldScore:
    table = None
    if spec.type is FieldType.table and isinstance(truth, list):
        table = _compare_rows(spec, truth, predicted if isinstance(predicted, list) else [])
    if _absent(truth):
        outcome = Outcome.correct_absent if _absent(predicted) else Outcome.invented
    elif _absent(predicted):
        outcome = Outcome.missed
    elif table:
        outcome = Outcome.correct if table.exact else Outcome.wrong
    else:
        same = _canonical(spec.type, truth) == _canonical(spec.type, predicted)
        outcome = Outcome.correct if same else Outcome.wrong
    return FieldScore(field=spec.name, outcome=outcome, table=table)


def score_run(schema: DocSchema, truth: Truth, run: RunResult) -> list[FieldScore]:
    """An errored run scores every present field as missed, and earns nothing for absent ones. A field the truth
    leaves out (not labelled by a real document's source) is not scored."""
    scores = []
    for spec in schema.fields:
        if spec.name not in truth.fields:
            continue
        want = truth.fields[spec.name].value
        found = run.fields.get(spec.name)
        score = compare_field(spec, want, found.value if found and not run.error else None)
        if run.error and score.outcome is Outcome.correct_absent:
            score.outcome = Outcome.missed
        scores.append(score)
    return scores
