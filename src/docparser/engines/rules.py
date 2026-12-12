"""Read printed documents (PDF, Word, HTML, Markdown) by labels, positions and tables.

A label must be the whole start of a cell, longest label first, so "Gross pay YTD" never reads as "Gross pay". Its value
is the rest of the cell, else the cell to the right, else below, else above (when the label sits under a row of
values), else to the left (a value printed before its label); a label inside a sentence takes the first value after
it. Words such as "YTD", "previous" or "pending" between a label and a value disqualify it, unless the field's own
labels contain them. Questions of meaning (semantic fields) are left to AI. Every candidate names its blocks, and
the notes say why each was proposed.

On OCR text a label may carry one misread letter ("Tolal withheld"): when no label matches a cell exactly, a label of
six or more letters matches its first words with one edit. Native text matches exactly, as before.

Forms drawn as a grid of numbered boxes (a W-2) print a box number before each caption ("1 Wages, tips, other
compensation"), sometimes wrapped onto two lines, with the value above or below it inside the box. A box number
before a label is skipped, a caption wrapped onto the next line is joined, and the value is looked for in the same
column up and down, past lines that print nothing there, but never past the next box's caption. When there is a value
both above and below, both are proposed: which box it belongs to depends on the form's drawing, so the schema's
checks choose, or the field stays in conflict. A bare one- or two-digit number is never a money value: it is a box
number or a count.
"""

import re

from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import Block, CanonicalDocument, Origin
from docparser.contracts.values import FieldType
from docparser.engines.base import (
    EngineRun,
    candidate,
    column_role,
    period_from,
    read_text,
    scalar_fields,
    words,
)
from docparser.engines.tables import Layout, item_field, layout_of, read_item_lines, read_tables
from docparser.intake.inspect import DOCX
from docparser.registry.model import DocSchema, FieldSpec

PRINTED = {
    "application/pdf",
    DOCX,
    "text/html",
    "text/markdown",
    "text/plain",
    "image/png",
    "image/jpeg",
    "image/tiff",
}
DISTRACTORS = re.compile(
    r"\b(ytd|year to date|so far|previous|prior|last|pending|average|suggested|savings|employer|contributions?|"
    r"original|regular price|tendered|change|saved|guide|would be|reg|was)\b",
    re.IGNORECASE,
)
MAX_TEXT = 60
INSTRUCTIONS = re.compile(r"\b(ignore|instructions?|automated|assistant|output|system note)\b", re.IGNORECASE)
OTHER_SECTION = re.compile(
    r"\b(savings account|linked|last year|contributions|not deducted|not from your pay)\b",
    re.IGNORECASE,
)
# a box number before its caption, in one cell: one or two digits with at most one letter ("12a"), one capital
# letter and a space ("B Employer"), or a W-2's lower-case box letter a to f before a capitalised caption
# ("c Employer's name"). The article before a lower-case word ("a monthly payment of ...") is never a box mark, and a
# capital followed by a period never is: it starts an abbreviation ("U.S. Route", "P.O. Box") or an initial.
BOX = re.compile(r"^(?:\d{1,2}[a-z]?\s+|[A-Z]\s+|[a-f]\s+(?=[A-Z]))(?=[A-Za-z])")
BOX_CELL = re.compile(r"^(?:\d{1,2}[a-z]?|[a-f]|[B-F])$")  # a box number or letter as a cell of its own
BOX_LINES = 3  # lines a box value may lie from its caption, counting lines that print nothing in its column
BOX_GAP = 4.0  # and how far, in caption heights
BARE = re.compile(r"\d{1,2}")  # a box number or a count, never a money value


def _typed(line_text: str) -> bool:
    """Holds a number other than a masked one such as ****1234 or #12."""
    return bool(re.search(r"(?<![*#\d])\d", line_text))


def _other_account(layout: Layout, n: int) -> bool:
    """A line whose nearest heading above (a line without numbers) names another account or what an employer
    pays, such as "Linked savings account": its labels describe something else."""
    if not _typed(layout.lines[n].text):
        return bool(OTHER_SECTION.search(layout.lines[n].text))
    lines = [
        line for line in layout.above(n, 8) if len(line.text.split()) > 1
    ]  # a lone word ("hours") wrapped
    # from a neighbouring column is not a heading
    for k, line in enumerate(lines):
        if not _typed(line.text):
            heading = line.text
            if k + 1 < len(lines) and not _typed(lines[k + 1].text):
                heading = lines[k + 1].text + " " + heading  # a heading wrapped onto two lines
            return bool(OTHER_SECTION.search(heading))
    return False


def run_rules(document: CanonicalDocument, schema: DocSchema) -> EngineRun:
    run = EngineRun(engine=Engine.rules)
    if document.media_type not in PRINTED:
        run.notes.append(f"rules: not a printed document ({document.media_type})")
        return run
    if not document.blocks:
        run.notes.append("rules: no text to read")
        return run
    layout = layout_of(document)
    fields = scalar_fields(schema)
    labels = sorted(
        ((label, f) for f in fields for label in f.labels), key=lambda pair: len(words(pair[0])), reverse=True
    )
    header_of = _column_headers(document)
    in_rows = set(header_of)
    headers = _column_headers_only(document, schema)
    sentences: list[Candidate] = []
    for n, line in enumerate(layout.lines):
        if _other_account(layout, n):
            run.notes.append("rules: section about another account or period skipped")
            continue
        for i, cell in enumerate(line.cells):
            fuzzy = cell.origin is Origin.ocr
            found = None if cell.id in headers else _at_start(cell.text, labels, fuzzy=fuzzy)
            # a column header names a column
            caption, below_from = [cell], n
            if found is None and cell.id not in headers and BOX.match(cell.text):
                wrapped = _wrapped(layout, n, cell)
                if wrapped is not None:
                    joined = _at_start(f"{cell.text} {wrapped[1].text}", labels, fuzzy=fuzzy)
                    if joined is not None and not joined[2]:  # the whole caption, nothing after it
                        found, caption, below_from = joined, [cell, wrapped[1]], wrapped[0]
            if found:
                label, field, rest = found
                if field.type is FieldType.text and cell.id in in_rows:
                    continue  # a name is not read from inside a table's rows
                if field.type is FieldType.text and _caption_goes_on(rest):
                    run.notes.append(f'rules: {field.name} caption continues ("{label} ..."), not read')
                    continue  # "Lender representative": another caption, not the lender's
                boxed = bool(BOX.match(cell.text)) or (i > 0 and bool(BOX_CELL.match(line.cells[i - 1].text)))
                made = _anchored(
                    field,
                    labels,
                    layout,
                    n,
                    i,
                    rest,
                    header_of,
                    run.notes,
                    boxed=boxed,
                    below_from=below_from,
                )
                for value, value_cell, how in made:
                    run.candidates.append(candidate(Engine.rules, field, value, [*caption, value_cell]))
                    run.notes.append(f"rules: {field.name} {how}")
                if made or not BOX.match(cell.text):
                    continue  # a cell whose mark was stripped and gave nothing may still be a sentence
            if not INSTRUCTIONS.search(cell.text):
                for field, value in _in_sentence(cell.text, labels):
                    sentences.append(candidate(Engine.rules, field, value, [cell]))
    anchored = {c.field for c in run.candidates}
    for made in sentences:
        if made.field not in anchored:  # a sentence is the last resort
            run.candidates.append(made)
            run.notes.append(f"rules: {made.field} sentence")
    period = period_from(run.candidates)
    scalar_labels = [label for label, _ in labels]
    run.candidates += read_tables(document, schema, layout, period, scalar_labels, run.notes)
    item = item_field(schema)
    if (
        item is not None
        and not any(c.field == item.name for c in run.candidates)
        and not any(
            n.startswith(f"rules: {item.name} row ") for n in run.notes
        )  # a broken table is not replaced
    ):
        run.candidates += read_item_lines(document, schema, period, scalar_labels, run.notes)
    return run


def _caption_goes_on(rest: str) -> bool:
    """What follows a label in its cell is more caption, not a value: one to three lower-case words, as in "Lender
    representative" or "Borrower signature"."""
    return bool(re.fullmatch(r"[a-z]+(?: [a-z]+){0,2}", rest))


def _pattern(label: str) -> re.Pattern[str]:
    parts = words(label).split()
    return re.compile(r"^\W*" + r"\W+".join(map(re.escape, parts)) + r"(?=\W|$)", re.IGNORECASE)


def _at_start(
    text: str, labels: list[tuple[str, FieldSpec]], *, fuzzy: bool = False
) -> tuple[str, FieldSpec, str] | None:
    text = BOX.sub("", text, count=1)  # "2 Federal income tax withheld": the box number is not the label
    for label, field in labels:
        match = _pattern(label).search(text)
        if match:
            return label, field, _after_label(text[match.end() :])
    return _near_label(text, labels) if fuzzy else None


def _after_label(rest: str) -> str:
    return re.sub(r"^\.\s+", "", rest).strip(" :\t-–")  # "Gross pay. $2,729.69": the dot ends the label


FUZZY_LETTERS = 6


def _near_label(text: str, labels: list[tuple[str, FieldSpec]]) -> tuple[str, FieldSpec, str] | None:
    """A label one edit away from the first words of an OCR cell, longest label first. When the same words are
    as near to a label of another field, nothing is guessed."""
    tokens = text.split()
    for label, field in labels:
        wanted = words(label)
        if len(wanted.replace(" ", "")) < FUZZY_LETTERS:
            continue
        size = len(wanted.split())
        sizes = range(max(1, size - 1), min(len(tokens), size + 1) + 1)
        found = next((k for k in sizes if _edits(words(" ".join(tokens[:k])), wanted) <= 1), None)
        if found is None:
            continue
        start = words(" ".join(tokens[:found]))
        if any(f is not field and _edits(start, words(o)) <= 1 for o, f in labels):
            return None  # "Employe" is as near to Employer as to Employee
        return label, field, _after_label(" ".join(tokens[found:]))
    return None


def _edits(a: str, b: str) -> int:
    """Levenshtein distance, cut off at 2."""
    if abs(len(a) - len(b)) > 1:
        return 2
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        if min(current) > 1:
            return 2
        previous = current
    return min(previous[-1], 2)


def _is_label(text: str, labels: list[tuple[str, FieldSpec]]) -> bool:
    return _at_start(text, labels) is not None


def _value(field: FieldSpec, text: str, labels: list[tuple[str, FieldSpec]]) -> str | None:
    """The value at the start of text: the longest run of up to five words that reads as the field's type."""
    text = text.strip()
    if not text or _is_label(text, labels):
        return None
    if field.pattern:
        return read_text(field, text)
    if field.type is FieldType.text:
        if not re.match(r"[A-Z0-9]", text) or (not field.pattern and not re.search(r"[A-Za-z]{2}", text)):
            return (
                None  # a name starts with a capital or digit and has letters: not "the order of", not 333.80
            )
        starts = [
            m.start()
            for label, f in labels
            if f is not field and (m := _inside(text, label)) and m.start() > 0
        ]
        cut = min(starts, default=len(text))
        text = text[:cut].strip(" ,;:·")
        if not text or len(text) > MAX_TEXT or DISTRACTORS.search(text) or re.search(r"[()]", text):
            return None
        return read_text(field, text)
    tokens = text.split()
    for size in range(min(5, len(tokens)), 0, -1):
        printed = " ".join(tokens[:size])
        if field.type is FieldType.money and BARE.fullmatch(printed):
            continue  # "2" beside a caption is a box number, not $2.00
        value = read_text(field, printed)
        if value is not None:
            return value
    return None


def _inside(text: str, label: str) -> re.Match[str] | None:
    parts = words(label).split()
    return re.search(r"(?<!\w)" + r"\W+".join(map(re.escape, parts)) + r"(?=\W|$)", text, re.IGNORECASE)


def _column_headers(document: CanonicalDocument) -> dict[str, str]:
    blocks = {b.id: b for b in document.blocks}
    found = {}
    for table in document.tables:
        for row in table.rows:
            for k, block_id in enumerate(row):
                if block_id and k < len(table.header):
                    found[block_id] = blocks[table.header[k]].text
    return found


def _column_headers_only(document: CanonicalDocument, schema: DocSchema) -> set[str]:
    """Header cells of tables whose header names at least two columns of a schema table, such as Date and Money
    out: there "Money out" names a column, not the total. Other header rows are ordinary labels."""
    blocks = {b.id: b for b in document.blocks}
    columns = [c for f in schema.fields for c in f.columns]
    found: set[str] = set()
    for table in document.tables:
        named = sum(any(column_role(blocks[h].text, c) for c in columns) for h in table.header if h in blocks)
        if named >= 2:
            found.update(table.header)
    return found


def _overlaps(a: Block, b: Block) -> bool:
    if a.location.kind != "page_box" or b.location.kind != "page_box":
        return False
    return min(a.location.x1, b.location.x1) > max(a.location.x0, b.location.x0)


def _near(layout: Layout, n: int, step: int) -> int | None:
    """The next line up or down on the same page, if close; any next line where positions are unknown."""
    m = n + step
    if not 0 <= m < len(layout.lines):
        return None
    here, there = layout.lines[n], layout.lines[m]
    if here.positioned:
        height = max(here.bottom - here.top, 0.005)
        gap = there.top - here.bottom if step > 0 else here.top - there.bottom
        if there.page != here.page or gap > 2.5 * height:
            return None
    return m


def _anchored(
    field: FieldSpec,
    labels: list[tuple[str, FieldSpec]],
    layout: Layout,
    n: int,
    i: int,
    rest: str,
    header_of: dict[str, str],
    notes: list[str],
    *,
    boxed: bool = False,
    below_from: int | None = None,
) -> list[tuple[str, Block, str]]:
    """The value of a label: [(value, its cell, how it was found)]; two for a box caption with a value both above
    and below it, none when nothing reads as the field's type."""
    line = layout.lines[n]
    cell = line.cells[i]
    own = " ".join(field.labels)
    connector = field.type is FieldType.text and (
        re.fullmatch(r"[a-z]+( [a-z]+){0,2}", rest)
        or (boxed and re.fullmatch(r",?\s*[a-z][A-Za-z ,]*", rest))
    )
    if connector:
        rest = ""  # "Pay to the order of", "Employer's name, address, and ZIP code": the caption runs on
    elif rest:
        value = _value(field, rest + _continuation(layout, n, cell, field, rest, labels), labels)
        if value is None:
            value = _value(field, rest, labels)
        return [(value, cell, "same_line")] if value is not None else []
    for right in line.cells[i + 1 :]:
        if _is_label(right.text, labels):
            break
        header = header_of.get(right.id, "")
        if DISTRACTORS.search(header) and not DISTRACTORS.search(own):
            continue  # a year-to-date or pending column
        value = _value(field, right.text, labels)
        if value is not None:
            return [(value, right, "right_of_label")]
        break
    if connector and not boxed:
        return []
    if boxed and line.positioned:  # a caption line holds other captions: each box is read in its own column
        found = []
        for step, start in ((1, n if below_from is None else below_from), (-1, n)):
            hit = _in_box(field, labels, layout, start, cell, step)
            if hit is not None and all(hit[0] != v for v, _, _ in found):
                found.append(hit)
        if found:
            return found
        notes.append(f"rules: {field.name} box caption found, no value in its box")
        return []
    if connector:
        return []
    label_line_has_values = any(
        _value(field, c.text, labels) is not None for c in line.cells if c is not cell
    )
    for step, how in ((1, "below_label"), (-1, "above_label")):
        if step == -1 and label_line_has_values:
            break
        m = _near(layout, n, step)
        if m is None:
            continue
        other = layout.lines[m]
        if line.positioned:
            options = [c for c in other.cells if _overlaps(c, cell)]
        else:
            options = [other.cells[i]] if i < len(other.cells) and len(line.cells) == len(other.cells) else []
        for option in options[:1]:
            value = _value(field, option.text, labels)
            if value is not None:
                return [(value, option, how)]
    if len(line.cells) == 2 and i == 1:
        value = _value(field, line.cells[0].text, labels)
        if value is not None:
            return [(value, line.cells[0], "left_of_label")]
    notes.append(f"rules: {field.name} label found, no value beside it")
    return []


def _wrapped(layout: Layout, n: int, cell: Block) -> tuple[int, Block] | None:
    """The rest of a box caption wrapped onto the next line: lower-case words starting where the caption starts."""
    m = _near(layout, n, 1)
    if m is None or not layout.lines[n].positioned:
        return None
    for other in layout.lines[m].cells:
        if abs(other.location.x0 - cell.location.x0) < 0.01 and re.fullmatch(r"[a-z][a-z ,.'-]*", other.text):
            return m, other
    return None


def _in_box(
    field: FieldSpec, labels: list[tuple[str, FieldSpec]], layout: Layout, start: int, cell: Block, step: int
) -> tuple[str, Block, str] | None:
    """The value under (step 1) or over (step -1) a box caption, in its column: the first cell that overlaps it on
    a nearby line, past lines that print nothing there; another caption ends the search."""
    here = layout.lines[start]
    height = max(here.bottom - here.top, 0.005)
    m = start
    for _ in range(BOX_LINES):
        m += step
        if not 0 <= m < len(layout.lines):
            return None
        other = layout.lines[m]
        gap = other.top - here.bottom if step > 0 else here.top - other.bottom
        if other.page != here.page or gap > BOX_GAP * height:
            return None
        options = [c for c in other.cells if _overlaps(c, cell)]
        if not options:
            continue
        if _is_label(options[0].text, labels):
            return None  # the next box's caption
        value = _value(field, options[0].text, labels)
        return (
            (value, options[0], "below_in_box" if step > 0 else "above_in_box") if value is not None else None
        )
    return None


def _continuation(
    layout: Layout, n: int, cell: Block, field: FieldSpec, rest: str, labels: list[tuple[str, FieldSpec]]
) -> str:
    """A value wrapped onto the next line inside the same narrow block: ' Halloway', ' 2026'."""
    line = layout.lines[n]
    m = _near(layout, n, 1)
    if not line.positioned or m is None:
        return ""
    below = layout.lines[m]
    if below.top - line.bottom > 0.6 * (line.bottom - line.top):
        return ""
    for other in below.cells:
        box, own = other.location, cell.location
        if abs(box.x0 - own.x0) < 0.01 and box.x1 <= own.x1 + 0.02 and not _is_label(other.text, labels):
            if field.type is FieldType.text and not re.fullmatch(r"[A-Z][a-z'-]+", other.text):
                return ""
            if field.type is not FieldType.text and _value(field, rest, labels) is not None:
                return ""
            return " " + other.text
    return ""


def _in_sentence(text: str, labels: list[tuple[str, FieldSpec]]) -> list[tuple[FieldSpec, str]]:
    """Money and dates named inside a sentence: 'your net pay this period is $1,234.56'."""
    found = []
    taken: set[str] = set()
    for label, field in labels:
        if field.type not in {FieldType.money, FieldType.date} or field.name in taken:
            continue
        match = _inside(text, label)
        if match is None or match.start() == 0:
            continue
        before, after = text[: match.start()], text[match.end() :]
        if DISTRACTORS.search(before) or DISTRACTORS.search(after[:40]):
            continue
        tokens = after.split()
        for start in range(min(len(tokens), 6)):
            value = _value(field, " ".join(tokens[start : start + 5]).strip(" .,;"), labels)
            if value is not None:
                found.append((field, value))
                taken.add(field.name)
                break
            if _is_label(" ".join(tokens[start:]), labels):
                break
    return found


def candidates_for(run: EngineRun, field: str) -> list[Candidate]:
    return [c for c in run.candidates if c.field == field]
