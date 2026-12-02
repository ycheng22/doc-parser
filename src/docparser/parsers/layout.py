"""Words to lines, cells and tables, for any text with boxes: a PDF's own text or OCR words.

A word is a dict with text, x0, x1, top, bottom (in one frame, where lines run left to right), size (text height
in the same units), hidden, and for OCR a score. Lines are words sharing a baseline; cells are parts of a line split
by wide gaps; tables are rows under a header line, each cell placed in the header column it overlaps most.
"""

import statistics

from docparser.contracts.document import Block, BlockKind, Origin, Table
from docparser.contracts.locations import PageBox
from docparser.parsers.base import Grid, _data_rows, _label_like, kind_of


def _box(page_number: int, item: dict, width: float, height: float) -> PageBox:
    return PageBox(
        page=page_number,
        x0=max(0.0, item["x0"] / width),
        y0=max(0.0, item["top"] / height),
        x1=min(1.0, item["x1"] / width),
        y1=min(1.0, item["bottom"] / height),
    )


def _lines(words: list[dict]) -> list[list[dict]]:
    """Words sharing a baseline, left to right; hidden and visible words never share a line. A PDF word's box is its
    font's, so bottoms line up; an OCR box hugs the ink, so a comma or a descender drops its bottom, and OCR words
    give a "middle" to compare instead."""
    lines: list[list[dict]] = []

    def level(w: dict) -> float:
        return w.get("middle", w["bottom"])

    for word in sorted(words, key=lambda w: (round(level(w), 1), w["x0"])):
        for line in lines:
            first = line[0]
            if first["hidden"] == word["hidden"] and abs(level(first) - level(word)) <= max(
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


def build_page(
    number: int,
    words: list[dict],
    width: float,
    height: float,
    origin: Origin = Origin.native,
    tag: str = "",
) -> tuple[list[Block], list[Table]]:
    """Blocks and tables of one page. `tag` keeps IDs apart when a page holds text from two sources."""
    blocks: list[Block] = []
    lines = _lines(words)
    line_cells: list[list[Block]] = []
    for n, line in enumerate(lines, 1):
        hidden = line[0]["hidden"]
        word_ids = []
        for word in line:
            block = Block(
                id=f"p{number}{tag}w{len(blocks) + 1}",
                kind=BlockKind.word,
                text=word["text"],
                location=_box(number, word, width, height),
                origin=origin,
                ocr_score=word.get("score"),
                hidden=hidden,
            )
            blocks.append(block)
            word_ids.append(block.id)
        line_block = Block(
            id=f"p{number}{tag}l{n}",
            kind=BlockKind.line,
            text=" ".join(w["text"] for w in line),
            location=_box(number, _merge(line), width, height),
            origin=origin,
            ocr_score=_lowest(line),
            hidden=hidden,
        )
        blocks.append(line_block)
        cells = []
        for k, part in enumerate(_cells(line), 1):
            cell = Block(
                id=f"p{number}{tag}l{n}c{k}",
                kind=BlockKind.cell,
                text=" ".join(w["text"] for w in part),
                location=_box(number, _merge(part), width, height),
                origin=origin,
                ocr_score=_lowest(part),
                hidden=hidden,
            )
            blocks.append(cell)
            cells.append(cell)
        line_cells.append(cells if not hidden else [])
    return blocks, _tables(number, lines, line_cells, tag)


def _lowest(words: list[dict]) -> float | None:
    scores = [w["score"] for w in words if w.get("score") is not None]
    return min(scores) if scores else None


def _header_runs(cells: list[Block]) -> list[list[Block]]:
    """A header line split where its labels start over, as when two tables stand side by side."""
    runs = [[cells[0]]]
    for cell in cells[1:]:
        if cell.text.casefold() == runs[-1][0].text.casefold():
            runs.append([cell])
        else:
            runs[-1].append(cell)
    return runs


def _tables(
    number: int, lines: list[list[dict]], line_cells: list[list[Block]], tag: str = ""
) -> list[Table]:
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
                    id=f"p{number}{tag}t{len(tables) + 1}",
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
