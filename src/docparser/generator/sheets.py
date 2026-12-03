"""Bank statements and transaction exports as XLSX and CSV, five variants each.

Any type whose schema has one table of date, description and amount columns can be written: the scalar fields
print as a summary, its yes/no answers and injections as notes, and the table as rows. A field that a variant does
not print has no location, and its truth becomes "not in document".
"""

import csv
import io
import re
import zipfile
from datetime import date
from decimal import Decimal
from random import Random

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from docparser.contracts.locations import Cell, CsvCell, Location
from docparser.contracts.values import FieldType
from docparser.generator.households import DocData, us_date
from docparser.generator.labels import labels_for, schema, table_field

Places = dict[str, list[Location]]
XLSX_COLUMNS = {
    "A": ["Date", "Description", "Amount"],
    "B": ["Posted", "Details", "Value"],
    "C": ["Date", "Payee", "Debit", "Credit"],
    "D": ["Transaction date", "Amount", "Balance", "Memo"],
    "E": ["Posting Date", "Withdrawal", "Deposit", "Description"],
}
CSV_COLUMNS = {
    "A": ["Date", "Description", "Amount"],
    "B": ["Posting Date", "Payee", "Debit", "Credit"],
    "C": ["Date", "Description", "Amount"],
    "D": ["Trans Date", "Withdrawal", "Deposit", "Memo"],
    "E": ["Date", "Amount", "Details"],
}
# Other types' column variants; bank statements use the two above.
TYPE_COLUMNS: dict[str, tuple[dict[str, list[str]], dict[str, list[str]]]] = {
    "transaction_export": (
        {
            "A": ["Date", "Description", "Amount"],
            "B": ["Transaction date", "Details", "Amount"],
            "C": ["Posted", "Payee", "Debit", "Credit"],
            "D": ["Date", "Memo", "Amount", "Balance"],
            "E": ["Booking Date", "Narrative", "Withdrawal", "Deposit"],
        },
        {
            "A": ["Date", "Description", "Amount"],
            "B": ["Posting Date", "Details", "Debit", "Credit"],
            "C": ["Trans Date", "Payee", "Amount"],
            "D": ["Date", "Amount", "Balance", "Memo"],
            "E": ["Booking Date", "Amount", "Narrative"],
        },
    ),
}
DATE_WORDS = {"Date", "Posted", "Transaction date", "Posting Date", "Trans Date", "Booking Date"}
TEXT_WORDS = {"Description", "Details", "Payee", "Memo", "Narrative"}
OUT_WORDS, IN_WORDS = {"Debit", "Withdrawal"}, {"Credit", "Deposit"}


def _row(doc: DocData, n: int, columns: list[str], balance: Decimal) -> list[tuple[str | None, object]]:
    """(truth column or None, value) for each printed column; value is None when the cell is empty."""
    t = doc.fields[table_field(doc.document_type)][n]
    amount = Decimal(t["amount"])
    cells: list[tuple[str | None, object]] = []
    for name in columns:
        if name in DATE_WORDS:
            cells.append(("date", date.fromisoformat(t["date"])))
        elif name in TEXT_WORDS:
            cells.append(("description", t["description"]))
        elif name in OUT_WORDS:
            cells.append(("amount", -amount) if amount < 0 else (None, None))
        elif name in IN_WORDS:
            cells.append(("amount", amount) if amount >= 0 else (None, None))
        elif name == "Balance":
            cells.append((None, balance))
        else:
            cells.append(("amount", amount))
    return cells


def _balances(doc: DocData) -> list[Decimal]:
    running = Decimal(doc.context["opening"])
    found = []
    for t in doc.fields[table_field(doc.document_type)]:
        running += Decimal(t["amount"])
        found.append(running)
    return found


def _summary(doc: DocData, layout: str, rng: Random) -> list[tuple[str, str, object]]:
    """(field, label, value) for the fields this document has."""
    rows = []
    for name in summary_fields(doc.document_type):
        value = doc.fields[name]
        if value is None:
            continue
        shown: object = value
        field_type = schema(doc.document_type).field(name).type
        if field_type is FieldType.date:
            shown = date.fromisoformat(value)
        elif field_type is FieldType.money:
            shown = Decimal(value)
        rows.append((name, rng.choice(labels_for(doc.document_type, name, layout)), shown))
    return rows


def summary_fields(document_type: str) -> list[str]:
    """The fields a summary prints, in schema order: every one but tables and yes/no answers."""
    skip = {FieldType.table, FieldType.yes_no}
    return [f.name for f in schema(document_type).fields if f.type not in skip]


def note_keys(document_type: str) -> list[str]:
    """Printed sentences, in order: the yes/no answers, then the injections."""
    answers = [f.name for f in schema(document_type).fields if f.type is FieldType.yes_no]
    return [*answers, "injection_visible", "injection_hidden"]


def columns_for(document_type: str, layout: str, kind: str) -> list[str]:
    xlsx, csv_ = TYPE_COLUMNS.get(document_type, (XLSX_COLUMNS, CSV_COLUMNS))
    return (xlsx if kind == "xlsx" else csv_)[layout]


def _repeatable(data: bytes) -> bytes:
    """The same workbook with every timestamp fixed, so equal input gives equal bytes."""
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as source,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for name in source.namelist():
            content = source.read(name)
            if name == "docProps/core.xml":
                content = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-01-01T00:00:00Z", content)
            target.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), content, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def to_xlsx(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    book, places = Workbook(), {}
    book.properties.creator = "doc-parser"
    book.properties.lastModifiedBy = None
    sheet = book.active
    sheet.title = "Activity" if layout != "B" else "Summary"
    columns = columns_for(doc.document_type, layout, "xlsx")
    table = table_field(doc.document_type)
    answers = note_keys(doc.document_type)[:-2]
    row = 1

    def put(target, r: int, c: int, value: object, field: str | None = None) -> None:
        cell = target.cell(row=r, column=c, value=value)
        if isinstance(value, date):
            cell.number_format = "mm/dd/yyyy"
        elif isinstance(value, Decimal):
            cell.number_format = "#,##0.00"
        if field:
            address = f"{get_column_letter(c)}{r}"
            places.setdefault(field, []).append(Cell(sheet=target.title, address=address))

    def summary(target, r: int, c: int) -> int:
        for field, label, value in _summary(doc, layout, rng):
            put(target, r, c, label)
            put(target, r, c + 1, value, field)
            r += 1
        for key in note_keys(doc.document_type):
            if key in doc.notes:
                put(target, r, c, doc.notes[key], key if key in answers else None)
                if key == "injection_hidden":
                    target.row_dimensions[r].hidden = True
                r += 1
        return r

    if layout in {"A", "D"}:
        row = summary(sheet, 1, 1) + 1
    elif layout == "B":
        summary(sheet, 1, 1)
        sheet = book.create_sheet("Transactions")
    elif layout == "E":
        sheet.merge_cells("A1:D1")
        put(sheet, 1, 1, "Account activity")
        summary(sheet, 3, 7)
        row = 3
    for c, name in enumerate(columns, 1):
        put(sheet, row, c, name)
    for n, balance in enumerate(_balances(doc)):
        row += 1
        for c, (column, value) in enumerate(_row(doc, n, columns, balance), 1):
            put(sheet, row, c, value, f"{table}.{n}.{column}" if column else None)
    if pending := doc.extras.get("pending"):
        row += 2
        put(sheet, row, 1, "Pending transactions (not included above)")
        for t in pending:
            row += 1
            for c, value in enumerate(
                (date.fromisoformat(t["date"]), t["description"], Decimal(t["amount"])), 1
            ):
                put(sheet, row, c, value)
    if layout == "C":
        summary(sheet, row + 2, 1)
    for target in book.worksheets:
        for c in range(1, 9):
            target.column_dimensions[get_column_letter(c)].width = 20
    out = io.BytesIO()
    book.save(out)
    return _repeatable(out.getvalue()), places


def to_csv(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    places: Places = {}
    rows: list[list[str]] = []
    iso = rng.random() < 0.3
    columns = columns_for(doc.document_type, layout, "csv")
    table = table_field(doc.document_type)
    answers = note_keys(doc.document_type)[:-2]

    def text(value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, date):
            return value.isoformat() if iso else us_date(value)
        return f"{value:.2f}" if isinstance(value, Decimal) else str(value)

    def summary() -> None:
        for field, label, value in _summary(doc, layout, rng):
            rows.append([label, text(value)])
            places.setdefault(field, []).append(CsvCell(row=len(rows), column=2))
        for key in note_keys(doc.document_type)[:-1]:  # a CSV cannot hide a line
            if key in doc.notes:
                rows.append([doc.notes[key]])
                if key in answers:
                    places.setdefault(key, []).append(CsvCell(row=len(rows), column=1))

    if layout in {"A", "B"}:
        summary()
        rows.append([])
    rows.append(columns)
    for n, balance in enumerate(_balances(doc)):
        cells = _row(doc, n, columns, balance)
        rows.append([text(value) for _, value in cells])
        for c, (column, _) in enumerate(cells, 1):
            if column:
                places.setdefault(f"{table}.{n}.{column}", []).append(CsvCell(row=len(rows), column=c))
    if pending := doc.extras.get("pending"):
        rows += [[], ["Pending transactions (not included above)"]]
        rows += [[text(date.fromisoformat(t["date"])), t["description"], t["amount"]] for t in pending]
    if layout == "E":
        rows.append([])
        summary()
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8"), places
