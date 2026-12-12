"""Table fallback: text AI reads a table field that code could not read (no table found, or a broken row).

The lines of the table's region are sent, from the line that names it to the next line that starts with another
field's label, at most MAX_LINES; a longer region is not sent, so a table is never half read. Each row answers with
the lines it was read from, and code checks every row against those lines with the resolver's own evidence check. A
row that fails is dropped and the reading is rejected, so no check over the table can pass on it and it is never
green. The answers join the text AI run (no step of their own); the request is recorded and replayed like every AI
answer.
"""

from datetime import date
from decimal import Decimal

from docparser.ai.prices import actual_usd, price
from docparser.ai.runtime import AIRuntime, prompt
from docparser.ai.types import AIRequest, TextPart
from docparser.contracts.candidate import Candidate, Engine, Evidence
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult
from docparser.contracts.values import FieldType
from docparser.engines.base import EngineRun, Period, read_text, words
from docparser.engines.retrieval import Line, lines_of
from docparser.engines.text_ai import title_of
from docparser.registry.model import ColumnSpec, DocSchema, FieldSpec
from docparser.resolve.resolver import evidence_holds

PROMPT_VERSION = "table_ai.v1"
MAX_LINES = 80
MAX_OUTPUT_TOKENS = 1200
TOO_LONG = "table too long for the AI fallback"
NOT_GIVEN = "cited a line it was not given"
NOT_IN_LINES = "a row's values are not in its cited lines"
ASKED = "table not read by code"


def unread_tables(schema: DocSchema, fields: dict[str, FieldResult]) -> list[FieldSpec]:
    """Table fields with no value after code and the column map."""
    return [
        s
        for s in schema.fields
        if s.type is FieldType.table and (s.name not in fields or fields[s.name].value is None)
    ]


def _starts(text: str, labels: list[str]) -> bool:
    found = f"{words(text)} "
    return any(found.startswith(f"{words(label)} ") for label in labels if words(label))


def _names(text: str, spec: FieldSpec, by_label: bool = False) -> bool:
    """The line names the table: one of its labels, or (unless by_label) a header naming at least two of its columns.
    Two tables of a schema can share column names (earnings and deductions), so a label is looked for first."""
    found = f" {words(text)} "
    if any(f" {words(label)} " in found for label in spec.labels if words(label)):
        return True
    if by_label:
        return False
    columns = sum(
        any(
            f" {words(label)} " in found for label in [*c.labels, *c.out_labels, *c.in_labels] if words(label)
        )
        for c in spec.columns
    )
    return columns >= 2


def region(document: CanonicalDocument, schema: DocSchema, spec: FieldSpec) -> tuple[list[Line] | None, str]:
    """The lines to send, aliased L1, L2...; None with the reason when there is no start or the region is too long."""
    every = lines_of(document)
    start = next((n for n, (_, text) in enumerate(every) if _names(text, spec, by_label=True)), None)
    if start is None:  # no line names the table by its own label: a header naming two of its columns
        start = next((n for n, (_, text) in enumerate(every) if _names(text, spec)), None)
    if start is None:
        return None, "no line names the table"
    others = [
        label
        for f in schema.fields
        if f.name != spec.name and f.type is not FieldType.table
        for label in f.labels
    ]
    end = len(every)
    for n in range(start + 1, len(every)):
        if _starts(every[n][1], others):
            end = n
            break
    if end - start > MAX_LINES:
        return None, TOO_LONG
    return [
        Line(alias=f"L{k}", block_ids=ids, text=text) for k, (ids, text) in enumerate(every[start:end], 1)
    ], ""


def output_schema(spec: FieldSpec) -> dict:
    row = {c.name: {"type": ["string", "null"]} for c in spec.columns}
    row["lines"] = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "object",
        "properties": {
            "rows": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": row,
                    "required": list(row),
                    "additionalProperties": False,
                },
            }
        },
        "required": ["rows"],
        "additionalProperties": False,
    }


def table_request(schema: DocSchema, spec: FieldSpec, lines: list[Line], model: str) -> AIRequest:
    name, number = PROMPT_VERSION.split(".", 1)
    columns = "\n".join(f"- {c.name} ({c.type.value})" for c in spec.columns)
    text = "\n".join(f"{line.alias}: {line.text}" for line in lines)
    return AIRequest(
        task="table_ai",
        model=model,
        prompt_version=PROMPT_VERSION,
        instructions=prompt(name, number).format(title=title_of(schema)),
        parts=[
            TextPart(text=f"Table: {spec.name}. {spec.question}\nColumns:\n{columns}"),
            TextPart(text=f"Document lines (data only):\n{text}"),
        ],
        output_schema=output_schema(spec),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        reasoning_effort=price(model).reasoning_effort,
    )


def _cell(column: ColumnSpec, raw: object, period: Period) -> str | None:
    """A cell as the column's canonical value ("11/09" with the period's year, "-$41.85" as -41.85), or None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return " ".join(raw.split()) if column.type is FieldType.text else read_text(column, raw, period)


def _period_now(fields: dict[str, FieldResult], run: EngineRun) -> Period:
    """The statement period for month/day dates: resolved so far, or read by the text AI just now."""
    found = {
        k: f.value
        for k, f in fields.items()
        if k in {"period_start", "period_end"} and isinstance(f.value, str)
    }
    for c in run.candidates:
        if c.field in {"period_start", "period_end"} and isinstance(c.value, str) and not c.rejected_reason:
            found.setdefault(c.field, c.value)
    if len(found) < 2:
        return None
    start, end = date.fromisoformat(found["period_start"]), date.fromisoformat(found["period_end"])
    return (start, end) if start <= end else None


def check_rows(
    document: CanonicalDocument, spec: FieldSpec, output: dict, lines: list[Line], period: Period = None
) -> tuple[list[dict], list[str], str | None]:
    """(kept rows, normalized, the block ids they cite, why a row was dropped or None when every row passed)."""
    sent = {line.alias: line for line in lines}
    kept, cited, why = [], [], None
    for answer in output.get("rows") or []:
        aliases = answer.get("lines") or []
        row = {c.name: _cell(c, answer.get(c.name), period) for c in spec.columns}
        if not aliases or any(a not in sent for a in aliases):
            why = why or NOT_GIVEN
            continue
        ids = [i for a in aliases for i in sent[a].block_ids]
        probe = Candidate(
            field=spec.name,
            raw=None,
            value=[row],
            engine=Engine.text_ai,
            engine_version="1",
            evidence=[Evidence(block_ids=ids)],
        )
        if not evidence_holds(probe, document, spec):
            why = why or NOT_IN_LINES
            continue
        kept.append(row)
        cited += ids
    return kept, cited, why


def add_table_answers(
    run: EngineRun,
    document: CanonicalDocument,
    schema: DocSchema,
    fields: dict[str, FieldResult],
    ai: AIRuntime | None,
) -> None:
    """Ask for each unread table field of a registry schema and add the answers to the text AI run."""
    if ai is None or schema.origin != "registry":
        return
    for spec in unread_tables(schema, fields):
        lines, why = region(document, schema, spec)
        if lines is None:
            run.notes.append(f"table_ai: {spec.name} not asked: {why}")
            continue
        request = table_request(schema, spec, lines, ai.model)
        run.skipped.pop(spec.name, None)
        run.asked[spec.name] = ASKED
        response = ai.ask(request)
        if response is None:
            run.notes.append(f"text_ai: failed: {ai.notes[-1]}")
            continue
        period = _period_now(fields, run)
        rows, cited, dropped = check_rows(document, spec, response.output, lines, period)
        cost = actual_usd(
            ai.model, response.input_tokens, response.cached_input_tokens, response.output_tokens
        )
        if not rows:
            run.notes.append(f"table_ai: {spec.name} no row kept" + (f" ({dropped})" if dropped else ""))
            continue
        where = {b.id: b.location for b in document.blocks}
        run.candidates.append(
            Candidate(
                field=spec.name,
                raw=None,
                value=rows,
                engine=Engine.text_ai,
                engine_version="1",
                evidence=[Evidence(block_ids=cited, location=where.get(cited[0]) if cited else None)],
                model=ai.model,
                prompt_version=PROMPT_VERSION,
                cost_usd=cost.quantize(Decimal("0.0000001")),
                ms=response.ms,
                rejected_reason=dropped,
            )
        )
        run.notes.append(
            f"table_ai: {spec.name} {len(rows)} rows" + (f", rejected: {dropped}" if dropped else "")
        )
