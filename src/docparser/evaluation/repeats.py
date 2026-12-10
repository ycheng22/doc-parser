"""What asking again shows: accuracy per repeat, answers that change, and wrong answers arithmetic would catch."""

from collections import Counter, defaultdict

from docparser.checks.library import run_checks
from docparser.contracts.result import RunResult
from docparser.contracts.truth import Truth
from docparser.contracts.values import FieldType, Value
from docparser.evaluation.compare import FieldScore, Outcome, _canonical
from docparser.registry.model import DocSchema

Row = tuple[Truth, RunResult, list[FieldScore]]
GOOD = (Outcome.correct, Outcome.correct_absent)


def sample_of(run: RunResult) -> int:
    return int(run.run_id.rsplit("-s", 1)[1]) if "-s" in run.run_id else 0


def _accuracy(rows: list[Row]) -> float:
    scores = [s for _, _, scores in rows for s in scores]
    return sum(s.outcome in GOOD for s in scores) / len(scores) if scores else 0.0


def _key(field_type: FieldType, value: Value) -> object:
    if isinstance(value, list):
        return tuple(
            sorted(tuple(sorted((k, _canonical(FieldType.text, v)) for k, v in row.items())) for row in value)
        )
    return _canonical(field_type, value)


def _zero_if_absent(schema: DocSchema) -> frozenset[str]:
    """Scalar parts of a sum, such as tip and tax: absent counts as zero."""
    return frozenset(p for c in schema.checks for p in c.args.get("zero_if_absent", []))


def repeat_sections(rows: list[Row], schemas: dict[str, DocSchema], repeats: int) -> dict[str, list[str]]:
    by_sample: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        by_sample[sample_of(row[1])].append(row)
    accuracies = [_accuracy(by_sample[k]) for k in sorted(by_sample)]
    sections = {
        "Repeats": [f"- repeat {k + 1}: {a:.2%}" for k, a in enumerate(accuracies)]
        + [
            f"- mean {sum(accuracies) / len(accuracies):.2%}, lowest {min(accuracies):.2%}, highest {max(accuracies):.2%}"
        ]
    }
    if repeats > 1:
        answers: dict[tuple[str, str], list[tuple[object, bool]]] = defaultdict(list)
        for truth, run, scores in rows:
            schema = schemas[f"{truth.document_type}.v1"]
            for score in scores:
                spec = schema.field(score.field)
                found = run.fields.get(score.field)
                value = found.value if found and not run.error else None
                answers[truth.file, f"{truth.document_type}.{score.field}"].append(
                    (_key(spec.type, value), score.outcome in GOOD)
                )
        changed = {k: v for k, v in answers.items() if len({value for value, _ in v}) > 1}
        right_once = sum(any(ok for _, ok in v) for v in changed.values())
        by_field = Counter(field for _, field in changed)
        sections["Consistency"] = [
            f"- fields asked {repeats} times: {len(answers)}",
            f"- answer changed between repeats: {len(changed)} ({len(changed) / len(answers):.2%})",
            f"- of those, right at least once: {right_once}",
            "",
            "| Field | Changed |",
            "|---|---|",
            *[f"| {field} | {count} |" for field, count in by_field.most_common()],
        ]
    wrong = caught = 0
    per_field: Counter = Counter()
    per_field_caught: Counter = Counter()
    for truth, run, scores in rows:
        if run.error:
            continue
        schema = schemas[f"{truth.document_type}.v1"]
        values = {name: result.value for name, result in run.fields.items()}
        failing = {
            f
            for r in run_checks(schema, values, _zero_if_absent(schema))
            if not r.passed and not r.warn
            for f in r.fields
        }
        for s in scores:
            if s.outcome in (Outcome.wrong, Outcome.invented):
                wrong += 1
                per_field[f"{truth.document_type}.{s.field}"] += 1
                if s.field in failing:
                    caught += 1
                    per_field_caught[f"{truth.document_type}.{s.field}"] += 1
    sections["Would arithmetic reveal the wrong answers?"] = [
        f"- wrong or invented answers: {wrong}; inside a check that fails on the same answers: {caught}",
        "",
        "| Field | Wrong | Revealed by arithmetic |",
        "|---|---|---|",
        *[f"| {f} | {n} | {per_field_caught[f]} |" for f, n in per_field.most_common()],
    ]
    return sections
