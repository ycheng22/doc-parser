"""CSV: delimiter and encoding detected, one block per non-empty cell. Cells are text; nothing is evaluated."""

import csv
import io
import re
from decimal import Decimal

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin
from docparser.contracts.locations import CsvCell
from docparser.intake.inspect import Inspected, Reason, Rejected, decode_text
from docparser.parsers.base import Grid, find_tables

DELIMITERS = ",;\t|"
csv.field_size_limit(10 * 1024 * 1024)  # one cell may be long; the file is already under the size limit


def _delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=DELIMITERS).delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in DELIMITERS}
        return max(counts, key=counts.get) if any(counts.values()) else ","


_AMOUNT = re.compile(r"[-+(]?\$?\s?(?P<n>[0-9][0-9.,]*)\)?-?")
_COMMA_DECIMAL = re.compile(r"[0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{1,2}|[0-9]+,[0-9]{1,2}")
_DOT_DECIMAL = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{1,2}|[0-9]+\.[0-9]{1,2}")
_THOUSANDS_ONLY = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+")


def _decimal_commas(grid: Grid, delimiter: str) -> list[str]:
    """Where commas do not separate cells, a column may write 12,40 for 12.40. Decided per column from all its
    amounts: a decimal comma anywhere and no decimal point makes the column decimal-comma, and its cells get a
    typed value. A column whose only commas could be either (1,500) is not guessed: its cells get the empty value,
    which engines read as unreadable, and a warning names the column."""
    if delimiter == ",":
        return []
    warnings = []
    for column in sorted({c for _, c in grid}):
        amounts = {
            (r, c): m["n"] for (r, c), b in grid.items() if c == column and (m := _AMOUNT.fullmatch(b.text))
        }
        comma = any(_COMMA_DECIMAL.fullmatch(n) for n in amounts.values())
        dot = any(_DOT_DECIMAL.fullmatch(n) for n in amounts.values())
        if comma and not dot:
            for key, n in amounts.items():
                block = grid[key]
                amount = Decimal(n.replace(".", "").replace(",", ".")).normalize()
                negative = block.text.startswith(("-", "(")) or block.text.endswith("-")
                block.value = f"{-amount if negative and amount else amount:f}"
        elif not comma and not dot and any(_THOUSANDS_ONLY.fullmatch(n) for n in amounts.values()):
            for key, n in amounts.items():
                if "," in n:
                    grid[key].value = ""
            warnings.append(f"decimal_comma_unclear:C{column}")
    return warnings


def parse_csv(inspected: Inspected) -> CanonicalDocument:
    text = decode_text(inspected.path.read_bytes())
    if text is None:
        raise Rejected(Reason.corrupt, "the file is not readable text")
    delimiter = _delimiter(text)
    blocks: list[Block] = []
    grid: Grid = {}
    for r, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), 1):
        for c, value in enumerate(row, 1):
            if not value.strip():
                continue
            block = Block(
                id=f"R{r}C{c}",
                kind=BlockKind.cell,
                text=value.strip(),
                location=CsvCell(row=r, column=c),
                origin=Origin.native,
            )
            blocks.append(block)
            grid[r, c] = block
    unclear = _decimal_commas(grid, delimiter)
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=1,
        blocks=blocks,
        tables=find_tables(grid, ""),
        warnings=[f"delimiter:{'tab' if delimiter == chr(9) else delimiter}", *unclear],
        parser_versions={"csv": "stdlib"},
    )
