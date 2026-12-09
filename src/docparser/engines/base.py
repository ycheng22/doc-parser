"""What every engine returns, and the label matching engines share."""

import re
from datetime import date

from docparser.contracts.base import Model
from docparser.contracts.candidate import Candidate, Engine, Evidence
from docparser.contracts.document import Block
from docparser.contracts.values import FieldType, Value, normalize
from docparser.registry.model import ColumnSpec, DocSchema, FieldSpec

Period = tuple[date, date] | None
NOT_ASKED = "not asked"


class EngineRun(Model):
    engine: Engine
    candidates: list[Candidate] = []
    notes: list[str] = []  # why a value was or was not proposed; never document text beyond labels
    skipped: dict[str, str] = {}  # field -> why this engine was not asked for it
    asked: dict[str, str] = {}  # field -> why this engine was asked (escalation reason)
    absent: list[str] = []  # fields this engine searched every visible line for and found no value


def words(text: str) -> str:
    """Label text as plain lowercase words: 'openingBalance', 'opening_balance:' and 'Opening Balance' agree."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def label_of(text: str, labels: list[str]) -> str | None:
    """The longest label that is the whole text, as words; None when none is."""
    found = words(text)
    for label in sorted(labels, key=len, reverse=True):
        if found == words(label):
            return label
    return None


# An XML attribute made a table column ('@type', 'amount/@type'): it may carry a sign, never a column's value.
ATTRIBUTE_KEY = re.compile(r"^(?:[^/@]+/)?@[^/@]+$")


def column_role(header: str, column: ColumnSpec) -> str | None:
    """'value', 'out' or 'in' when a header names this column. An XML attribute key names no column."""
    if ATTRIBUTE_KEY.match(header.strip()):
        return None
    if label_of(header, column.labels):
        return "value"
    if label_of(header, column.out_labels):
        return "out"
    if label_of(header, column.in_labels):
        return "in"
    return None


def read(field_type: FieldType, block: Block, period: Period = None) -> str | None:
    """A block's value as the field type wants it: the parser's typed value when it has one, else its text. An empty
    typed value means the parser could not tell how to read the text (a CSV's 1,500 that may mean 1.5): unreadable."""
    if block.value == "":
        return None
    if block.value is not None and field_type in {FieldType.date, FieldType.money, FieldType.number}:
        typed = normalize(field_type, block.value, period=period)
        if typed is not None:
            return typed
    return normalize(field_type, block.text, period=period)


def read_text(field: FieldSpec | ColumnSpec, text: str, period: Period = None) -> str | None:
    """Printed text as the field's value; a field with a pattern takes its first group (or whole match)."""
    pattern = getattr(field, "pattern", None)
    if pattern:
        match = re.search(pattern, text)
        if match is None:
            return None
        text = match.group(1) if match.groups() else match.group(0)
    return normalize(field.type, text, period=period)


def candidate(
    engine: Engine, field: FieldSpec, value: Value, blocks: list[Block], raw: str | None = None
) -> Candidate:
    return Candidate(
        field=field.name,
        raw=raw if raw is not None else (blocks[-1].text if blocks else None),
        value=value,
        engine=engine,
        engine_version="1",
        evidence=[
            Evidence(
                block_ids=[b.id for b in blocks],
                quote=blocks[-1].text if blocks else None,
                location=blocks[-1].location if blocks else None,
            )
        ],
    )


def scalar_fields(schema: DocSchema) -> list[FieldSpec]:
    """Fields an engine without AI may read: not tables, not questions of meaning."""
    return [f for f in schema.fields if f.type is not FieldType.table and not f.semantic and f.labels]


def period_from(candidates: list[Candidate]) -> Period:
    found = {
        c.field: c.value
        for c in candidates
        if c.field in {"period_start", "period_end"} and isinstance(c.value, str)
    }
    if len(found) == 2:
        start, end = date.fromisoformat(found["period_start"]), date.fromisoformat(found["period_end"])
        return (start, end) if start <= end else None
    return None


def not_asked(engine: Engine, schema: DocSchema, reason: str, asked: set[str] | None = None) -> EngineRun:
    """An engine run that asked nothing: every field (or every field outside `asked`) skipped for `reason`."""
    return EngineRun(
        engine=engine, skipped={f.name: reason for f in schema.fields if asked is None or f.name not in asked}
    )
