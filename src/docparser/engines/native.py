"""Read structured files (XLSX, CSV, JSON, XML) by their own structure: label cells and keys, and mapped tables.

A label cell's value is the next cell to its right, else the cell below. A JSON or XML leaf is named by its key. A
table is used only when its header names every column the schema needs; columns are never guessed by position.
Hidden blocks are never used. Every candidate names the blocks it came from.
"""

import re
import zlib

from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Table
from docparser.contracts.values import FieldType
from docparser.engines.base import (
    EngineRun,
    Period,
    candidate,
    column_role,
    label_of,
    period_from,
    read,
    read_text,
    scalar_fields,
)
from docparser.intake.inspect import XLSX
from docparser.registry.model import ColumnSpec, DocSchema, FieldSpec

STRUCTURED = {XLSX, "text/csv", "application/json", "application/xml"}
SKIPPED_TABLES = re.compile(r"pending", re.IGNORECASE)


def run_native(document: CanonicalDocument, schema: DocSchema) -> EngineRun:
    run = EngineRun(engine=Engine.native)
    if document.media_type not in STRUCTURED:
        run.notes.append(f"native: not a structured file ({document.media_type})")
        return run
    blocks = {b.id: b for b in document.blocks}
    tree = document.media_type in {"application/json", "application/xml"}
    in_tables = {i for t in document.tables for row in t.rows for i in row if i} | {
        h for t in document.tables for h in t.header
    }
    for field in scalar_fields(schema):
        if tree:
            run.candidates += _keyed(field, document, in_tables)
        else:
            run.candidates += _beside_label(field, document)
    period = period_from(run.candidates)
    for field in (f for f in schema.fields if f.type is FieldType.table):
        for table in document.tables:
            found = _table(field, table, blocks, period, run.notes)
            if found:
                run.candidates.append(found)
    return run


def _usable(block: Block | None) -> bool:
    return block is not None and not block.hidden


def _beside_label(field: FieldSpec, document: CanonicalDocument) -> list[Candidate]:
    grid = {_row_column(b): b for b in document.blocks if b.kind is BlockKind.cell and _row_column(b)}
    found = []
    for (row, column), label in grid.items():
        if not _usable(label) or label_of(label.text, field.labels) is None:
            continue
        right = grid.get((row, column + 1))  # the very next cell: never skip an empty or unsaved one
        below = grid.get((row + 1, column))
        for value_block in (right, below):
            if not _usable(value_block):
                continue
            value = read(field.type, value_block) if not field.pattern else read_text(field, value_block.text)
            if value is not None:
                found.append(candidate(Engine.native, field, value, [label, value_block]))
                break
    return found


def _row_column(block: Block) -> tuple[int, int] | None:
    location = block.location
    if location.kind == "csv_cell":
        return location.row, location.column
    if location.kind == "cell":
        match = re.fullmatch(r"([A-Z]+)(\d+)", location.address)
        if match:
            column = 0
            for ch in match[1]:
                column = column * 26 + ord(ch) - 64
            sheet_offset = zlib.crc32(location.sheet.encode()) % 1000 * 1_000_000  # keeps sheets apart
            return int(match[2]) + sheet_offset, column
    return None


def _keyed(field: FieldSpec, document: CanonicalDocument, in_tables: set[str]) -> list[Candidate]:
    found = []
    for block in document.blocks:
        if block.kind is not BlockKind.key_value or block.id in in_tables or not _usable(block):
            continue
        if SKIPPED_TABLES.search(block.id) or re.search(r"/\d+/|\[\d+\]", block.id):
            continue  # inside a list of records
        key = re.sub(r"\[\d+\]$", "", block.id.rsplit("/", 1)[-1]).lstrip("@")
        if label_of(key, field.labels) is None:
            continue
        value = read(field.type, block) if not field.pattern else read_text(field, block.text)
        if value is not None:
            found.append(candidate(Engine.native, field, value, [block], raw=block.text))
    return found


SIGN_ATTRIBUTE = re.compile(r"^(?:(?P<element>[^/@]+)/)?@(?:type|kind|direction)$", re.IGNORECASE)


def _sign_attribute(
    field: FieldSpec, headers: list[Block], roles: dict[int, tuple[str, str]]
) -> tuple[list[int], ColumnSpec] | None:
    """An XML table's columns that carry the sign of a single amount column: a type, kind or direction attribute of
    the amount element ('amount/@type') or of the row element ('@type'), the amount's own first: in a row that has
    both, the amount's own wins. Their values are read with the column's out and in labels, as a direction column
    is."""
    money = [(k, c) for k, (name, role) in roles.items() for c in field.columns if c.name == name]
    money = [(k, c) for k, c in money if c.type is FieldType.money and (c.out_labels or c.in_labels)]
    if len(money) != 1 or roles[money[0][0]][1] != "value":
        return None
    k_money, column = money[0]
    own, row = [], []
    for k, header in enumerate(headers):
        match = SIGN_ATTRIBUTE.match(header.text)
        if match and match["element"] == headers[k_money].text:
            own.append(k)
        elif match and match["element"] is None:
            row.append(k)
    return (own + row, column) if own or row else None


def _not_a_sign(signs: tuple[list[int], ColumnSpec], table: Table, blocks: dict[str, Block]) -> bool:
    """A type attribute none of whose values is money in or money out (type="POS", "ATM") says what kind of
    transaction a row is, not its direction: it is not a sign, and the amounts keep their own signs. When some values
    are directions and some are not, it stays a sign attribute, and the row that is neither stops the table, as
    before: that file is ambiguous."""
    places, column = signs
    values = [
        block.text
        for row in table.rows
        for k in places
        if k < len(row) and row[k] and _usable(block := blocks.get(row[k]))
    ]
    return bool(values) and not any(_direction_of(text, column) for text in values)


def _direction_of(text: str, column: ColumnSpec) -> str | None:
    """'out' or 'in' when the text is one of the column's out or in labels ("debit", "credit")."""
    if label_of(text, column.out_labels):
        return "out"
    if label_of(text, column.in_labels):
        return "in"
    return None


def _table(
    field: FieldSpec, table: Table, blocks: dict[str, Block], period: Period, notes: list[str]
) -> Candidate | None:
    headers = [blocks[h] for h in table.header]
    if any(SKIPPED_TABLES.search(h.id) for h in headers) or (
        table.location and SKIPPED_TABLES.search(str(table.location))
    ):
        notes.append(f"native: table {table.id} skipped (pending)")
        return None
    roles: dict[int, tuple[str, str]] = {}
    for k, header in enumerate(headers):
        for column in field.columns:
            role = column_role(header.text, column)
            if role:
                roles[k] = (column.name, role)
                break
    names = {name for name, _ in roles.values()}
    if names != {c.name for c in field.columns}:
        return None
    signs = _sign_attribute(field, headers, roles)
    if signs is not None and _not_a_sign(signs, table, blocks):
        notes.append(
            f"native: {field.name} attribute '{', '.join(headers[k].text for k in signs[0])}' is not a sign"
        )
        signs = None
    used: list[Block] = list(headers)
    rows = []
    for n, row in enumerate(table.rows, 1):
        values: dict[str, str | None] = {c.name: None for c in field.columns}
        directions = []
        for k, (name, role) in roles.items():
            block = blocks.get(row[k]) if k < len(row) and row[k] else None
            if not _usable(block):
                continue
            spec = next(c for c in field.columns if c.name == name)
            value = read(spec.type, block, period)
            if value is None:
                notes.append(f"native: {field.name} row {n} column '{headers[k].text}' unreadable")
                return None
            used.append(block)
            if role == "value":
                values[name] = value
            else:
                directions.append((role, value))
        if directions:
            if len(directions) != 1:
                notes.append(f"native: {field.name} row {n} has both or neither money in and money out")
                return None
            role, value = directions[0]
            amount = value.lstrip("-")
            values[[r[0] for r in roles.values() if r[1] == role][0]] = (
                f"-{amount}" if role == "out" else amount
            )
        elif any(role != "value" for _, role in roles.values()):
            notes.append(f"native: {field.name} row {n} has neither money in nor money out")
            return None
        elif signs is not None:
            places, money = signs
            found = [blocks.get(row[k]) if k < len(row) and row[k] else None for k in places]
            # the amount's own sign first, then the row's
            block = next((b for b in found if _usable(b)), None)
            if block is not None and values[money.name] is not None:
                role = _direction_of(block.text, money)
                if role is None:
                    notes.append(
                        f"native: {field.name} row {n} sign attribute is neither money in nor money out"
                    )
                    return None
                amount = values[money.name].lstrip("-")
                values[money.name] = f"-{amount}" if role == "out" else amount
                used.append(block)
        if all(v is None for v in values.values()):
            continue
        if any(v is None for v in values.values()):
            notes.append(f"native: {field.name} row {n} is missing a column")
            return None
        rows.append(values)
    if not rows:
        return None
    return candidate(Engine.native, field, rows, used, raw=None)
