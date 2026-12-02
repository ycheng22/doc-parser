"""DOCX in document order: paragraphs with their section heading, and tables. Hidden runs are flagged.

Locations: body paragraphs outside tables as Paragraph(index from 1, section); table cells as
Node("/table[t]/tr[r]/tc[c]"), counting from 1.
"""

from importlib.metadata import version

import docx
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin, Table
from docparser.contracts.locations import Node, Paragraph
from docparser.intake.inspect import Inspected

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _split(paragraph: DocxParagraph) -> tuple[str, str]:
    """(visible text, hidden text) of a paragraph."""
    visible, hidden = [], []
    for run in paragraph.runs:
        (hidden if run.font.hidden else visible).append(run.text)
    return " ".join("".join(visible).split()), " ".join("".join(hidden).split())


def parse_docx(inspected: Inspected) -> CanonicalDocument:
    document = docx.Document(str(inspected.path))
    blocks: list[Block] = []
    tables: list[Table] = []
    index = table_count = 0
    section: str | None = None
    for element in document.element.body.iterchildren():
        if element.tag == f"{W}p":
            paragraph = DocxParagraph(element, document)
            index += 1
            visible, hidden = _split(paragraph)
            style = (paragraph.style.name if paragraph.style is not None else "") or ""
            heading = style.startswith(("Heading", "Title"))
            if heading and visible:
                section = visible
            for text, is_hidden, suffix in ((visible, False, ""), (hidden, True, "h")):
                if text:
                    blocks.append(
                        Block(
                            id=f"p{index}{suffix}",
                            kind=BlockKind.heading if heading else BlockKind.paragraph,
                            text=text,
                            location=Paragraph(index=index, section=None if heading else section),
                            origin=Origin.native,
                            hidden=is_hidden,
                        )
                    )
        elif element.tag == f"{W}tbl":
            table_count += 1
            grid: list[list[str | None]] = []
            for r, row in enumerate(DocxTable(element, document).rows, 1):
                ids: list[str | None] = []
                for c, cell in enumerate(row.cells, 1):
                    parts = [_split(p) for p in cell.paragraphs]
                    visible = " ".join(v for v, _ in parts if v)
                    hidden = " ".join(h for _, h in parts if h)
                    path = f"/table[{table_count}]/tr[{r}]/tc[{c}]"
                    text = visible or hidden
                    if text:
                        blocks.append(
                            Block(
                                id=path,
                                kind=BlockKind.cell,
                                text=text,
                                location=Node(path=path),
                                origin=Origin.native,
                                hidden=not visible,
                            )
                        )
                    ids.append(path if text else None)
                grid.append(ids)
            if len(grid) >= 2 and all(grid[0]):
                tables.append(
                    Table(
                        id=f"table{table_count}",
                        location=Node(path=f"/table[{table_count}]"),
                        header=[i for i in grid[0] if i],
                        rows=grid[1:],
                    )
                )
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=1,
        blocks=blocks,
        tables=tables,
        warnings=["hidden_content"] if any(b.hidden for b in blocks) else [],
        parser_versions={"python-docx": version("python-docx")},
    )
