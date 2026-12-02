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


@app.command()
def generate(
    seed: int = 20261201, per_cell: int = 20, out: Path = Path("data/generated"), difficulty: str = "plain"
) -> None:
    """Generate documents with exact answer keys. --difficulty hard adds long, crowded, rough documents."""
    from docparser.generator.corpus import build_corpus

    if difficulty not in {"plain", "hard"}:
        raise typer.BadParameter("difficulty is plain or hard")
    typer.echo(f"{build_corpus(seed, per_cell, out, difficulty)} documents in {out.as_posix()}")


@app.command()
def evaluate(
    system: str = "oracle",
    error_rate: float = 0.0,
    corpus: Path = Path("data/generated"),
    split: str = "dev",
    out: Path = Path("runs/evaluate"),
) -> None:
    """Score a system that needs no AI. Only the oracle exists so far."""
    from random import Random

    from docparser.evaluation.compare import score_run
    from docparser.evaluation.oracle import oracle
    from docparser.evaluation.report import write_report
    from docparser.generator.corpus import read_manifest

    if system != "oracle":
        raise typer.BadParameter(f"unknown system '{system}'")
    registry, rng, rows = load_registry(), Random(0), []
    for truth in read_manifest(corpus):
        if truth.split == split:
            schema = registry[f"{truth.document_type}.v1"]
            run = oracle(truth, schema, error_rate, rng)
            rows.append((truth, run, score_run(schema, truth, run)))
    header = {"system": system, "split": split, "error_rate": str(error_rate)}
    typer.echo(write_report(rows, out, header).as_posix())


@app.command()
def run(
    file: Path,
    type: str = typer.Option(..., "--type", help="Schema id, such as pay_stub"),
    engines: str = "rules",
) -> None:
    """Parse one document without AI and show each value with its colour, evidence and path."""
    from docparser.pipeline import parse_document

    registry = load_registry()
    if f"{type}.v1" not in registry:
        raise typer.BadParameter(f"unknown type '{type}'")
    if engines not in {"native", "rules"}:
        raise typer.BadParameter("engines is native or rules")
    result = parse_document(file, registry[f"{type}.v1"], engines=engines)
    if result.error:
        typer.echo(f"rejected: {result.error}", err=True)
        raise typer.Exit(1)
    for warning in result.warnings:
        typer.echo(f"warning: {warning}")
    for name, field in result.fields.items():
        colour = f"{field.color.value} ({field.reason.value})" if field.color and field.reason else "not read"
        value = field.value if not isinstance(field.value, list) else f"{len(field.value)} rows"
        typer.echo(f"\n{name}: {value}  [{colour}]")
        used = next((c for c in field.candidates if not c.rejected_reason), None)
        if used and used.evidence:
            evidence = used.evidence[0]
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
