"""PDF text: words, lines and cells (parts of a line split by wide gaps), each with its box on the page.

A word is hidden when its colour is close to what lies under it, when it is under 4 points tall, or when it is off the
page. A page needs OCR when it has an image and no visible words, or when over 20% of its characters are unmapped or
private-use. Tables come from aligned columns under a row of labels, with or without ruling lines.
"""

import statistics
from importlib.metadata import version

import pdfplumber
import pypdfium2

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin, Table
from docparser.contracts.locations import PageBox
from docparser.intake.inspect import Inspected
from docparser.parsers.base import Grid, _data_rows, _label_like, kind_of
from docparser.pdfium import LOCK

MIN_POINTS = 4.0
SAME_COLOUR = 0.12  # RGB distance, each channel 0..1
GARBLED_SHARE = 0.2


def _rgb(colour: object) -> tuple[float, float, float] | None:
    if colour is None:
        return None
    values = [float(v) for v in colour] if isinstance(colour, list | tuple) else [float(colour)]
    if len(values) == 1:
        return (values[0],) * 3
    if len(values) == 3:
        return values[0], values[1], values[2]
    if len(values) == 4:
        c, m, y, k = values
        return (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    return None


def _garbled(text: str) -> bool:
    return text.startswith("(cid:") or any(0xE000 <= ord(ch) <= 0xF8FF for ch in text)


def _box(page_number: int, item: dict, width: float, height: float) -> PageBox:
    return PageBox(
        page=page_number,
        x0=max(0.0, item["x0"] / width),
        y0=max(0.0, item["top"] / height),
        x1=min(1.0, item["x1"] / width),
        y1=min(1.0, item["bottom"] / height),
    )


def _background(word: dict, fills: list[dict]) -> tuple[float, float, float]:
    cx, cy = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
    under = [f for f in fills if f["x0"] <= cx <= f["x1"] and f["top"] <= cy <= f["bottom"]]
    return (
        _rgb(under[-1].get("non_stroking_color"))
        if under and _rgb(under[-1].get("non_stroking_color"))
        else (1.0, 1.0, 1.0)
    )


def _is_hidden(word: dict, fills: list[dict], width: float, height: float) -> bool:
    if word["x1"] <= 0 or word["x0"] >= width or word["bottom"] <= 0 or word["top"] >= height:
        return True
    if word.get("size", MIN_POINTS) < MIN_POINTS:
        return True
    ink = _rgb(word.get("non_stroking_color")) or (0.0, 0.0, 0.0)
    paper = _background(word, fills)
    return max(abs(a - b) for a, b in zip(ink, paper, strict=True)) < SAME_COLOUR


def _lines(words: list[dict]) -> list[list[dict]]:
    """Words sharing a baseline, left to right; hidden and visible words never share a line."""
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (round(w["bottom"], 1), w["x0"])):
        for line in lines:
            first = line[0]
            if first["hidden"] == word["hidden"] and abs(first["bottom"] - word["bottom"]) <= max(
                1.5, 0.25 * first["size"]
            ):
                line.append(word)
                break
        else:
            lines.append([word])
    for line in lines:
        line.sort(key=lambda w: w["x0"])
    return sorted(lines, key=lambda line: (line[0]["top"], line[0]["x0"]))


def _cells(line: list[dict]) -> list[list[dict]]:
    """A line split where the gap between words is wider than about one character."""
    parts = [[line[0]]]
    for previous, word in zip(line, line[1:], strict=False):
        gap = word["x0"] - previous["x1"]
        if gap > 0.8 * max(previous["size"], word["size"]):
            parts.append([word])
        else:
            parts[-1].append(word)
    return parts


def _merge(items: list[dict]) -> dict:
    return {
        "x0": min(i["x0"] for i in items),
        "x1": max(i["x1"] for i in items),
        "top": min(i["top"] for i in items),
        "bottom": max(i["bottom"] for i in items),
    }


RENDER_DPI = 150
MIN_CONTRAST = 40  # of 255: less than this inside a word's box and no one can see it


def _ink(path, index: int):
    """The page rendered in grey, as PDFium draws it: text in invisible mode, covered by a box later, or in the
    colour of what lies under it leaves no contrast."""
    with LOCK:
        document = pypdfium2.PdfDocument(path)
        try:
            image = document[index].render(scale=RENDER_DPI / 72, grayscale=True).to_numpy()
        finally:
            document.close()
    return image if image.ndim == 2 else image[..., 0]


def _has_ink(word: dict, ink) -> bool:
    scale = RENDER_DPI / 72
    height, width = ink.shape[:2]
    x0, x1 = max(0, int(word["x0"] * scale)), min(width, int(word["x1"] * scale) + 1)
    y0, y1 = max(0, int(word["top"] * scale)), min(height, int(word["bottom"] * scale) + 1)
    if x1 <= x0 or y1 <= y0:
        return False
    box = ink[y0:y1, x0:x1]
    return int(box.max()) - int(box.min()) >= MIN_CONTRAST


def parse_pdf(inspected: Inspected) -> CanonicalDocument:
    blocks: list[Block] = []
    tables: list[Table] = []
    warnings: list[str] = []
    with pdfplumber.open(inspected.path) as pdf:
        pages = len(pdf.pages)
        for number, page in enumerate(pdf.pages, 1):
            width, height = float(page.width), float(page.height)
            words = page.extract_words(extra_attrs=["size", "non_stroking_color"], keep_blank_chars=False)
            fills = [r for r in page.rects if r.get("fill")]
            ink = _ink(inspected.path, number - 1)
            for word in words:
                word["hidden"] = _is_hidden(word, fills, width, height) or not _has_ink(word, ink)
            visible = [w for w in words if not w["hidden"]]
            characters = [c["text"] for c in page.chars if c["text"].strip()]
            garbled = sum(_garbled(c) for c in characters)
            if (not visible and page.images) or (characters and garbled / len(characters) > GARBLED_SHARE):
                warnings.append(f"needs_ocr:{number}")
                continue
            page_blocks, page_tables = _page(number, words, width, height)
            blocks += page_blocks
            tables += page_tables
    if any(b.hidden for b in blocks):
        warnings.insert(0, "hidden_content")
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=pages,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
        parser_versions={"pdfplumber": version("pdfplumber")},
    )


def _page(number: int, words: list[dict], width: float, height: float) -> tuple[list[Block], list[Table]]:
    blocks: list[Block] = []
    lines = _lines(words)
    line_cells: list[list[Block]] = []
    for n, line in enumerate(lines, 1):
        hidden = line[0]["hidden"]
        word_ids = []
        for word in line:
            block = Block(
                id=f"p{number}w{len(blocks) + 1}",
                kind=BlockKind.word,
                text=word["text"],
                location=_box(number, word, width, height),
                origin=Origin.native,
                hidden=hidden,
            )
            blocks.append(block)
            word_ids.append(block.id)
        line_block = Block(
            id=f"p{number}l{n}",
            kind=BlockKind.line,
            text=" ".join(w["text"] for w in line),
            location=_box(number, _merge(line), width, height),
            origin=Origin.native,
            hidden=hidden,
        )
        blocks.append(line_block)
        cells = []
        for k, part in enumerate(_cells(line), 1):
            cell = Block(
                id=f"p{number}l{n}c{k}",
                kind=BlockKind.cell,
                text=" ".join(w["text"] for w in part),
                location=_box(number, _merge(part), width, height),
                origin=Origin.native,
                hidden=hidden,
            )
            blocks.append(cell)
            cells.append(cell)
        line_cells.append(cells if not hidden else [])
    return blocks, _tables(number, lines, line_cells)


def _header_runs(cells: list[Block]) -> list[list[Block]]:
    """A header line split where its labels start over, as when two tables stand side by side."""
    runs = [[cells[0]]]
    for cell in cells[1:]:
        if cell.text.casefold() == runs[-1][0].text.casefold():
            runs.append([cell])
        else:
            runs[-1].append(cell)
    return runs


def _tables(number: int, lines: list[list[dict]], line_cells: list[list[Block]]) -> list[Table]:
    """Rows under a header line, each cell placed in the header column it overlaps most."""
    heights = [line[0]["bottom"] - line[0]["top"] for line in lines] or [10.0]
    step = statistics.median(heights) * 2.6
    tables: list[Table] = []
    taken: set[str] = set()
    for h, cells in enumerate(line_cells):
        if len(cells) < 2 or not all(_label_like(c) for c in cells):
            continue
        for header in _header_runs(cells):
            if len(header) < 2 or header[0].id in taken:
                continue
            columns = [(c.location.x0, c.location.x1) for c in header]
            left, right = columns[0][0] - 0.03, columns[-1][1] + 0.03
            grid: Grid = {(1, k): c for k, c in enumerate(header, 1)}
            row, previous_top = 1, lines[h][0]["top"]
            for n in range(h + 1, len(lines)):
                mine = [c for c in line_cells[n] if c.location.x1 > left and c.location.x0 < right]
                if not mine:
                    continue
                if len(mine) >= 2 and all(kind_of(c) == "text" for c in mine):
                    break  # another header, or a sentence across the columns
                row += 1 if lines[n][0]["top"] - previous_top <= step else 2
                previous_top = lines[n][0]["top"]
                for cell in mine:
                    grid.setdefault((row, _column(cell, columns)), cell)
            rows = _data_rows(grid, 1, list(range(1, len(header) + 1)), row)
            if not rows:  # one row is enough: the last row of a long table may stand alone on its page
                continue
            taken.update(grid[r, k].id for r in rows for k in range(1, len(header) + 1) if (r, k) in grid)
            tables.append(
                Table(
                    id=f"p{number}t{len(tables) + 1}",
                    header=[c.id for c in header],
                    rows=[
                        [grid[r, k].id if (r, k) in grid else None for k in range(1, len(header) + 1)]
                        for r in rows
                    ],
                )
            )
    return tables


def _column(cell: Block, columns: list[tuple[float, float]]) -> int:
    """The header column a cell overlaps most; 0 or one past the last when it lies outside them all."""
    x0, x1 = cell.location.x0, cell.location.x1
    overlaps = [max(0.0, min(x1, b) - max(x0, a)) for a, b in columns]
    if max(overlaps) > 0:
        return overlaps.index(max(overlaps)) + 1
    centre = (x0 + x1) / 2
    distances = [min(abs(centre - a), abs(centre - b)) for a, b in columns]
    nearest = distances.index(min(distances))
    if min(distances) < 0.06:
        return nearest + 1
    return 0 if centre < columns[0][0] else len(columns) + 1
