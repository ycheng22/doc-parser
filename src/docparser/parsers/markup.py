"""HTML and Markdown. Scripts and styles are never run or read as text; hidden text is kept but flagged.

Locations: HTML elements by an XPath-like path ("/html/body/div[2]/span"), counting same-tag siblings from 1 and
giving an index only when there is more than one. Markdown blocks as "/block[k]" in reading order, table cells as
"/table[t]/row[r]/cell[c]", raw HTML (such as comments) as "/html[k]".

Images are not read (no OCR here): their count is the warning image_not_read:<n>, so nothing is reported absent.
HTML counts image elements and elements with a CSS background image (inline or from a <style> rule); a spacer image
(width and height both given and at most 2 px) is not counted.
"""

import re
from collections import Counter
from importlib.metadata import version

from markdown_it import MarkdownIt
from selectolax.lexbor import LexborHTMLParser, LexborNode

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin, Table
from docparser.contracts.locations import Node
from docparser.intake.inspect import Inspected, Reason, Rejected, decode_text

SKIP = {"script", "style", "noscript", "template", "head", "title", "meta", "link"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
IMAGES = "img, svg, canvas, object, embed, input[type=image]"  # drawn content whose text no parser here reads
_IMG_TAG = re.compile(r"<(img|svg|canvas|object|embed)(?![\w-])[^>]*>?", re.IGNORECASE)
_BACKGROUND_IMAGE = re.compile(r"background(?:-image)?\s*:[^;{}]*url\(", re.IGNORECASE)
_SIDE_ATTRIBUTE = re.compile(
    r"(?<![-\w])(width|height)\s*=\s*[\"']?\s*([0-9.]+)\s*(?:px)?[\"'\s/>]", re.IGNORECASE
)
_SIDE_STYLE = re.compile(r"(?<![-\w])(width|height)\s*:\s*([0-9.]+)\s*(?:px)?\s*(?:;|$)", re.IGNORECASE)
SPACER_PX = 2.0  # an image no larger than this on both sides is a spacer, not content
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


def _hidden_style(style: str, *, colour_known: bool = True) -> bool:
    lowered = style.lower()
    if _GONE.search(style):
        return True
    background = re.search(r"background(?:-color)?\s*:\s*([^;]+)", lowered)
    paper_is_white = background is None or re.match(
        r"\s*(#fff\b|#ffffff\b|white\b|rgb\(\s*255\s*,\s*255\s*,\s*255)", background[1]
    )
    if colour_known and _WHITE.search(style) and paper_is_white:
        return True
    size = _SIZE.search(style)
    if size:
        points = float(size[1]) * (0.75 if size[2].lower() == "px" else 1)
        return points < 4
    return False


def _stylesheet_hidden(tree: LexborHTMLParser) -> set[int]:
    """Elements a <style> rule hides, such as .note { display: none }."""
    hidden: set[int] = set()
    for style in tree.css("style"):
        css = re.sub(r"/\*.*?\*/", "", style.text() or "", flags=re.DOTALL)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if not _hidden_style(body, colour_known=False):
                continue  # white text in a rule may sit on a dark parent; only certain hiding counts
            for selector in selectors.split(","):
                try:
                    hidden.update(node.mem_id for node in tree.css(selector.strip()))
                except Exception:  # a selector this parser does not support: leave it
                    continue
    return hidden


def _direct_text(node: LexborNode) -> str:
    return " ".join(
        "".join(c.text_content or "" for c in node.iter(include_text=True) if c.tag == "-text").split()
    )


def _spacer_sides(sides: dict[str, str]) -> bool:
    """Width and height both given (px) and both at most SPACER_PX."""
    try:
        return {"width", "height"} <= set(sides) and all(
            float(sides[s]) <= SPACER_PX for s in ("width", "height")
        )
    except ValueError:
        return False


def _spacer_tag(tag: str) -> bool:
    """A raw HTML image tag (<img width="1" height="1">) that is a spacer."""
    sides = {m[1].lower(): m[2] for m in _SIDE_ATTRIBUTE.finditer(tag + " ")}
    if style := re.search(r"style\s*=\s*[\"']([^\"']*)", tag):
        sides |= {m[1].lower(): m[2] for m in _SIDE_STYLE.finditer(style[1])}
    return _spacer_sides(sides)


def _spacer_node(node: LexborNode) -> bool:
    sides = {k: (node.attributes.get(k) or "").strip().removesuffix("px") for k in ("width", "height")}
    sides = {k: v for k, v in sides.items() if v}
    sides |= {m[1].lower(): m[2] for m in _SIDE_STYLE.finditer(node.attributes.get("style") or "")}
    return _spacer_sides(sides)


def _html_images(tree: LexborHTMLParser) -> int:
    """Image elements that are not spacers, and elements with a CSS background image, inline or set by a <style>
    rule (each element counted once)."""
    counted = {node.mem_id for node in tree.css(IMAGES) if not _spacer_node(node)}
    counted |= {
        node.mem_id
        for node in tree.css("[style]")
        if _BACKGROUND_IMAGE.search(node.attributes.get("style") or "")
    }
    for style in tree.css("style"):
        css = re.sub(r"/\*.*?\*/", "", style.text() or "", flags=re.DOTALL)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if not _BACKGROUND_IMAGE.search(body):
                continue
            for selector in selectors.split(","):
                try:
                    counted.update(node.mem_id for node in tree.css(selector.strip()))
                except Exception:  # a selector this parser does not support: leave it
                    continue
    return len(counted)


def _document(
    inspected: Inspected, blocks: list[Block], tables: list[Table], parser: str, images: int = 0
) -> CanonicalDocument:
    warnings = ["hidden_content"] if any(b.hidden for b in blocks) else []
    if images:
        warnings.append(f"image_not_read:{images}")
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
    sheet_hidden = _stylesheet_hidden(tree)
    blocks: list[Block] = []
    first_inside: dict[int, str] = {}  # element -> first block at or inside it
    paths: dict[int, str] = {}
    if tree.root is not None:
        paths[tree.root.mem_id] = f"/{tree.root.tag}"
        stack: list[tuple[LexborNode, bool, bool, int]] = [(tree.root, False, False, 0)]
        while stack:  # depth-first without recursion: deep nesting cannot overflow
            node, hidden, leaving, start = stack.pop()
            if leaving:
                if len(blocks) > start:
                    first_inside[node.mem_id] = blocks[start].id
                continue
            if node.tag in SKIP:
                continue
            style = node.attributes.get("style") or ""
            hidden = (
                hidden or "hidden" in node.attributes or node.mem_id in sheet_hidden or _hidden_style(style)
            )
            path = paths[node.mem_id]
            stack.append((node, hidden, True, len(blocks)))
            own = _direct_text(node)
            if own:
                kind = (
                    BlockKind.heading
                    if node.tag in HEADINGS
                    else BlockKind.cell
                    if node.tag in {"td", "th"}
                    else BlockKind.paragraph
                )
                blocks.append(
                    Block(
                        id=path,
                        kind=kind,
                        text=own,
                        location=Node(path=path),
                        origin=Origin.native,
                        hidden=hidden,
                    )
                )
            children = list(node.iter())
            counts = Counter(c.tag for c in children)
            seen: Counter = Counter()
            for child in children:
                seen[child.tag] += 1
                step = f"{child.tag}[{seen[child.tag]}]" if counts[child.tag] > 1 else child.tag
                paths[child.mem_id] = f"{path}/{step}"
            for child in reversed(children):
                stack.append((child, hidden, False, 0))
    tables = []
    for t, table in enumerate(tree.css("table"), 1):
        grid = []
        for row in table.css("tr"):
            cells = [c for c in row.iter() if c.tag in {"td", "th"}]
            grid.append([first_inside.get(c.mem_id) for c in cells])
        if len(grid) >= 2 and len(grid[0]) >= 2 and all(grid[0]):
            width = len(grid[0])
            tables.append(
                Table(
                    id=f"table{t}",
                    location=Node(path=paths.get(table.mem_id, f"/table[{t}]")),
                    header=[b for b in grid[0] if b],
                    rows=[(r + [None] * width)[:width] for r in grid[1:]],
                )
            )
    return _document(inspected, blocks, tables, "selectolax", _html_images(tree))


def _inline_text(token) -> tuple[str, str]:
    """(visible text, hidden text) of a Markdown line. Raw HTML that hides its content (a comment, or an element
    styled display:none and the like) hides everything up to its closing tag."""
    visible: list[str] = []
    hidden: list[str] = []
    closing: list[str] = []
    for child in token.children or []:
        if child.type == "html_inline":
            tag = child.content.strip()
            if closing and tag.lower().startswith(f"</{closing[-1]}"):
                closing.pop()
                continue
            opened = re.match(r"<([a-zA-Z][\w-]*)([^>]*)>", tag)
            hides = opened and (closing or _hidden_style(opened[2]) or re.search(r"\bhidden\b", opened[2]))
            if hides and not tag.endswith("/>"):
                closing.append(opened[1].lower())
            continue
        part = (
            child.content
            if child.type in {"text", "code_inline"}
            else " "
            if child.type in {"softbreak", "hardbreak"}
            else ""
        )
        (hidden if closing else visible).append(part)
    return " ".join("".join(visible).split()), " ".join("".join(hidden).split())


def _markdown(inspected: Inspected, text: str) -> CanonicalDocument:
    tokens = MarkdownIt("commonmark").enable("table").parse(text)
    images = 0  # ![...](...) images and raw HTML image tags
    for token in tokens:
        for part in (token.children or []) if token.type == "inline" else [token]:
            tags = _IMG_TAG.finditer(part.content or "")
            images += 1 if part.type == "image" else sum(not _spacer_tag(t[0]) for t in tags)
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
            content, secret = _inline_text(token)
            if secret:
                count["html"] += 1
                path = f"/html[{count['html']}]"
                blocks.append(
                    Block(
                        id=path,
                        kind=BlockKind.paragraph,
                        text=secret,
                        location=Node(path=path),
                        origin=Origin.native,
                        hidden=True,
                    )
                )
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
    return _document(inspected, blocks, tables, "markdown-it-py", images)
