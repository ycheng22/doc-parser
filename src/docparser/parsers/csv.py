"""CSV: delimiter and encoding detected, one block per non-empty cell. Cells are text; nothing is evaluated."""

import csv
import io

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
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=1,
        blocks=blocks,
        tables=find_tables(grid, ""),
        warnings=[f"delimiter:{'tab' if delimiter == chr(9) else delimiter}"],
        parser_versions={"csv": "stdlib"},
    )
