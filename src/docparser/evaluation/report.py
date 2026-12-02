"""Turn scores into report.md and report.json."""

import json
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path

from docparser.contracts.result import RunResult
from docparser.contracts.truth import Truth
from docparser.evaluation.compare import FieldScore, Outcome

Row = tuple[Truth, RunResult, list[FieldScore]]
GOOD = (Outcome.correct, Outcome.correct_absent)


def _summary(scores: list[FieldScore]) -> dict:
    counts = Counter(s.outcome for s in scores)
    tables = [s.table for s in scores if s.table]
    matched = sum(t.matched for t in tables)
    expected, predicted = sum(t.expected for t in tables), sum(t.predicted for t in tables)
    return {
        "fields": len(scores),
        "accuracy": sum(counts[o] for o in GOOD) / len(scores) if scores else None,
        **{o.value: counts[o] for o in Outcome},
        "row_precision": matched / predicted if predicted else None,
        "row_recall": matched / expected if expected else None,
    }


def _percent(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def _table(title: str, groups: dict[str, dict]) -> list[str]:
    lines = [
        f"## {title}",
        "",
        "| | Fields | Accuracy | Correct | Correct absent | Wrong | Missed | Invented | Row precision | Row recall |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, s in groups.items():
        lines.append(
            f"| {name} | {s['fields']} | {_percent(s['accuracy'])} | {s['correct']} | {s['correct_absent']} "
            f"| {s['wrong']} | {s['missed']} | {s['invented']} "
            f"| {_percent(s['row_precision'])} | {_percent(s['row_recall'])} |"
        )
    return [*lines, ""]


def _group(rows: list[Row], key: Callable[[Truth], str]) -> dict[str, dict]:
    grouped: dict[str, list[FieldScore]] = defaultdict(list)
    for truth, _, scores in rows:
        grouped[key(truth)] += scores
    return {name: _summary(scores) for name, scores in sorted(grouped.items())}


def build_report(rows: list[Row], header: dict[str, str]) -> dict:
    every = [s for _, _, scores in rows for s in scores]
    by_field: dict[str, list[FieldScore]] = defaultdict(list)
    for truth, _, scores in rows:
        for score in scores:
            by_field[f"{truth.document_type}.{score.field}"].append(score)
    documents, pages = len(rows), sum(t.pages for t, _, _ in rows)
    cost = sum(r.cost_usd for _, r, _ in rows)
    timed = [r.ms for _, r, _ in rows if r.ms]  # replayed runs have no time
    errors = Counter(r.error for _, r, _ in rows if r.error)
    return {
        "header": {
            **header,
            "documents": str(documents),
            "pages": str(pages),
            "cost_usd": f"{cost:.4f}",
            "cost_per_document_usd": f"{cost / documents:.5f}" if documents else "0",
            "cost_per_page_usd": f"{cost / pages:.5f}" if pages else "0",
            "average_seconds": f"{sum(timed) / len(timed) / 1000:.1f}" if timed else "not timed (replayed)",
            "errors": ", ".join(f"{k}: {v}" for k, v in errors.items()) or "none",
        },
        "overall": {"all": _summary(every)},
        "by_type": _group(rows, lambda t: t.document_type),
        "by_format": _group(rows, lambda t: f"{t.document_type} / {t.format}"),
        "by_layout": _group(rows, lambda t: f"{t.document_type} / {t.layout}"),
        "by_planted": _group(rows, lambda t: ", ".join(t.planted) or "no planted problem"),
        "by_field": {name: _summary(scores) for name, scores in sorted(by_field.items())},
    }


def write_report(
    rows: list[Row],
    out: Path,
    header: dict[str, str] | None = None,
    sections: dict[str, list[str]] | None = None,
) -> Path:
    """sections: extra markdown sections, placed after the overall table and kept in report.json."""
    report = build_report(rows, header or {})
    report["sections"] = sections or {}
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Evaluation report", ""]
    lines += [f"- {name.replace('_', ' ')}: {value}" for name, value in report["header"].items()]
    lines.append("")
    for title, key in [
        ("Overall", "overall"),
        ("By document type", "by_type"),
        ("By format", "by_format"),
        ("By layout", "by_layout"),
        ("By planted problem", "by_planted"),
        ("By field", "by_field"),
    ]:
        lines += _table(title, report[key])
        if key == "overall":
            for name, body in report["sections"].items():
                lines += [f"## {name}", "", *body, ""]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    results = [r.model_dump_json() for _, r, _ in rows]
    (out / "results.jsonl").write_text("\n".join(results) + "\n", encoding="utf-8")
    return out / "report.md"
