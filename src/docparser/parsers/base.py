"""Turn an inspected file into the canonical document, choosing the parser by media type.

Parsers read only. They never execute formulas, macros, scripts or entities, and never log document text.
"""

import re
from collections.abc import Callable

from docparser.contracts.document import Block, CanonicalDocument, Table
from docparser.contracts.values import FieldType, normalize
from docparser.intake.inspect import DOCX, XLSX, Inspected

Grid = dict[tuple[int, int], Block]  # (row, column) from 1
_TOTAL = re.compile(r"\b(total|subtotal|balance|sum)\b", re.IGNORECASE)


def parse(inspected: Inspected, *, ocr: bool = True) -> CanonicalDocument:
    """`ocr=False` leaves scans and photos unread (marked needs_ocr), as phase 1 did: the layer comparison needs it."""
    from docparser.parsers import csv as csv_parser
    from docparser.parsers import tree, xlsx

    readers: dict[str, Callable[[Inspected], CanonicalDocument]] = {
        XLSX: xlsx.parse_xlsx,
        "text/csv": csv_parser.parse_csv,
        "application/json": tree.parse_json,
        "application/xml": tree.parse_xml,
    }
    if inspected.media_type == "application/pdf":
        from docparser.parsers.pdf import parse_pdf

        return parse_pdf(inspected, ocr=ocr)
    if inspected.media_type == DOCX:
        from docparser.parsers.docx import parse_docx

        return parse_docx(inspected)
    if inspected.media_type in {"text/html", "text/markdown", "text/plain"}:
        from docparser.parsers.markup import parse_markup

        return parse_markup(inspected)
    if inspected.media_type.startswith("image/"):
        from docparser.parsers.ocr import parse_image

        return parse_image(inspected, ocr=ocr)
    return readers[inspected.media_type](inspected)


def kind_of(block: Block) -> str:
    """date, number or text: what a cell holds, from its typed value or its printed text."""
    if block.value is not None and re.fullmatch(r"\d{4}-\d{2}-\d{2}", block.value):
        return "date"
    if block.value is not None and re.fullmatch(r"-?\d+(\.\d+)?", block.value):
        return "number"
    if normalize(FieldType.date, block.text):
        return "date"
    if normalize(FieldType.money, block.text) is not None:
        return "number"
    if _AMOUNT_SHAPED.fullmatch(block.text.strip()):
        return "number"  # an amount OCR garbled ("$229,85"): unreadable, but still an amount column's cell
    return "text"


_AMOUNT_SHAPED = re.compile(r"[($-]?\$?\d[\d.,]*[.,]\d{2}\)?-?")


def _label_like(block: Block) -> bool:
    text = block.text.strip()
    return bool(re.search(r"[A-Za-z]", text)) and len(text) <= 40 and kind_of(block) == "text"


def _runs(columns: list[int]) -> list[list[int]]:
    """Columns split where at least one empty column lies between them."""
    runs: list[list[int]] = []
    for c in sorted(columns):
        if runs and c == runs[-1][-1] + 1:
            runs[-1].append(c)
        else:
            runs.append([c])
    return runs


def find_tables(grid: Grid, prefix: str) -> list[Table]:
    """A header row of labels, then rows whose cells keep their column's type. One blank row does not end a table;
    two do, and so does a row that breaks the types (a total, a new heading)."""
    if not grid:
        return []
    last = max(r for r, _ in grid)
    used: set[tuple[int, int]] = set()
    tables: list[Table] = []
    for r in sorted({r for r, _ in grid}):
        for run in _runs([c for rr, c in grid if rr == r]):
            header = [grid[r, c] for c in run]
            if len(run) < 2 or (r, run[0]) in used or not all(_label_like(b) for b in header):
                continue
            rows = _data_rows(grid, r, run, last)
            if len(rows) < 2:
                continue
            for row in rows:
                used.update((row, c) for c in run)
            tables.append(
                Table(
                    id=f"{prefix}t{len(tables) + 1}",
                    header=[b.id for b in header],
                    rows=[[grid[row, c].id if (row, c) in grid else None for c in run] for row in rows],
                )
            )
    return tables


def _data_rows(grid: Grid, header_row: int, run: list[int], last: int) -> list[int]:
    low, high = run[0], run[-1]
    types: dict[int, str] = {}
    rows: list[int] = []
    filled: list[list[int]] = []
    blanks = 0
    for r in range(header_row + 1, last + 1):
        cells = {c: grid[r, c] for c in range(low - 1, high + 2) if (r, c) in grid}
        if not cells:
            blanks += 1
            if blanks > 1:
                break
            continue
        if any(c not in run for c in cells):
            break
        found = {c: kind_of(b) for c, b in cells.items()}
        always = set.intersection(*(set(seen) for seen in filled)) if filled else set()
        if always - set(cells) and any(_TOTAL.search(b.text) for b in cells.values()):
            break  # a total or balance line under the table, not a row of it
        if not types:
            if all(k == "text" for k in found.values()):
                break
            types = dict(found)
        elif any(types.get(c, k) not in (k, "text") for c, k in found.items()):
            break
        for c, k in found.items():
            types.setdefault(c, k)
        rows.append(r)
        filled.append(list(cells))
        blanks = 0
    return rows
