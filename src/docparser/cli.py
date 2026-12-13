"""Command line. Commands only parse arguments and call into modules."""

import json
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
    no_private_scan: bool = typer.Option(
        False,
        "--no-private-scan",
        help="Go on without a private word list (warns); without the flag it is required",
    ),
) -> None:
    """Copy a drafted schema (from ~/.docparser/drafts/) into the registry as <id>.v1.yaml with origin "approved",
    after `schemas check` passes on the registry with it added. Prints the drafted keywords and labels for review, and
    refuses a draft holding a word from the private word list (naming where, not the word). Without the list it
    refuses, unless --no-private-scan. Its fields stay at most yellow until measured."""
    from docparser.privacy import NoPrivateList, require_list
    from docparser.registry.draft import approve
    from docparser.registry.loader import read_schema

    try:
        if not no_private_scan:  # refuse before any drafted text is shown
            try:
                require_list()
            except NoPrivateList as error:
                raise SchemaError(str(error)) from None
        drafted = read_schema(draft)
        typer.echo(f"keywords: {', '.join(drafted.keywords)}")
        for field in drafted.fields:
            typer.echo(f"{field.name} labels: {', '.join(field.labels)}")
            for column in field.columns:
                shown = [*column.labels, *column.out_labels, *column.in_labels]
                typer.echo(f"{field.name}.{column.name} labels: {', '.join(shown)}")
        path = approve(draft, id, root, private_scan=not no_private_scan)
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
    makes the phase 4 types (generator/types.py) instead of the core three. --skip-misfits skips a document that does
    not fit its page and takes the next one: data/cal2-plain was built with it (one bank statement PDF on layout C did
    not fit), so rebuilding it needs the flag."""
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
def realset(
    source: str = typer.Argument(
        ..., help="cord (CORD v2 receipts), w2 (IRS W-2 forms with made-up values) or cfpb (card agreements)"
    ),
    out: Path | None = typer.Option(None, "--out", help="Default: ~/.docparser/real/<source>"),
    labels: bool = typer.Option(
        False, "--labels", help="cfpb: rewrite the truth from labels.yaml, without picking again"
    ),
    no_private_scan: bool = typer.Option(
        False,
        "--no-private-scan",
        help="cfpb: pick without a private word list (warns); without the flag it is required",
    ),
) -> None:
    """Build a real-set corpus (split real) outside the repo: cord downloads the 100 CORD v2 test receipts (CC BY 4.0)
    from Hugging Face; w2 fills 20 official IRS W-2 forms with made-up values (needs the dev dependency group); cfpb
    picks 20 CFPB credit card agreements (type card_agreement, no schema) from the downloaded quarterly archive and
    writes their text for labelling (it needs the private word list, unless --no-private-scan), and cfpb --labels
    turns labels.yaml into their truth (realset/cfpb.py). Prints counts and field names only, never document text or
    an issuer."""
    from docparser.realset import REAL

    if source not in {"cord", "w2", "cfpb"}:
        raise typer.BadParameter("source is cord, w2 or cfpb")
    if labels and source != "cfpb":
        raise typer.BadParameter("--labels is for cfpb")
    out = out if out is not None else REAL / source
    try:
        if source == "cfpb":
            from docparser.realset import cfpb

            if not labels:
                kept, skips, entries = cfpb.build_cfpb(out, private_scan=not no_private_scan)
                typer.echo(f"{kept} agreements in {out.as_posix()} (from {entries} PDFs in the archive)")
                for reason, n in sorted(skips.items()):
                    typer.echo(f"  skipped, {reason}: {n}")
            counts = cfpb.write_manifest(out)
            labelled = counts.pop("agreements labelled")
            answers = ", ".join(f"{answer} {n}" for answer, n in sorted(counts.items())) or "no answers"
            typer.echo(
                f"truth: {labelled} agreements labelled ({answers}); text to label in {(out / 'text').as_posix()}"
            )
        elif source == "cord":
            from docparser.realset.cord import build_cord

            count, have, why = build_cord(out)
            typer.echo(f"{count} receipts in {out.as_posix()}")
            for field, n in sorted(have.items()):
                typer.echo(f"  {field}: in the truth of {n} receipts")
            for reason, n in sorted(why.items()):
                typer.echo(f"  left out, {reason}: {n}")
        else:
            from docparser.realset.w2 import build_w2

            typer.echo(f"{build_w2(out)} documents in {out.as_posix()}")
    except RuntimeError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error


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
    model: str = "gemini-4-hydrogen",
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
    rates: str | None = typer.Option(
        None,
        "--rates",
        help="A rates file (docparser calibrate), or none for the interim colours without percentages (default: "
        "config/rates.json if present; without it no value is green)",
    ),
    cross_file: bool = typer.Option(
        False,
        "--cross-file",
        help="Check each truth household's files against each other (pay stub net pay to bank deposit, receipt "
        "total to bank charge) after rates, and report the links",
    ),
) -> None:
    """Score a system: oracle, native, rules (no OCR), ocr (rules with OCR), text (+ column map and text AI) or
    vision (+ vision crops). --system baseline --results FILE scores stored baseline answers, every one counted as
    confirmed since the baseline shows no doubt. AI systems replay recorded answers; --provider live pays for new
    ones, after printing the most it could cost. --only-files FILE keeps the corpus files listed in FILE.
    --classify runs without the truth's type (text and vision systems break ties with AI) and scores with the truth's
    schema: every field of a misclassified document counts as missed; a document of no registered type gets an
    AI-drafted schema (text and vision systems). --hold-out TYPE removes TYPE from the registry the classifier sees,
    to measure drafting on a type the system has never seen. --questions FILE adds each type's custom questions
    (text and vision systems) and scores each against its answer field's truth, in a section of its own. --rates
    FILE gives each value its measured rate (spec 6.9) and keeps green only where the rate allows it; --rates none
    shows the interim colours, as before measurement, without percentages (for calibration runs and comparisons with
    earlier runs). --cross-file then runs the cross-file checks over each household's documents (by the truth's
    household): an unmatched pay stub or receipt value turns red (files_disagree); the report gets a "Cross-file
    checks" section. The run folder gets fingerprint.json: the schema, prompt and model versions `calibrate` checks."""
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
        rates_section,
        trust_sections,
    )
    from docparser.generator.corpus import read_manifest
    from docparser.pipeline import parse_document

    if system not in {"oracle", "native", "rules", "ocr", "text", "vision", "baseline"}:
        raise typer.BadParameter(f"unknown system '{system}'")
    if split not in {"dev", "calibration", "test", "real"}:
        raise typer.BadParameter("split is dev, calibration, test or real")
    if system == "baseline" and results is None:
        raise typer.BadParameter("--system baseline needs --results")
    if cross_file and system in {"oracle", "baseline"}:
        raise typer.BadParameter("--cross-file needs a system that parses documents")
    if classify and system in {"oracle", "baseline"}:
        raise typer.BadParameter("--classify needs a system that parses documents")
    parsing = system not in {"oracle", "baseline"}  # parses documents (and so has rates and a fingerprint)
    engines = {"native": "native", "text": "text", "vision": "vision"}.get(system, "rules")
    registry, rng, rows = load_registry(), Random(0), []
    truths = [t for t in read_manifest(corpus) if t.split == split]
    # a real set's type that no schema describes (card_agreement): only classified, drafted and asked questions
    unregistered = {t.document_type for t in truths} - {s.id for s in registry.values()}
    if unregistered and (not classify or system in {"oracle", "baseline"}):
        raise typer.BadParameter(
            f"no schema for {', '.join(sorted(unregistered))}: these documents need --classify and a parsing system"
        )
    asked = {}
    if questions is not None:
        from docparser.engines.custom import load_questions

        if system not in {"text", "vision"}:
            raise typer.BadParameter("--questions needs the text or vision system: questions go to text AI")
        try:
            asked = load_questions(registry, questions, unregistered)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise typer.BadParameter(f"{questions.as_posix()}: {error}") from error
    known = registry
    if hold_out is not None:
        if not classify:
            raise typer.BadParameter("--hold-out needs --classify")
        if f"{hold_out}.v1" not in registry:
            raise typer.BadParameter(f"unknown type '{hold_out}'")
        known = {key: schema for key, schema in registry.items() if schema.id != hold_out}
    if only_in is not None:  # the documents another run measured, such as the AI baseline
        lines = only_in.read_text(encoding="utf-8").splitlines()
        wanted = {RunResult.model_validate_json(line).document_id for line in lines}
        truths = [t for t in truths if t.document_id in wanted]
    if only_files is not None:  # a list of corpus files, such as the tuning subset
        listed = set(only_files.read_text(encoding="utf-8").split())
        truths = [t for t in truths if t.file in listed]
    chosen_rates, rates_label = _rates(rates)
    ai = _runtime(system, provider, model, len(truths), yes, drafts=classify, questions=bool(asked))
    if system == "baseline":
        by_id = {t.document_id: t for t in truths}
        for line in results.read_text(encoding="utf-8").splitlines():
            run = RunResult.model_validate_json(line)
            if run.document_id in by_id:
                truth = by_id[run.document_id]
                rows.append((truth, run, score_run(registry[f"{truth.document_type}.v1"], truth, run)))
    for truth in truths if system != "baseline" else []:
        schema = registry.get(f"{truth.document_type}.v1")  # None: an unregistered type
        if system == "oracle":
            run = oracle(truth, schema, error_rate, rng)
        else:
            run = parse_document(
                corpus / truth.file,
                None if classify else schema,
                engines=engines,
                ocr=system in {"ocr", "text", "vision"},
                ai=ai,
                registry=known,
                questions=[q for q, _ in asked.get(truth.document_type, [])] or None,
                rates=chosen_rates,
            )
            # A document of an unregistered type has no schema fields to score, only its questions, and the questions
            # are answered in a request of their own whatever the type: its run is not marked misclassified (that
            # would discard the answers). The Classifier section still counts it right only when it came out unknown.
            if classify and schema is not None and not run.error and run.document_type != truth.document_type:
                run = run.model_copy(update={"error": f"misclassified as {run.document_type}"})
        rows.append((truth, run, score_run(schema, truth, run) if schema else []))
    found = None
    if cross_file:  # a system that parses documents (checked above)
        from docparser.evaluation.trust import cross_file_rows

        rows, found = cross_file_rows(rows)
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
    if parsing:
        header["rates"] = rates_label
    sections = trust_sections(rows, all_confirmed=not parsing)
    if parsing:
        sections |= patterns_section(rows)
        sections |= rates_section(rows)
    if found is not None:
        from docparser.evaluation.trust import cross_file_section

        header["cross_file"] = "yes, after rates (households from the truth)"
        sections |= cross_file_section(rows, found)
    if classify:
        sections |= classifier_section(rows, unregistered)
    if classify and ai is not None:
        sections |= drafted_section(rows, registry, hold_out)
    if asked:
        sections |= questions_section(rows, asked)
    if ai is not None:
        sections |= ai_sections(rows)
    report = write_report(rows, out, header, sections)
    if parsing:
        from docparser.confidence.rates import run_fingerprint
        from docparser.pipeline import system_name

        made = run_fingerprint(
            [run.schema_id for _, run, _ in rows],
            ai.model if ai is not None else None,
            system_name(engines, system in {"ocr", "text", "vision"}),
        )
        (out / "fingerprint.json").write_text(json.dumps(made, indent=1) + "\n", encoding="utf-8", newline="")
    typer.echo(report.as_posix())


def _rates(value: str | None):
    """--rates: (what parse_document takes, what the report header says). Without it, config/rates.json if present,
    else no rates (no value green); none: the interim colours; a path: that file, which must exist."""
    from docparser.confidence.rates import RATES, read_rates

    if value is not None and value.lower() == "none":
        return "interim", "none (interim colours, no percentages)"
    path = Path(value) if value is not None else RATES
    if not path.exists():
        if value is not None:
            raise typer.BadParameter(f"no rates file at {path.as_posix()}")
        return None, "no rates file (no percentages, no value green)"
    try:
        found = read_rates(path)
    except ValueError as error:
        raise typer.BadParameter(f"{path.as_posix()} is not a rates file: {error}") from error
    shown = path.name if path == RATES else path.as_posix()
    return found, f"{shown} ({len(found.counts)} pattern levels from {len(found.runs)} runs)"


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
    from docparser.ai.ledger import CONFIRM_ABOVE_USD
    from docparser.ai.prices import price
    from docparser.ai.providers import ledger_for, per_document_usd, runtime
    from docparser.engines.custom import QUESTION_USD
    from docparser.registry.draft import DRAFT_USD

    if provider == "openai":  # the old name: the model now picks the vendor
        provider = "live"
    if provider not in {"replay", "live"}:
        raise typer.BadParameter("provider is replay or live (openai is accepted for live)")
    price(model)  # fails early on a model without a price
    if provider == "live":
        each = per_document_usd(model) + (DRAFT_USD if drafts else 0) + (QUESTION_USD if questions else 0)
        bound = documents * each
        extras = [w for w, on in (("a schema draft", drafts), ("custom questions", questions)) if on]
        ledger = ledger_for(model)
        typer.echo(
            f"{documents} documents, at most ${bound:.4f} of new {model} calls "
            f"(${each} per document{', ' + ' and '.join(extras) + ' included' if extras else ''}); "
            f"spent so far ${ledger.spent():.4f} of ${ledger.cap}"
        )
        if bound > CONFIRM_ABOVE_USD and not yes:
            typer.confirm("Spend up to this much?", abort=True)
    return runtime(provider, model)


@app.command()
def run(
    files: list[Path] = typer.Argument(
        ..., help="One or more documents; several are also checked against each other"
    ),
    type: str | None = typer.Option(None, "--type", help="Schema id, such as pay_stub; without it, classify"),
    engines: str = "rules",
    ocr: bool = typer.Option(True, "--ocr/--no-ocr", help="Read scans and photos with OCR"),
    ai: str | None = typer.Option(None, "--ai", help="text or vision: add the AI engines"),
    provider: str = "replay",
    model: str = "gemini-4-hydrogen",
    ask: list[str] = typer.Option(
        [], "--ask", help="Your own question about the document (repeatable); needs --ai"
    ),
    as_: list[str] = typer.Option(
        [],
        "--as",
        help="The answer's type for the --ask at the same position: text, date, money, number, percent, yes_no, or "
        "auto (a question starting with is/are/does/... is yes_no, others text)",
    ),
    rates: str | None = typer.Option(
        None,
        "--rates",
        help="A rates file (docparser calibrate), or none for the interim colours without percentages (default: "
        "config/rates.json if present; without it no value is green)",
    ),
) -> None:
    """Parse one document and show each value with its colour, evidence and path. Without --ai no AI is used.
    Without --type the document is classified first (with --ai, an AI tie-break where the rules are not clear).
    --ask adds your own question, answered by text AI from a quoted line, at most yellow; the schema's own fields
    are the same with and without it. --rates as for evaluate: each value shows its measured rate where there is one.
    Several files are read as one household's: after each is parsed (and rated), pay stubs are checked against bank
    deposits and receipts against bank charges; an unmatched value turns red (files_disagree). Each file's values are
    shown with the cross-file colours, then the cross-file checks."""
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
    seen: dict[Path, int] = {}
    for n, file in enumerate(files, 1):
        if (first := seen.setdefault(file.resolve(), n)) != n:
            raise typer.BadParameter(
                f"file {n} is the same as file {first} ({file.as_posix()}): give each document once, or the "
                "cross-file checks would match it against itself"
            )
    kinds = [None if a == "auto" else a for a in as_] + [None] * (len(ask) - len(as_))
    try:
        questions = [
            custom_field(q, FieldType(k) if k else None, i)
            for i, (q, k) in enumerate(zip(ask, kinds, strict=True), 1)
        ]
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    chosen_rates, _ = _rates(rates)
    runtime = (
        _runtime(ai, provider, model, len(files), True, drafts=type is None, questions=bool(ask))
        if ai
        else None
    )
    results = [
        parse_document(
            file,
            registry[f"{type}.v1"] if type else None,
            engines=ai or engines,
            ocr=ocr or ai is not None,
            ai=runtime,
            registry=registry,
            questions=questions or None,
            rates=chosen_rates,
        )
        for file in files
    ]
    found = []
    if len(files) > 1:
        from docparser.checks.crossfile import cross_file

        found, results = cross_file(results)
    rejected = False
    for file, result in zip(files, results, strict=True):
        if len(files) > 1:
            typer.echo(f"\n=== {file.as_posix()} ({result.document_id[:12]})")
        rejected |= not _show(result, questions)
    if len(files) > 1:
        names = {r.document_id: f.as_posix() for f, r in zip(files, results, strict=True)}
        typer.echo(f"\ncross-file checks: {len(found)} links tried, {sum(f.passed for f in found)} matched")
        for link in found:
            where = f" -> {names[link.target[0]]} row {link.target[1]}" if link.target else ""
            typer.echo(
                f"  {link.check:<17} {'passed' if link.passed else 'FAILED':<6} "
                f"{names[link.source[0]]} {link.source[1]}{where}: {link.detail}"
            )
    if rejected:
        raise typer.Exit(1)


def _show(result, questions) -> bool:
    """Print one result's values, colours, evidence and paths; False when the file was rejected."""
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
        return False
    for warning in result.warnings:
        typer.echo(f"warning: {warning}")
    for name, field in result.fields.items():
        colour = f"{field.color.value} ({field.reason.value})" if field.color and field.reason else "not read"
        if field.confidence is not None:
            from docparser.confidence.rates import floored

            colour += f", {floored(field.confidence.rate)} (n={field.confidence.support})"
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
    return True


@app.command()
def calibrate(
    runs: list[Path] = typer.Argument(
        ..., help="Run folders written by evaluate (each with fingerprint.json)"
    ),
    out: Path = typer.Option(Path("config/rates.json"), "--out", help="Where to write the rates file"),
) -> None:
    """Build a rates file from calibration runs: for every evidence pattern level, how many values were right out of
    how many (spec 6.9). Each run is scored again from its results.jsonl against its corpus manifest; every run must
    have been made with the same prompt and model versions and system (the same keys, none missing), and the same
    version of any schema two runs share. A run folder given twice is refused. The file holds pattern levels, counts,
    versions and run folder names only, never document text."""
    from docparser.confidence.rates import build_rates, merge_fingerprints, write_rates
    from docparser.contracts.result import RunResult
    from docparser.evaluation.compare import score_run
    from docparser.generator.corpus import read_manifest

    seen: dict[Path, Path] = {}
    for folder in runs:
        if (first := seen.setdefault(folder.resolve(), folder)) is not folder:
            raise typer.BadParameter(f"{folder.as_posix()}: given twice (also as {first.as_posix()})")
    registry, rows, prints, splits = load_registry(), [], [], set()
    for folder in runs:
        try:
            header = json.loads((folder / "report.json").read_text(encoding="utf-8"))["header"]
            found = json.loads((folder / "fingerprint.json").read_text(encoding="utf-8"))
            lines = (folder / "results.jsonl").read_text(encoding="utf-8").splitlines()
        except (OSError, KeyError, ValueError) as error:
            raise typer.BadParameter(
                f"{folder.as_posix()}: not an evaluate run with fingerprint.json ({type(error).__name__})"
            ) from error
        prints.append((folder.as_posix(), found))
        if header["split"] == "real":
            raise typer.BadParameter(f"{folder.as_posix()}: the real set never sets rates (spec 8)")
        if header["split"] == "test":
            raise typer.BadParameter(f"{folder.as_posix()}: the test split is held out and never sets rates")
        splits.add(header["split"])
        truths = {
            t.document_id: t for t in read_manifest(Path(header["corpus"])) if t.split == header["split"]
        }
        for line in lines:
            run = RunResult.model_validate_json(line)
            truth = truths.get(run.document_id)
            if truth is None:
                raise typer.BadParameter(
                    f"{folder.as_posix()}: a result's document is not in its corpus manifest"
                )
            rows.append((truth, run, score_run(registry[f"{truth.document_type}.v1"], truth, run)))
    try:
        made = merge_fingerprints(prints)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    rates = build_rates(rows, made, [folder.name for folder in runs])
    write_rates(rates, out)
    values = sum(total for level, (_, total) in rates.counts.items() if level.count("|") == 1)
    typer.echo(
        f"{out.as_posix()}: {len(rates.counts)} pattern levels, {values} values, {len(rows)} documents "
        f"from {len(runs)} runs (splits: {', '.join(sorted(splits))})"
    )


@app.command()
def budget() -> None:
    """Show what the project has spent: OpenAI first (the line scripts read), then Gemini once it has a ledger."""
    from docparser.ai.ledger import Ledger
    from docparser.ai.providers import ledger_for

    ledger = Ledger()
    spent = ledger.spent()
    typer.echo(f"spent ${spent:.4f}, remaining ${ledger.cap - spent:.4f}, cap ${ledger.cap}")
    gemini = ledger_for("gemini-")
    if gemini.path.exists() or gemini.cap:
        spent = gemini.spent()
        typer.echo(f"gemini: spent ${spent:.4f}, remaining ${gemini.cap - spent:.4f}, cap ${gemini.cap}")


@app.command()
def worker() -> None:
    """Run the service's worker: take runs from the Postgres queue (DATABASE_URL) until stopped."""
    from docparser.service.worker import run_forever

    run_forever()


@app.command()
def baseline(
    corpus: Path = Path("data/generated"),
    split: str = "dev",
    per_cell: int | None = None,
    limit: int | None = None,
    model: str = "gemini-4-hydrogen",
    out: Path = Path("runs/baseline"),
    dry_run: bool = False,
    yes: bool = False,
    repeats: int = 1,
) -> None:
    """Measure AI on every page. Recorded answers are free; new ones cost money."""
    from dotenv import load_dotenv

    from docparser.ai.ledger import CONFIRM_ABOVE_USD
    from docparser.ai.providers import ledger_for, vendor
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
    ledger = ledger_for(model)
    inner = None
    if fresh:
        load_dotenv()
        if vendor(model) == "gemini":
            from docparser.ai.gemini_provider import GeminiProvider

            inner = GeminiProvider(ledger)
        else:
            from docparser.ai.openai_provider import OpenAIProvider

            inner = OpenAIProvider(ledger)
    try:
        header = {"corpus": corpus.as_posix(), "split": split}
        report = measure(corpus, truths, schemas, RecordingProvider(inner), model, out, header, repeats)
    except BudgetExceeded as error:
        typer.echo(f"stopped: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"{report.as_posix()}  |  spent so far ${ledger.spent():.4f}")
