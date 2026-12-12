"""Compare two models on the same documents: one `docparser evaluate` folder per model and corpus.

uv run python scripts/compare_models.py --model gpt-6-luna runs/a-generated runs/a-hard --model gemini-4-hydrogen \
    runs/b-generated runs/b-hard [--only-files-dir config/gemini-sample] [--out docs/results/model-comparison.md]

Each corpus is scored on the documents both runs hold (with --only-files-dir, also only those listed in
<dir>/<corpus>.txt). Per model and corpus: fields, accuracy (right of all truth fields), coverage (read of all),
precision (right of read), wrong values (read but wrong), AI failures (a call that failed or was refused), AI calls
and cost per document, and the fields whose value only an AI engine gave (no code reading agreed), with the share of them right (time is left out: replayed answers take no time). Colours are left out: rates are measured per model, so a model
without its own calibration shows no green.
"""

import argparse
import re
from decimal import Decimal
from pathlib import Path

from docparser.contracts.result import RunResult
from docparser.evaluation.compare import Outcome, score_run
from docparser.generator.corpus import read_manifest
from docparser.registry.loader import load_registry

RIGHT = {Outcome.correct, Outcome.correct_absent}
AI = {"column_map", "text_ai", "vision_ai"}


def by_ai(f) -> bool:
    """Only an AI engine gave the chosen value: no code reading (native, rules) of it, so the model decided it."""
    giving = [c for c in f.candidates if not c.rejected_reason and c.value == f.value]
    return bool(giving) and all(str(c.engine) in AI for c in giving)


def corpus_of(folder: Path) -> Path:
    report = (folder / "report.md").read_text(encoding="utf-8")
    return Path(re.search(r"^- corpus: (.+)$", report, re.M)[1].strip())


def load(folder: Path) -> dict[str, RunResult]:
    lines = (folder / "results.jsonl").read_text(encoding="utf-8").splitlines()
    return {(r := RunResult.model_validate_json(line)).document_id: r for line in lines}


def measure(runs: dict[str, RunResult], truths, registry) -> dict[str, float]:
    fields = right = read = right_read = ai_read = ai_right = failures = calls = 0
    cost = Decimal(0)
    for truth in truths:
        run = runs[truth.document_id]
        calls += sum(run.ai_calls.values())
        cost += sum(run.ai_cost_usd.values(), Decimal(0))
        for s in score_run(registry[f"{truth.document_type}.v1"], truth, run):
            f = run.fields.get(s.field)
            fields += 1
            right += s.outcome in RIGHT
            was_read = f is not None and f.value is not None
            read += was_read
            right_read += was_read and s.outcome in RIGHT
            if was_read and by_ai(f):
                ai_read += 1
                ai_right += s.outcome in RIGHT
            failures += bool(f and any(p.detail and "call failed" in p.detail for p in f.path))
    n = len(truths)
    return {
        "documents": n,
        "fields": fields,
        "accuracy": right / fields,
        "coverage": read / fields,
        "precision": right_read / read if read else 0.0,
        "wrong": read - right_read,
        "failures": failures,
        "ai_read": ai_read,
        "ai_accuracy": ai_right / ai_read if ai_read else 0.0,
        "calls": calls / n,
        "cost": float(cost) / n,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", nargs="+", required=True, metavar=("NAME", "RUN"))
    parser.add_argument("--only-files-dir", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    registry = load_registry()
    by_model = {group[0]: [Path(p) for p in group[1:]] for group in args.model}
    corpora: dict[str, dict[str, Path]] = {}
    for model, folders in by_model.items():
        for folder in folders:
            corpora.setdefault(corpus_of(folder).name, {})[model] = folder
    rows = [
        "| Corpus | Model | Docs | Fields | Accuracy | Coverage | Precision | Wrong | AI failures | AI calls/doc "
        "| Cost/doc | AI-only fields | AI-only right |",
        "|" + "---|" * 13,
    ]
    for corpus, folders in sorted(corpora.items()):
        runs = {m: load(f) for m, f in folders.items()}
        shared = set.intersection(*(set(r) for r in runs.values()))
        if args.only_files_dir:
            listed = set((args.only_files_dir / f"{corpus}.txt").read_text(encoding="utf-8").split())
        truths = [
            t
            for t in read_manifest(corpus_of(next(iter(folders.values()))))
            if t.document_id in shared and (not args.only_files_dir or t.file in listed)
        ]
        for model in by_model:
            if model not in runs:
                continue
            m = measure(runs[model], truths, registry)
            rows.append(
                f"| {corpus} | {model} | {m['documents']} | {m['fields']} | {m['accuracy']:.1%} | {m['coverage']:.1%} "
                f"| {m['precision']:.1%} | {m['wrong']} | {m['failures']} | {m['calls']:.1f} | ${m['cost']:.5f} | {m['ai_read']} | {m['ai_accuracy']:.1%} |"
            )
    table = "\n".join(rows)
    print(table)
    if args.out:
        args.out.write_text(table + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
