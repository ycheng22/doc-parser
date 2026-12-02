"""HTML and Markdown. Scripts and styles are never run or read as text; hidden text is kept but flagged.

Locations: HTML elements by an XPath-like path ("/html/body/div[2]/span"), counting same-tag siblings from 1 and
giving an index only when there is more than one. Markdown blocks as "/block[k]" in reading order, table cells as
"/table[t]/row[r]/cell[c]", raw HTML (such as comments) as "/html[k]".
"""

import re
from importlib.metadata import version

from markdown_it import MarkdownIt
from selectolax.lexbor import LexborHTMLParser, LexborNode

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin, Table
from docparser.contracts.locations import Node
from docparser.intake.inspect import Inspected, Reason, Rejected, decode_text

SKIP = {"script", "style", "noscript", "template", "head", "title", "meta", "link"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_WHITE = re.compile(
    r"color\s*:\s*(#fff\b|#ffffff\b|white\b|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\))", re.IGNORECASE
)
_SIZE = re.compile(r"font-size\s*:\s*([0-9.]+)\s*(px|pt)", re.IGNORECASE)
_GONE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(\.0+)?\s*(;|$)|"
    r"(?<![-\w])(width|height)\s*:\s*0(px)?\s*(;|$)",
    re.IGNORECASE,
)


def element_path(node: LexborNode) -> str:
    steps = []
    while node is not None and node.tag not in {"-undef", "#document", "-document"}:
        parent = node.parent
        same = [c for c in parent.iter() if c.tag == node.tag] if parent is not None else [node]
        index = next((i for i, c in enumerate(same, 1) if c.mem_id == node.mem_id), 1)
        steps.append(f"{node.tag}[{index}]" if len(same) > 1 else node.tag)
        node = parent
    return "/" + "/".join(reversed(steps))


def _hidden_style(style: str) -> bool:
    if _GONE.search(style) or _WHITE.search(style) and "background" not in style.lower():
        return True
    size = _SIZE.search(style)
    if size:
        points = float(size[1]) * (0.75 if size[2].lower() == "px" else 1)
        return points < 4
    return False


def _direct_text(node: LexborNode) -> str:
    return " ".join(
        "".join(c.text_content or "" for c in node.iter(include_text=True) if c.tag == "-text").split()
    )


def _document(
    inspected: Inspected, blocks: list[Block], tables: list[Table], parser: str
) -> CanonicalDocument:
    warnings = ["hidden_content"] if any(b.hidden for b in blocks) else []
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=1,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
        parser_versions={parser: version(parser)},
    )


def parse_markup(inspected: Inspected) -> CanonicalDocument:
    text = decode_text(inspected.path.read_bytes())
    if text is None:
        raise Rejected(Reason.corrupt, "the file is not readable text")
    if inspected.media_type == "text/html":
        return _html(inspected, text)
    return _markdown(inspected, text)


def _html(inspected: Inspected, text: str) -> CanonicalDocument:
    tree = LexborHTMLParser(text)
    blocks: list[Block] = []
    by_path: dict[str, Block] = {}

    def walk(node: LexborNode, hidden: bool) -> None:
        if node.tag in SKIP:
            return
        style = node.attributes.get("style") or ""
        hidden = hidden or "hidden" in node.attributes or _hidden_style(style)
        own = _direct_text(node)
        if own:
            path = element_path(node)
            kind = (
                BlockKind.heading
                if node.tag in HEADINGS
                else BlockKind.cell
                if node.tag in {"td", "th"}
                else BlockKind.paragraph
            )
            block = Block(
                id=path, kind=kind, text=own, location=Node(path=path), origin=Origin.native, hidden=hidden
            )
            blocks.append(block)
            by_path[path] = block
        for child in node.iter():
            walk(child, hidden)

    if tree.root is not None:
        walk(tree.root, False)
    tables = []
    for t, table in enumerate(tree.css("table"), 1):
        rows = [row for row in table.css("tr")]
        grid = []
        for row in rows:
            cells = [c for c in row.iter() if c.tag in {"td", "th"}]
            grid.append([_first_block(element_path(c), blocks) for c in cells])
        if len(grid) >= 2 and len(grid[0]) >= 2 and all(grid[0]):
            width = len(grid[0])
            tables.append(
                Table(
                    id=f"table{t}",
                    location=Node(path=element_path(table)),
                    header=[b for b in grid[0] if b],
                    rows=[(r + [None] * width)[:width] for r in grid[1:]],
                )
            )
    return _document(inspected, blocks, tables, "selectolax")


def _first_block(path: str, blocks: list[Block]) -> str | None:
    """The first block at or inside an element."""
    return next((b.id for b in blocks if b.id == path or b.id.startswith(path + "/")), None)


def _inline_text(token) -> str:
    parts = []
    for child in token.children or []:
        if child.type in {"text", "code_inline"}:
            parts.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append(" ")
    return " ".join("".join(parts).split())


def _markdown(inspected: Inspected, text: str) -> CanonicalDocument:
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    blocks: list[Block] = []
    tables: list[Table] = []
    count = {"block": 0, "html": 0, "table": 0}
    rows: list[list[str | None]] = []
    row = cell = 0
    heading = False
    in_table = False
    for token in tokens:
        if token.type == "table_open":
            in_table, rows, row = True, [], 0
            count["table"] += 1
        elif token.type == "table_close":
            in_table = False
            if len(rows) >= 2:
                width = len(rows[0])
                tables.append(
                    Table(
                        id=f"table{count['table']}",
                        location=Node(path=f"/table[{count['table']}]"),
                        header=[c for c in rows[0] if c],
                        rows=[(r + [None] * width)[:width] for r in rows[1:]],
                    )
                )
        elif token.type == "tr_open":
            row += 1
            cell = 0
            rows.append([])
        elif token.type in {"th_open", "td_open"}:
            cell += 1
        elif token.type == "heading_open":
            heading = True
        elif token.type == "inline":
            content = _inline_text(token)
            if in_table:
                path = f"/table[{count['table']}]/row[{row}]/cell[{cell}]"
                block = (
                    Block(
                        id=path,
                        kind=BlockKind.cell,
                        text=content,
                        location=Node(path=path),
                        origin=Origin.native,
                    )
                    if content
                    else None
                )
                if block:
                    blocks.append(block)
                rows[-1].append(block.id if block else None)
            elif content:
                count["block"] += 1
                path = f"/block[{count['block']}]"
                kind = BlockKind.heading if heading else BlockKind.paragraph
                blocks.append(
                    Block(id=path, kind=kind, text=content, location=Node(path=path), origin=Origin.native)
                )
            heading = False
        elif token.type == "html_block":
            count["html"] += 1
            path = f"/html[{count['html']}]"
            raw = re.sub(r"<!--|-->|<[^>]+>", " ", token.content)
            if raw.strip():
                blocks.append(
                    Block(
                        id=path,
                        kind=BlockKind.paragraph,
                        text=" ".join(raw.split()),
                        location=Node(path=path),
                        origin=Origin.native,
                        hidden="<!--" in token.content,
                    )
                )
    return _document(inspected, blocks, tables, "markdown-it-py")
