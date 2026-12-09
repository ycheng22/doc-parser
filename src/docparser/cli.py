"""Command line. Commands only parse arguments and call into modules."""

from pathlib import Path

import typer

from docparser.registry.loader import SchemaError, load_registry

app = typer.Typer(no_args_is_help=True, add_completion=False)
schemas_app = typer.Typer(no_args_is_help=True, help="Work with schema files.")
app.add_typer(schemas_app, name="schemas")


@app.callback()
def main() -> None:
    """Parse personal financial documents and measure the result."""


@schemas_app.callback()
def schemas_main() -> None:
    """Work with schema files."""


@schemas_app.command("check")
def schemas_check(root: Path = Path("schemas")) -> None:
    """Validate every schema file."""
    try:
        registry = load_registry(root)
    except SchemaError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{len(registry)} schemas OK")


@schemas_app.command("approve")
def schemas_approve(
    draft: Path,
    id: str = typer.Option(..., "--id", help="The new type's id, such as utility_letter"),
    root: Path = Path("schemas"),
) -> None:
    """Copy a drafted schema (from ~/.docparser/drafts/) into the registry as <id>.v1.yaml with origin "approved",
    after `schemas check` passes on the registry with it added. Prints the drafted keywords and labels for review, and
    refuses a draft holding a word from the private word list (naming where, not the word). Its fields stay at most
    yellow until measured."""
    from docparser.registry.draft import approve
    from docparser.registry.loader import read_schema

    try:
        drafted = read_schema(draft)
        typer.echo(f"keywords: {', '.join(drafted.keywords)}")
        for field in drafted.fields:
            typer.echo(f"{field.name} labels: {', '.join(field.labels)}")
            for column in field.columns:
                shown = [*column.labels, *column.out_labels, *column.in_labels]
                typer.echo(f"{field.name}.{column.name} labels: {', '.join(shown)}")
        path = approve(draft, id, root)
    except SchemaError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"approved: {path.as_posix()} (origin approved, values at most yellow until measured)")


@app.command()
def generate(
    seed: int = 20261201,
    per_cell: int = 20,
    out: Path = Path("data/generated"),
    difficulty: str = "plain",
    kind: str = typer.Option("core", "--set", help="core (pay stubs, bank statements, receipts) or breadth"),
    layouts: str = typer.Option("", "--layouts", help="Only these layouts, such as C,D (default: all five)"),
    skip_misfits: bool = typer.Option(
        False, "--skip-misfits", help="Skip a document that does not fit its page instead of stopping"
    ),
) -> None:
    """Generate documents with exact answer keys. --difficulty hard adds long, crowded, rough documents. --set breadth
    makes the phase 4 types (generator/types.py) instead of the core three."""
    from docparser.generator.corpus import build_corpus

    if difficulty not in {"plain", "hard"}:
        raise typer.BadParameter("difficulty is plain or hard")
    if kind not in {"core", "breadth"}:
        raise typer.BadParameter("set is core or breadth")
    if kind == "breadth" and difficulty != "plain":
        raise typer.BadParameter("breadth documents are plain only")
    from docparser.generator.html import LAYOUTS

    chosen = tuple(x.strip().upper() for x in layouts.split(",") if x.strip()) or tuple(LAYOUTS)
    if bad := [x for x in chosen if x not in LAYOUTS]:
        raise typer.BadParameter(f"unknown layouts: {', '.join(bad)}")
    skipped: list[str] = []
    count = build_corpus(seed, per_cell, out, difficulty, kind, chosen, skip_misfits, skipped)
    typer.echo(f"{count} documents in {out.as_posix()}")
    for file in skipped:
        typer.echo(f"skipped (does not fit its page): {file}")


@app.command()
def evaluate(
    system: str = "oracle",
    error_rate: float = 0.0,
    corpus: Path = Path("data/generated"),
    split: str = "dev",
    out: Path = Path("runs/evaluate"),
    results: Path | None = None,
    only_in: Path | None = None,
    only_files: Path | None = None,
    provider: str = "replay",
    model: str = "gpt-6-luna",
    yes: bool = False,
    classify: bool = typer.Option(
        False, "--classify", help="Classify each document instead of giving its type"
    ),
    hold_out: str | None = typer.Option(
        None, "--hold-out", help="With --classify: remove this type from the registry (leave one type out)"
    ),
    questions: Path | None = typer.Option(
        None, "--questions", help="Add these custom questions (such as config/questions.yaml) and score them"
    ),
) -> None:
    """Score a system: oracle, native, rules (no OCR), ocr (rules with OCR), text (+ column map and text AI) or
    vision (+ vision crops). --system baseline --results FILE scores stored baseline answers, every one counted as
    confirmed since the baseline shows no doubt. AI systems replay recorded answers; --provider openai pays for new
    ones, after printing the most it could cost. --only-files FILE keeps the corpus files listed in FILE.
    --classify runs without the truth's type (text and vision systems break ties with AI) and scores with the truth's
    schema: every field of a misclassified document counts as missed; a document of no registered type gets an
    AI-drafted schema (text and vision systems). --hold-out TYPE removes TYPE from the registry the classifier sees,
    to measure drafting on a type the system has never seen. --questions FILE adds each type's custom questions
    (text and vision systems) and scores each against its answer field's truth, in a section of its own."""
    from random import Random

    from docparser.contracts.result import RunResult
    from docparser.evaluation.compare import score_run
    from docparser.evaluation.oracle import oracle
    from docparser.evaluation.report import write_report
    from docparser.evaluation.trust import (
        ai_sections,
        classifier_section,
        drafted_section,
        patterns_section,
        questions_section,
        trust_sections,
    )
    from docparser.generator.corpus import read_manifest
    from docparser.pipeline import parse_document

    if system not in {"oracle", "native", "rules", "ocr", "text", "vision", "baseline"}:
        raise typer.BadParameter(f"unknown system '{system}'")
    if split not in {"dev", "calibration", "test"}:
        raise typer.BadParameter("split is dev, calibration or test")
    if system == "baseline" and results is None:
        raise typer.BadParameter("--system baseline needs --results")
    if classify and system in {"oracle", "baseline"}:
        raise typer.BadParameter("--classify needs a system that parses documents")
    registry, rng, rows = load_registry(), Random(0), []
    asked = {}
    if questions is not None:
        from docparser.engines.custom import load_questions

        if system not in {"text", "vision"}:
            raise typer.BadParameter("--questions needs the text or vision system: questions go to text AI")
        try:
            asked = load_questions(registry, questions)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise typer.BadParameter(f"{questions.as_posix()}: {error}") from error
    known = registry
    if hold_out is not None:
        if not classify:
            raise typer.BadParameter("--hold-out needs --classify")
        if f"{hold_out}.v1" not in registry:
            raise typer.BadParameter(f"unknown type '{hold_out}'")
        known = {key: schema for key, schema in registry.items() if schema.id != hold_out}
    truths = [t for t in read_manifest(corpus) if t.split == split]
    if only_in is not None:  # the documents another run measured, such as the AI baseline
        lines = only_in.read_text(encoding="utf-8").splitlines()
        wanted = {RunResult.model_validate_json(line).document_id for line in lines}
        truths = [t for t in truths if t.document_id in wanted]
    if only_files is not None:  # a list of corpus files, such as the tuning subset
        listed = set(only_files.read_text(encoding="utf-8").split())
        truths = [t for t in truths if t.file in listed]
    ai = _runtime(system, provider, model, len(truths), yes, drafts=classify, questions=bool(asked))
    if system == "baseline":
        by_id = {t.document_id: t for t in truths}
        for line in results.read_text(encoding="utf-8").splitlines():
            run = RunResult.model_validate_json(line)
            if run.document_id in by_id:
                truth = by_id[run.document_id]
                rows.append((truth, run, score_run(registry[f"{truth.document_type}.v1"], truth, run)))
    for truth in truths if system != "baseline" else []:
        schema = registry[f"{truth.document_type}.v1"]
        if system == "oracle":
            run = oracle(truth, schema, error_rate, rng)
        else:
            engines = {"native": "native", "text": "text", "vision": "vision"}.get(system, "rules")
            run = parse_document(
                corpus / truth.file,
                None if classify else schema,
                engines=engines,
                ocr=system in {"ocr", "text", "vision"},
                ai=ai,
                registry=known,
                questions=[q for q, _ in asked.get(truth.document_type, [])] or None,
            )
            if classify and not run.error and run.document_type != truth.document_type:
                run = run.model_copy(update={"error": f"misclassified as {run.document_type}"})
        rows.append((truth, run, score_run(schema, truth, run)))
    header = {
        "system": system,
        "corpus": corpus.as_posix(),
        "split": split,
        "cost_usd": "0" if system != "baseline" else "see baseline report",
    }
    if ai is not None:
        header |= {"provider": provider, "model": model, "ai_calls": str(ai.calls)}
    if system == "oracle":
        header["error_rate"] = str(error_rate)
    if classify:
        header["classify"] = "yes, the truth's type not given"
    if asked:
        header["questions"] = f"{questions.as_posix()} ({sum(map(len, asked.values()))} questions)"
    if hold_out is not None:
        header["hold_out"] = f"{hold_out} (removed from the registry)"
    sections = trust_sections(rows, all_confirmed=system in {"baseline", "oracle"})
    if system not in {"baseline", "oracle"}:
        sections |= patterns_section(rows)
    if classify:
        sections |= classifier_section(rows)
    if classify and ai is not None:
        sections |= drafted_section(rows, registry, hold_out)
    if asked:
        sections |= questions_section(rows, asked)
    if ai is not None:
        sections |= ai_sections(rows)
    typer.echo(write_report(rows, out, header, sections).as_posix())


def _runtime(
    system: str,
    provider: str,
    model: str,
    documents: int,
    yes: bool,
    drafts: bool = False,
    questions: bool = False,
):
    """The AI runtime for an AI system, after printing what a paid run could cost and asking above the limit. With
    `drafts` (classifying), any document may be unknown and spend a schema draft's allowance as well; with
    `questions`, each document's custom questions have an allowance of their own."""
    if system not in {"text", "vision"}:
        return None
    from docparser.ai.ledger import CONFIRM_ABOVE_USD, Ledger
    from docparser.ai.prices import price
    from docparser.ai.runtime import PER_DOCUMENT_USD, make_runtime
    from docparser.engines.custom import QUESTION_USD
    from docparser.registry.draft import DRAFT_USD

    if provider not in {"replay", "openai"}:
        raise typer.BadParameter("provider is replay or openai")
    price(model)  # fails early on a model without a price
    if provider == "openai":
        each = PER_DOCUMENT_USD + (DRAFT_USD if drafts else 0) + (QUESTION_USD if questions else 0)
        bound = documents * each
        extras = [w for w, on in (("a schema draft", drafts), ("custom questions", questions)) if on]
        typer.echo(
            f"{documents} documents, at most ${bound:.4f} of new AI calls "
            f"(${each} per document{', ' + ' and '.join(extras) + ' included' if extras else ''}); "
            f"spent so far ${Ledger().spent():.4f}"
        )
        if bound > CONFIRM_ABOVE_USD and not yes:
            typer.confirm("Spend up to this much?", abort=True)
    return make_runtime(provider, model)


@app.command()
def run(
    file: Path,
    type: str | None = typer.Option(None, "--type", help="Schema id, such as pay_stub; without it, classify"),
    engines: str = "rules",
    ocr: bool = typer.Option(True, "--ocr/--no-ocr", help="Read scans and photos with OCR"),
    ai: str | None = typer.Option(None, "--ai", help="text or vision: add the AI engines"),
    provider: str = "replay",
    model: str = "gpt-6-luna",
    ask: list[str] = typer.Option(
        [], "--ask", help="Your own question about the document (repeatable); needs --ai"
    ),
    as_: list[str] = typer.Option(
        [],
        "--as",
        help="The answer's type for the --ask at the same position: text, date, money, number, percent, yes_no, or "
        "auto (a question starting with is/are/does/... is yes_no, others text)",
    ),
) -> None:
    """Parse one document and show each value with its colour, evidence and path. Without --ai no AI is used.
    Without --type the document is classified first (with --ai, an AI tie-break where the rules are not clear).
    --ask adds your own question, answered by text AI from a quoted line, at most yellow; the schema's own fields
    are the same with and without it."""
    from docparser.contracts.values import FieldType
    from docparser.engines.custom import custom_field
    from docparser.pipeline import parse_document

    registry = load_registry()
    if type is not None and f"{type}.v1" not in registry:
        raise typer.BadParameter(f"unknown type '{type}'")
    if engines not in {"native", "rules"}:
        raise typer.BadParameter("engines is native or rules")
    if ai is not None and ai not in {"text", "vision"}:
        raise typer.BadParameter("--ai is text or vision")
    if ask and ai is None:
        raise typer.BadParameter("--ask needs --ai text or vision: questions are answered by text AI")
    if len(as_) > len(ask):
        raise typer.BadParameter("more --as than --ask")
    kinds = [None if a == "auto" else a for a in as_] + [None] * (len(ask) - len(as_))
    try:
        questions = [
            custom_field(q, FieldType(k) if k else None, i)
            for i, (q, k) in enumerate(zip(ask, kinds, strict=True), 1)
        ]
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    runtime = _runtime(ai, provider, model, 1, True, drafts=type is None, questions=bool(ask)) if ai else None
    result = parse_document(
        file,
        registry[f"{type}.v1"] if type else None,
        engines=ai or engines,
        ocr=ocr or ai is not None,
        ai=runtime,
        registry=registry,
        questions=questions or None,
    )
    said = dict(zip(result.custom, (q.question for q in questions), strict=False))
    if result.cost_usd:
        typer.echo(f"AI cost ${result.cost_usd:.5f}")
    if (c := result.classification) is not None and c.by != "given":
        from docparser.classify.classifier import path_step, ranked

        top = ", ".join(f"{name} {value:g}" for name, value in ranked(c.scores)[:3])
        typer.echo(f"type: {c.type or 'unknown'} (by {c.by}; scores {top})")
        typer.echo(f"  {path_step(c).detail}")
    if result.schema_id.startswith("draft_"):
        from docparser.registry.draft import drafts_folder

        where = (
            f"saved as {(drafts_folder() / result.draft_file).as_posix()}"
            if result.draft_file
            else "not saved (see the draft notes)"
        )
        typer.echo(
            f"drafted schema {result.schema_id}, {where} ({len(result.fields)} fields; every value at most yellow)"
        )
    for note in result.draft_notes:
        typer.echo(f"  draft: {note}")
    if result.error:
        typer.echo(f"rejected: {result.error}", err=True)
        raise typer.Exit(1)
    for warning in result.warnings:
        typer.echo(f"warning: {warning}")
    for name, field in result.fields.items():
        colour = f"{field.color.value} ({field.reason.value})" if field.color and field.reason else "not read"
        value = field.value if not isinstance(field.value, list) else f"{len(field.value)} rows"
        typer.echo(f"\n{name}: {value}  [{colour}]")
        if name in said:
            typer.echo(f"  question: {said[name]!r} (custom, at most yellow)")
        if field.evidence:
            evidence = field.evidence[0]
            where = {
                k: round(v, 3) if isinstance(v, float) else v
                for k, v in (
                    evidence.location.model_dump(exclude={"kind"}) if evidence.location else {}
                ).items()
            }
            typer.echo(f"  evidence: {evidence.quote!r} at {where}")
        for step in field.path:
            typer.echo(f"  {step.step.value:<9} {step.status:<8} {step.detail or ''}")


@app.command()
def budget() -> None:
    """Show what the project has spent on OpenAI."""
    from docparser.ai.ledger import Ledger

    ledger = Ledger()
    spent = ledger.spent()
    typer.echo(f"spent ${spent:.4f}, remaining ${ledger.cap - spent:.4f}, cap ${ledger.cap}")


@app.command()
def baseline(
    corpus: Path = Path("data/generated"),
    split: str = "dev",
    per_cell: int | None = None,
    limit: int | None = None,
    model: str = "gpt-6-luna",
    out: Path = Path("runs/baseline"),
    dry_run: bool = False,
    yes: bool = False,
    repeats: int = 1,
) -> None:
    """Measure AI on every page. Recorded answers are free; new ones cost money."""
    from dotenv import load_dotenv

    from docparser.ai.ledger import CONFIRM_ABOVE_USD, Ledger
    from docparser.ai.openai_provider import OpenAIProvider
    from docparser.ai.recording import RecordingProvider
    from docparser.ai.types import BudgetExceeded
    from docparser.baseline.measure import choose, estimate, measure
    from docparser.generator.corpus import read_manifest

    schemas = load_registry()
    truths = choose(read_manifest(corpus), split, per_cell, limit)
    fresh, worst = estimate(corpus, truths, schemas, model, RecordingProvider(None), repeats)
    typer.echo(f"{len(truths)} documents x {repeats}, {fresh} new calls, worst case ${worst:.4f}")
    if dry_run:
        return
    if worst > CONFIRM_ABOVE_USD and not yes:
        typer.confirm("Spend up to this much?", abort=True)
    ledger = Ledger()
    inner = None
    if fresh:
        load_dotenv()
        inner = OpenAIProvider(ledger)
    try:
        header = {"corpus": corpus.as_posix(), "split": split}
        report = measure(corpus, truths, schemas, RecordingProvider(inner), model, out, header, repeats)
    except BudgetExceeded as error:
        typer.echo(f"stopped: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{report.as_posix()}  |  spent so far ${ledger.spent():.4f}")
