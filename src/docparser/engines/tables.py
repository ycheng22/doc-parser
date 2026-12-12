"""Lines of a document in reading order, and tables read under their headings.

A line is a row of cells: a PDF line split at wide gaps, an HTML block element, a Word paragraph or table row, a
Markdown paragraph or table row. Hidden blocks are left out. Tables are read section by section: the heading above a
table says which field it fills and, in the schema's out and in labels, whether its amounts are money in or out; a
total ends a section; a row with only text either starts a new section or continues the description above it.
"""

import re
from dataclasses import dataclass, field

from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import Block, BlockKind, CanonicalDocument
from docparser.contracts.values import FieldType
from docparser.engines.base import Period, candidate, column_role, label_of, read_text, words
from docparser.registry.model import DocSchema, FieldSpec

BLOCK_TAGS = {
    "div",
    "p",
    "li",
    "tr",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dt",
    "dd",
    "section",
    "body",
    "ol",
    "ul",
}
EXCLUDED = re.compile(
    r"\b(pending|suggested|employer|not included|not yet posted|tip guide|memo only)\b", re.I
)
TOTAL = re.compile(r"\b(total|subtotal)\b", re.I)
CARRIED = re.compile(r"\b(balance forward|carried forward|brought forward)\b", re.I)
AMOUNT = re.compile(r"(?<![\w.])[($-]*\$?\d[\d,]*\.\d\d\)?-?(?![\w.])")  # a printed amount, such as $4,200.00


@dataclass
class Line:
    key: str
    cells: list[Block]
    page: int = 1
    top: float = 0.0
    bottom: float = 0.0
    positioned: bool = False
    heading: bool = False

    @property
    def text(self) -> str:
        return " ".join(c.text for c in self.cells)


@dataclass
class Layout:
    lines: list[Line]
    line_of: dict[str, int] = field(default_factory=dict)  # block id -> line index

    def above(self, index: int, count: int = 3) -> list[Line]:
        return [self.lines[i] for i in range(index - 1, max(index - 1 - count, -1), -1)]


def _html_line(path: str) -> str:
    steps = path.strip("/").split("/")
    for end in range(len(steps), 0, -1):
        if re.sub(r"\[\d+\]$", "", steps[end - 1]) in BLOCK_TAGS:
            return "/" + "/".join(steps[:end])
    return path


def _line_key(block: Block, media_type: str) -> str:
    location = block.location
    if location.kind == "node":
        path = location.path
        if media_type == "text/html":
            return _html_line(path)
        if re.search(r"/(tr|row)\[\d+\]/", path):
            return re.sub(r"/(tc|cell)\[\d+\]$", "", path)
        return path
    if location.kind == "paragraph":
        return f"p{location.index}"
    return block.id


def layout_of(document: CanonicalDocument) -> Layout:
    lines: list[Line] = []
    if document.media_type == "application/pdf":
        cells: dict[str, list[Block]] = {}
        for block in document.blocks:
            if block.kind is BlockKind.cell and not block.hidden:
                cells.setdefault(block.id.rsplit("c", 1)[0], []).append(block)
        for block in document.blocks:
            if block.kind is BlockKind.line and not block.hidden and block.id in cells:
                box = block.location
                lines.append(
                    Line(block.id, cells[block.id], page=box.page, top=box.y0, bottom=box.y1, positioned=True)
                )
    else:
        index: dict[str, Line] = {}
        for block in document.blocks:
            if (
                block.hidden
                or block.kind is BlockKind.heading
                and block.location.kind == "node"
                and "/*/" in block.location.path
            ):
                continue
            key = _line_key(block, document.media_type)
            if key not in index:
                index[key] = Line(key, [], heading=block.kind is BlockKind.heading)
                lines.append(index[key])
            index[key].cells.append(block)
    found = Layout(lines)
    for n, line in enumerate(lines):
        for cell in line.cells:
            found.line_of[cell.id] = n
    return found


def _overlaps(a: Block, b: Block) -> bool:
    if a.location.kind != "page_box" or b.location.kind != "page_box":
        return True
    return min(a.location.x1, b.location.x1) > max(a.location.x0, b.location.x0)


def heading_above(layout: Layout, header: list[Block]) -> str:
    """Text of the lines just above a table header, limited to cells above the table on positioned pages."""
    start = layout.line_of.get(header[0].id)
    if start is None:
        return ""
    parts = []
    for line in layout.above(start):
        cells = (
            [c for c in line.cells if any(_overlaps(c, h) for h in header)] if line.positioned else line.cells
        )
        if cells:
            parts.append(" ".join(c.text for c in cells))
            if len(parts) == 2:
                break
    return " | ".join(parts)


def _table_field(schema: DocSchema, heading: str, header: list[Block]) -> FieldSpec | None:
    tables = [f for f in schema.fields if f.type is FieldType.table]
    for part in heading.split(" | "):
        if EXCLUDED.search(part):
            return None
        for f in tables:
            first = re.sub(r"\(.*?\)|,.*$", "", part).strip()
            if label_of(first, f.labels) or any(
                words(part).startswith(words(label) + " ") for label in f.labels
            ):
                return f
    mapped = [f for f in tables if {c.name for c in f.columns} <= {n for n, _ in _roles(f, header).values()}]
    return mapped[0] if len(mapped) == 1 and len(tables) == 1 else None


def _roles(field: FieldSpec, header: list[Block]) -> dict[int, tuple[str, str]]:
    roles = {}
    for k, cell in enumerate(header):
        for column in field.columns:
            role = column_role(cell.text, column)
            if role:
                roles[k] = (column.name, role)
                break
    return roles


def _direction(heading: str, field: FieldSpec) -> str | None:
    """'out' or 'in' when the heading names only one direction of the table's money column, in the schema's own
    out and in labels, so a type's own wording decides ("Available credit" is no direction on a card statement). A
    heading line that carries an amount ("Total credits $1,250.00") is a summary, never a direction."""
    money = next((c for c in field.columns if c.type is FieldType.money), None)
    if money is None:
        return None
    text = " ".join(f" {words(part)} " for part in heading.split(" | ") if not AMOUNT.search(part))

    def named(labels: list[str]) -> bool:
        return any(f" {words(label)} " in text for label in labels)

    out, into = named(money.out_labels), named(money.in_labels)
    if out and not into:
        return "out"
    if into and not out:
        return "in"
    return None


def _wraps(previous: list[Block], continuation: list[Block]) -> bool:
    """Text just under a cell of the row above, starting where it starts: the same description, wrapped."""
    if not previous or not continuation:
        return False
    if any(b.location.kind != "page_box" for b in previous + continuation):
        return True
    for below in continuation:
        above = next((p for p in previous if abs(p.location.x0 - below.location.x0) < 0.02), None)
        if above is None:
            return False
        height = above.location.y1 - above.location.y0
        if below.location.y0 - above.location.y1 > 0.8 * height:
            return False
    return True


def _aligned(lead: list[Block], continuation: list[Block]) -> bool:
    """Text under a row whose description was wrapped above it, starting where that description starts."""
    if any(b.location.kind != "page_box" for b in lead + continuation):
        return True
    return all(any(abs(p.location.x0 - b.location.x0) < 0.02 for p in lead) for b in continuation)


def field_column(field: FieldSpec, name: str):
    return next(c for c in field.columns if c.name == name)


def _switch(schema: DocSchema, text: str) -> FieldSpec | None | bool:
    """A text-only row that starts a section: the table field it names, None for an excluded section, False if
    it names nothing."""
    if EXCLUDED.search(text):
        return None
    found = words(text)
    for f in (f for f in schema.fields if f.type is FieldType.table):
        if any(found == words(label) or found.endswith(" " + words(label)) for label in f.labels):
            return f
    return False


Mapping = tuple[FieldSpec, dict[int, tuple[str, str]]]  # table field, header index -> (column, value|out|in)


def read_tables(
    document: CanonicalDocument,
    schema: DocSchema,
    layout: Layout,
    period: Period,
    scalar_labels: list[str],
    notes: list[str],
    *,
    mappings: dict[str, Mapping] | None = None,
    engine: Engine = Engine.rules,
) -> list[Candidate]:
    """mappings: table id -> a column map's answer, used instead of matching header labels for that table."""
    mappings = mappings or {}
    blocks = {b.id: b for b in document.blocks}
    collected: dict[str, list[dict[str, str | None]]] = {}
    evidence: dict[str, list[Block]] = {}
    broken: set[str] = set()
    for table in document.tables:
        header = [blocks[h] for h in table.header]
        heading = heading_above(layout, header)
        mapped = mappings.get(table.id)
        field = mapped[0] if mapped else _table_field(schema, heading, header)
        if field is None:
            notes.append(f"{engine.value}: table {table.id} not used (heading excluded or unknown)")
            continue
        sign = _direction(heading, field)
        last_cells: list[Block] = []
        held: tuple[int, str, str, list[Block], str | None] | None = None  # a text-only row, maybe a lead-in
        # the row a lead-in was moved into, the lead-in's cells, and where they end in the evidence
        after_lead: tuple[int, list[Block], int] | None = None
        for n, row in enumerate(table.rows, 1):
            if field is None:
                break
            roles = mapped[1] if mapped and field is mapped[0] else _roles(field, header)
            if {c.name for c in field.columns} - {name for name, _ in roles.values()}:
                notes.append(
                    f"{engine.value}: table {table.id} header does not name every {field.name} column"
                )
                break
            rows = collected.setdefault(field.name, [])
            used = evidence.setdefault(field.name, list(header))
            cells = {k: blocks[i] for k, i in enumerate(row) if i and i in blocks and not blocks[i].hidden}
            text = " ".join(c.text for c in cells.values())
            if CARRIED.search(text):
                continue  # a balance carried between pages
            if any(label_of(c.text, scalar_labels) for c in cells.values()) or TOTAL.search(text):
                field = None  # a total ends the section
                continue
            text_columns = [
                k for k, (name, _) in roles.items() if field_column(field, name).type is FieldType.text
            ]
            if any(k in cells and AMOUNT.fullmatch(cells[k].text.strip()) for k in text_columns):
                field = None  # an amount where a description belongs: the table has ended (not "5397266", a
                # reference number wrapped under its description)
                continue
            values: dict[str, str | None] = {c.name: None for c in field.columns}
            amounts: list[tuple[str, str]] = []
            for k, (name, role) in roles.items():
                if k not in cells:
                    continue
                spec = next(c for c in field.columns if c.name == name)
                value = read_text(spec, cells[k].text, period)
                if value is None:
                    values[name] = "?"
                elif role == "value":
                    values[name] = value
                else:
                    amounts.append((role, value))
            for role, value in amounts:
                name = next(r[0] for r in roles.values() if r[1] == role)
                if values[name] is not None:
                    values[name] = "?"
                else:
                    values[name] = f"-{value.lstrip('-')}" if role == "out" else value.lstrip("-")
            filled = {k: v for k, v in values.items() if v is not None}
            if not filled:
                continue
            if all(c.type is FieldType.text for c in field.columns if c.name in filled):
                switch = _switch(schema, text)
                if switch is not False:
                    field = switch
                    continue
                name = next(iter(filled))
                before = rows[-1][name] if rows else None
                below_lead = after_lead is not None and after_lead[0] == n - 1
                if rows and (
                    _wraps(last_cells, list(cells.values()))
                    or (below_lead and _aligned(after_lead[1], list(cells.values())))
                ):
                    rows[-1][name] = f"{rows[-1][name] or ''} {filled[name]}".strip()  # a wrapped description
                    if (
                        below_lead
                    ):  # the end of a description wrapped around its row's line, not a new lead-in
                        at = after_lead[
                            2
                        ]  # cited right after the lead-in, so the description reads in one piece
                        used[at:at] = [cells[k] for k in roles if k in cells]
                        continue
                    used += [cells[k] for k in roles if k in cells]
                held = (n, name, filled[name], list(cells.values()), before)
                continue
            lead_in, held = held, None
            text_names = {
                name for name, _ in roles.values() if field_column(field, name).type is FieldType.text
            }
            if (
                lead_in is not None
                and lead_in[0] == n - 1
                and text_names
                and all(values[t] is None for t in text_names)
                and all(v not in (None, "?") for k, v in values.items() if k not in text_names)
            ):
                # the description wrapped above its row (date and amounts on its middle line): it belongs here
                _, name, lead, lead_cells, before = lead_in
                if rows and rows[-1][name] != before:
                    rows[-1][name] = before
                values[name] = lead
                used += lead_cells
                after_lead = (n, lead_cells, len(used))
            if any(v in (None, "?") for v in values.values()):
                broken.add(field.name)
                notes.append(f"{engine.value}: {field.name} row {n} of {table.id} incomplete")
                continue
            money = next((c for c in field.columns if c.type is FieldType.money), None)
            if money and sign and all(role == "value" for _, role in roles.values()):
                amount = values[money.name].lstrip("-")
                values[money.name] = f"-{amount}" if sign == "out" else amount
            rows.append(values)
            last_cells = list(cells.values())
            used += [cells[k] for k in roles if k in cells]
    found = []
    for name, rows in collected.items():
        if name in broken or not rows:
            continue
        found.append(candidate(engine, schema.field(name), rows, evidence[name], raw=None))
        notes.append(f"{engine.value}: {name} proposed as table_total-bounded rows ({len(rows)})")
    return found


def item_field(schema: DocSchema) -> FieldSpec | None:
    """The schema's one table of a text column and a money column (a receipt's items, a bill's lines); None when it
    has none, or more than one (a pay stub's earnings and deductions), because a list without a header could then be
    either."""
    found = [
        f
        for f in schema.fields
        if f.type is FieldType.table
        and len(f.columns) == 2
        and {c.type for c in f.columns} == {FieldType.text, FieldType.money}
    ]
    return found[0] if len(found) == 1 else None


MIN_ITEM_LINES = 2


def _item_line(text: str, labels: list[str]) -> tuple[str, str] | None:
    """ "Rice 5lb $3.62": text, then exactly one printed amount at the end, holding no other field's label."""
    amounts = list(AMOUNT.finditer(text))
    if len(amounts) != 1 or text[amounts[0].end() :].strip():
        return None
    caption = text[: amounts[0].start()].strip()
    if len(re.findall(r"[A-Za-z]", caption)) < 2 or TOTAL.search(caption):
        return None
    padded = f" {words(caption)} "
    if any(f" {words(label)} " in padded for label in labels if words(label)):
        return None
    return caption, amounts[0].group(0)


def item_runs(
    document: CanonicalDocument, labels: list[str], before: list[str] | None = None
) -> list[list[tuple[list[str], str, str]]]:
    """Runs of at least MIN_ITEM_LINES consecutive lines shaped like items (block ids, text, amount); a run ends at
    the first line that is not, such as "Items total $55.26". With `before`, only runs whose next line holds one of
    those labels: an item list sits right above its totals, and lines after a total (cash tendered, change due) are
    not items."""
    from docparser.engines.retrieval import lines_of

    wanted = [f" {words(label)} " for label in before or [] if words(label)]
    runs: list[list[tuple[list[str], str, str]]] = []
    current: list[tuple[list[str], str, str]] = []
    for ids, text in [*lines_of(document), ([], "")]:
        found = _item_line(" ".join(text.split()), labels) if text else None
        if found:
            current.append((ids, *found))
            continue
        follows = f" {words(text)} "
        if len(current) >= MIN_ITEM_LINES and (before is None or any(w in follows for w in wanted)):
            runs.append(current)
        current = []
    return runs


def read_item_lines(
    document: CanonicalDocument, schema: DocSchema, period: Period, labels: list[str], notes: list[str]
) -> list[Candidate]:
    """The schema's item table read from the first run of item lines, when no table with a header held it."""
    field = item_field(schema)
    totals = [label for f in schema.fields if f.type is FieldType.money for label in f.labels]
    runs = item_runs(document, labels, before=totals) if field else []
    if field is None or not runs:
        return []
    text_col = next(c for c in field.columns if c.type is FieldType.text)
    money_col = next(c for c in field.columns if c.type is FieldType.money)
    blocks = {b.id: b for b in document.blocks}
    rows, cited = [], []
    for ids, caption, amount in runs[0]:
        value = read_text(money_col, amount, period)
        if value is None:
            return []
        rows.append({text_col.name: caption, money_col.name: value})
        cited += [blocks[i] for i in ids if i in blocks]
    notes.append(f"rules: {field.name} read from {len(rows)} lines without a header")
    return [candidate(Engine.rules, field, rows, cited, raw=None)]
