"""DOCX in document order: paragraphs with their section heading, and tables. Hidden runs are flagged. Pictures are
not read (no OCR here): their count is the warning image_not_read:<n>, so nothing is reported absent.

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


def _style_says(style, attribute: str):
    """A font setting from a style or the styles it is based on."""
    while style is not None:
        value = getattr(style.font, attribute, None)
        if value is not None:
            return value
        style = style.base_style
    return None


def _run_hidden(run, paragraph: DocxParagraph) -> bool:
    """Hidden on the run or through its styles, white, or under 4 points."""
    font = run.font
    hidden = font.hidden
    if hidden is None:
        hidden = _style_says(run.style, "hidden") or _style_says(paragraph.style, "hidden")
    if hidden:
        return True
    size = font.size or _style_says(run.style, "size") or _style_says(paragraph.style, "size")
    if size is not None and size.pt < 4:
        return True
    try:
        colour = font.color.rgb if font.color is not None and font.color.type is not None else None
    except (AttributeError, ValueError):
        colour = None
    return colour is not None and str(colour).upper() == "FFFFFF"


def _split(paragraph: DocxParagraph) -> tuple[str, str]:
    """(visible text, hidden text) of a paragraph."""
    visible, hidden = [], []
    for run in paragraph.runs:
        (hidden if _run_hidden(run, paragraph) else visible).append(run.text)
    return " ".join("".join(visible).split()), " ".join("".join(hidden).split())


def _images(document) -> list[str]:
    """image_not_read:<n> for the pictures in the body (drawings and legacy VML pictures), whose text is never read."""
    body = document.element.body
    found = sum(1 for _ in body.iter(f"{W}drawing")) + sum(1 for _ in body.iter(f"{W}pict"))
    return [f"image_not_read:{found}"] if found else []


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
        warnings=(["hidden_content"] if any(b.hidden for b in blocks) else []) + _images(document),
        parser_versions={"python-docx": version("python-docx")},
    )
