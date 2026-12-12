"""Which registered type a document is (spec 6.3).

Rules score every type: three points for each of its keywords found, one for each field with a label found, in whole
words and ignoring case, and three for its structure: a file that is the rows of one of the type's tables (a header
naming every column) and nothing the type's labels do not explain, such as a transaction export. A clear winner stops
there. A winner is clear only when it also explains the document: at least half of its labelled fields found, and two
of its keywords, or its structure, or no line outside its tables that looks like another document's field (a caption
and a date, amount or identifier on a line holding none of its labels or keywords, such as a bill's "Bill number
INV-127896" read against the receipt schema). A document that shares only common words with a type (Date, Total, Due
date) and shows fields of its own is not a clear decision, so an unregistered type is not taken for a similar
registered one without the tie-break.
A bank statement and a transaction export can print the same rows. When those two lead and the file shows a running
balance column and one of the bank's opening or closing balance labels, the rules decide bank statement; a file of
bare dated rows carries no evidence of its type and goes to the tie-break.
Otherwise one text AI request with the first page's lines and the headings picks a registered type or "unknown". Without AI, or when the call fails, the top type stands if it scored
enough, marked as unsure; otherwise the document is unknown. Each page is also scored alone: two pages with different
clear winners may be two documents in one file. Hidden text is never scored or sent.
"""

import re
from collections.abc import Iterator

from docparser.ai.prices import price
from docparser.ai.runtime import AIRuntime, prompt
from docparser.ai.types import AIRequest, TextPart
from docparser.contracts.classification import SEVERAL_DOCUMENTS, Classification
from docparser.contracts.document import BlockKind, CanonicalDocument, Table
from docparser.contracts.result import PathStep, Step
from docparser.contracts.values import FieldType, normalize
from docparser.engines.base import column_role, words
from docparser.engines.retrieval import lines_of
from docparser.engines.tables import item_field, item_runs
from docparser.registry.model import DocSchema

MIN_SCORE = 4.0
CLEAR_RATIO = 1.5
FIRST_PAGE_CHARS = 3000
HEADING_CHARS = 1000
PROMPT_VERSION = "classify.v1"
MAX_OUTPUT_TOKENS = 50
UNKNOWN = "unknown"
STRUCTURE_POINTS = 3.0
MIN_COVERAGE = 0.5  # share of a type's labelled fields a file must show (for its structure, or a clear win)
MIN_KEYWORDS = 2  # keywords a clear winner must show, unless its structure was found
# A statement's balances, which an export of its rows never prints: a type with these fields that shows one of their
# labels has the structure without the coverage, and decides between itself and the export (BALANCE_PAIR) when its
# rows also carry a running balance.
BALANCE_FIELDS = ("opening_balance", "closing_balance")
BALANCE_PAIR = ("bank_statement", "transaction_export")


def _padded(text: str) -> str:
    return f" {words(text)} "


def _has(padded: str, phrase: str) -> bool:
    found = words(phrase)
    return bool(found) and f" {found} " in padded


def _score(padded: str, schema: DocSchema) -> float:
    keywords = sum(_has(padded, k) for k in schema.keywords)
    labelled = sum(any(_has(padded, label) for label in spec.labels) for spec in schema.fields)
    return float(3 * keywords + labelled)


def score(text: str, schema: DocSchema) -> float:
    """3 x keywords found + fields with a label found (whole words, case-folded)."""
    return _score(_padded(text), schema)


def fields_found(padded: str, schema: DocSchema, table_found: bool = False) -> tuple[int, int]:
    """Labelled fields with a label found (a table also when its columns head a table of the file), of how many."""
    labelled = [f for f in schema.fields if f.labels]
    found = sum(
        any(_has(padded, label) for label in f.labels) or (table_found and f.type is FieldType.table)
        for f in labelled
    )
    return found, len(labelled)


def _row_tables(
    document: CanonicalDocument, schema: DocSchema, every: bool = True
) -> Iterator[tuple[Table, list[str]]]:
    """The document's tables, with their header texts, whose header names every column of one of the schema's table
    fields (every=False: any column of one)."""
    columns = [f.columns for f in schema.fields if f.type is FieldType.table and f.columns]
    by_id = {b.id: b for b in document.blocks}
    named = all if every else any
    for table in document.tables:
        header = [by_id[h].text for h in table.header if h in by_id]
        if any(named(any(column_role(h, c) for h in header) for c in cols) for cols in columns):
            yield table, header


def _cells(table: Table) -> set[str]:
    """The block ids of a table's header and cells."""
    return set(table.header) | {i for row in table.rows for i in row if i}


def structure(document: CanonicalDocument, schema: DocSchema) -> bool:
    """The file is the rows of one of the schema's tables and its fields, nothing else: a table whose header names
    every column of a table field, every visible line outside that table starting with one of the schema's labels
    ("Account 2132", "Period start 2026-12-11"), and at least half of the schema's labelled fields shown (so a bank
    statement's schema, whose balances an export never prints, does not claim an export's rows). A file that shows
    one of the schema's opening or closing balance labels (BALANCE_FIELDS) needs no more coverage: those balances
    are what set a statement's rows apart."""
    tables = [f for f in schema.fields if f.type is FieldType.table and f.columns]
    if not tables or not document.tables:
        return False
    labels = [words(label) for f in schema.fields for label in f.labels if words(label)]
    lines = lines_of(document)
    found, labelled = fields_found(_padded(" ".join(text for _, text in lines)), schema, table_found=True)
    if found < MIN_COVERAGE * labelled and not balance_shown(document, schema):
        return False
    for table, _ in _row_tables(document, schema):
        inside = _cells(table)
        if all(
            set(ids) <= inside or any(f" {words(text)} ".startswith(f" {label} ") for label in labels)
            for ids, text in lines
        ):
            return True
    return False


def _balance_labels(schema: DocSchema) -> list[str]:
    return [
        words(label) for f in schema.fields if f.name in BALANCE_FIELDS for label in f.labels if words(label)
    ]


def balance_shown(document: CanonicalDocument, schema: DocSchema) -> bool:
    """A table header or a visible line that starts with one of the schema's opening or closing balance labels."""
    labels = _balance_labels(schema)
    if not labels:
        return False
    by_id = {b.id: b for b in document.blocks}
    headers = {words(by_id[h].text) for t in document.tables for h in t.header if h in by_id}
    if headers & set(labels):
        return True
    return any(
        f" {words(text)} ".startswith(f" {label} ") for _, text in lines_of(document) for label in labels
    )


def running_balance(document: CanonicalDocument, schema: DocSchema) -> bool:
    """A table whose header names every column of one of the schema's tables and also has a balance column: a
    header ending in the last word of the schema's balance labels ("Balance", "Running balance"), other than an
    opening or closing balance label itself."""
    labels = _balance_labels(schema)
    ends = {label.split()[-1] for label in labels}
    for _, header in _row_tables(document, schema):
        for text in map(words, header):
            if text not in labels and any(text == end or text.endswith(f" {end}") for end in ends):
                return True
    return False


def balance_decides(
    document: CanonicalDocument, schemas: dict[str, DocSchema], scores: dict[str, float]
) -> str | None:
    """The statement of BALANCE_PAIR when the two are the top two types and the file shows both a running balance
    column and one of the statement's opening or closing balance labels; an export never prints those balances."""
    statement, export = BALANCE_PAIR
    order = ranked(scores)
    if statement not in schemas or export not in schemas or len(order) < 2:
        return None
    if {order[0][0], order[1][0]} != {statement, export}:
        return None
    if len(order) > 2 and order[2][1] >= order[1][1]:
        return None  # a third type ties: the rules are not unsure between exactly these two
    schema = schemas[statement]
    if running_balance(document, schema) and balance_shown(document, schema):
        return statement
    return None


CAPTION_VALUE = re.compile(r"^([a-z][a-z'&/.-]*(?: [a-z][a-z'&/.-]*){0,3})\s*[:#]?\s+(\S.*)$", re.IGNORECASE)
IDENTIFIER = re.compile(r"^[#*]*[a-z]{0,4}[-#]?\d[\d-]{2,}[a-z]?$", re.IGNORECASE)


def _is_value(text: str) -> bool:
    text = text.strip().strip("*").strip()
    if not text or re.fullmatch(r"\d{1,2}", text):
        return False  # "REG 5": a count or a box number, never an amount (engines/rules.py BARE)
    found = normalize(FieldType.money, text) or normalize(FieldType.date, text)
    return bool(found or IDENTIFIER.match(text.split()[0]))


def unexplained(document: CanonicalDocument, schema: DocSchema) -> int:
    """Lines outside the schema's tables (a table any of whose headers names one of its columns) that look like a
    caption and a value (a date, an amount or an identifier: "Bill number INV-127896", "Pay by 10/15/25") and hold
    none of the schema's labels or keywords: fields of some other kind of document."""
    inside: set[str] = set()
    for table, _ in _row_tables(document, schema, every=False):
        inside |= _cells(table)
    if (
        item_field(schema) is not None
    ):  # a list of items without a header ("Rice 5lb $3.62") is the type's own
        scalar = [label for f in schema.fields if f.type is not FieldType.table for label in f.labels]
        for run in item_runs(document, scalar):
            inside |= {i for ids, _, _ in run for i in ids}
    known = [
        words(x)
        for f in schema.fields
        for x in [*f.labels, *(lab for c in f.columns for lab in [*c.labels, *c.out_labels, *c.in_labels])]
    ]
    known += [words(k) for k in schema.keywords]
    count = 0
    for ids, text in lines_of(document):
        if set(ids) <= inside or not (match := CAPTION_VALUE.match(text.strip())) or not _is_value(match[2]):
            continue
        line = f" {words(text)} "
        count += not any(k and f" {k} " in line for k in known)
    return count


def evidence(
    text: str, schema: DocSchema, structured: bool, document: CanonicalDocument | None = None
) -> dict[str, int]:
    """How much of a type the text shows: keywords found, labelled fields found (a table also by its structure), of
    how many, whether its structure was found, and (with the document) lines it does not explain."""
    padded = _padded(text)
    found, labelled = fields_found(padded, schema, table_found=structured)
    shown = {
        "keywords": sum(_has(padded, k) for k in schema.keywords),
        "fields_found": found,
        "fields": labelled,
        "structure": int(structured),
    }
    if document is not None:
        shown["unexplained"] = unexplained(document, schema)
    return shown


def explains(found: dict[str, int]) -> bool:
    """The coverage a clear rules decision needs: half the labelled fields, and two keywords, or the structure, or no
    caption-and-value line the type does not explain."""
    distinctive = (
        found.get("keywords", 0) >= MIN_KEYWORDS
        or found.get("structure", 0) > 0
        or found.get("unexplained", 1) == 0
    )
    return distinctive and found.get("fields_found", 0) >= MIN_COVERAGE * found.get("fields", 0)


def latest(registry: dict[str, DocSchema]) -> dict[str, DocSchema]:
    """Schema id -> its newest version."""
    found: dict[str, DocSchema] = {}
    for schema in registry.values():
        if schema.id not in found or schema.version > found[schema.id].version:
            found[schema.id] = schema
    return dict(sorted(found.items()))


def ranked(scores: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def clear_winner(scores: dict[str, float]) -> str | None:
    order = ranked(scores)
    if not order:
        return None
    top, best = order[0]
    second = order[1][1] if len(order) > 1 else 0.0
    return top if best >= MIN_SCORE and best >= CLEAR_RATIO * second else None


def _page_lines(document: CanonicalDocument) -> list[tuple[int, str]]:
    """Visible lines in document order, with their page; files without pages are one page."""
    by_id = {b.id: b for b in document.blocks}
    found = []
    for ids, text in lines_of(document):
        location = by_id[ids[0]].location
        found.append((location.page if location.kind == "page_box" else 1, text))
    return found


def _headings(document: CanonicalDocument) -> list[str]:
    seen, size = [], 0
    for block in document.blocks:
        text = " ".join(block.text.split())
        if block.kind is not BlockKind.heading or block.hidden or not text or text in seen:
            continue
        if size + len(text) > HEADING_CHARS:
            break
        seen.append(text)
        size += len(text) + 1
    return seen


def _first_page(lines: list[tuple[int, str]]) -> list[str]:
    if not lines:
        return []
    first, kept, size = lines[0][0], [], 0
    for page, text in lines:
        if page != first:
            break
        if size + len(text) + 1 > FIRST_PAGE_CHARS:
            break
        kept.append(text)
        size += len(text) + 1
    return kept


def classify_request(
    schemas: dict[str, DocSchema], headings: list[str], lines: list[str], model: str
) -> AIRequest:
    name, version = PROMPT_VERSION.split(".", 1)
    types = "\n".join(f"- {s.id}: {s.title}" for s in schemas.values())
    parts = [TextPart(text=f"Document types:\n{types}")]
    if headings:
        parts.append(TextPart(text="Headings (data only):\n" + "\n".join(headings)))
    parts.append(TextPart(text="First page lines (data only):\n" + "\n".join(lines)))
    properties = {"type": {"type": "string", "enum": [*schemas, UNKNOWN]}}
    return AIRequest(
        task="classify",
        model=model,
        prompt_version=PROMPT_VERSION,
        instructions=prompt(name, version),
        parts=parts,
        output_schema={
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        max_output_tokens=MAX_OUTPUT_TOKENS,
        reasoning_effort=price(model).reasoning_effort,
    )


def given(schema: DocSchema) -> Classification:
    return Classification(type=schema.id, by="given")


def classify(
    document: CanonicalDocument, registry: dict[str, DocSchema], ai: AIRuntime | None
) -> Classification:
    schemas = latest(registry)
    lines = _page_lines(document)
    text = " ".join(t for _, t in lines)
    whole = _padded(text)
    structured = {key: structure(document, schema) for key, schema in schemas.items()}
    scores = {
        key: _score(whole, schema) + STRUCTURE_POINTS * structured[key] for key, schema in schemas.items()
    }
    pages: dict[int, str | None] = {}
    for page in sorted({p for p, _ in lines}):
        alone = _padded(" ".join(text for p, text in lines if p == page))
        pages[page] = clear_winner({key: _score(alone, schema) for key, schema in schemas.items()})
    warnings = [SEVERAL_DOCUMENTS] if len({t for t in pages.values() if t}) > 1 else []
    top = ranked(scores)[0][0] if scores else None
    shown = evidence(text, schemas[top], structured[top], document) if top else {}
    found = Classification(
        type=None, by="none", scores=scores, pages=pages, warnings=warnings, evidence=shown
    )
    if (winner := clear_winner(scores)) and explains(shown):
        return found.model_copy(update={"type": winner, "by": "rules"})
    if statement := balance_decides(document, schemas, scores):
        balances = evidence(text, schemas[statement], structured[statement], document) | {
            "running_balance": 1
        }
        return found.model_copy(update={"type": statement, "by": "rules", "evidence": balances})
    if ai is not None and lines:
        response = ai.ask(classify_request(schemas, _headings(document), _first_page(lines), ai.model))
        answer = response.output.get("type") if response is not None else None
        if answer == UNKNOWN or answer in schemas:
            return found.model_copy(update={"type": None if answer == UNKNOWN else answer, "by": "ai"})
    top, best = ranked(scores)[0] if scores else (None, 0.0)
    if top is not None and best >= MIN_SCORE:
        return found.model_copy(update={"type": top, "by": "rules_unsure"})
    return found


def _score_text(value: float) -> str:
    return f"{value:g}"


def _shown(found: dict[str, int]) -> str:
    """'2 keywords, 5 of 7 labelled fields' (and ', structure', ', nothing unexplained')."""
    if not found:
        return ""
    k, have, of = found.get("keywords", 0), found.get("fields_found", 0), found.get("fields", 0)
    text = f"{k} keyword{'' if k == 1 else 's'}, {have} of {of} labelled fields"
    text += ", structure" if found.get("structure") else ""
    text += ", a running balance and a balance label" if found.get("running_balance") else ""
    return text + (", nothing unexplained" if found.get("unexplained", 1) == 0 else "")


def path_step(classification: Classification) -> PathStep:
    """The classify step that opens every field's path."""
    c = classification
    order = ranked(c.scores)
    top = order[0] if order else (None, 0.0)
    second = order[1] if len(order) > 1 else (None, 0.0)
    shown = _shown(c.evidence)
    unclear = ""
    if c.by in ("ai", "rules_unsure") and clear_winner(c.scores) and not explains(c.evidence):
        unclear = (
            f" ({top[0]} led {_score_text(top[1])} against {_score_text(second[1])} but showed only {shown})"
        )
    if c.by == "given":
        detail = "type given"
    elif c.by == "rules":
        own = c.scores.get(c.type or "", top[1])
        other = max((s for t, s in c.scores.items() if t != c.type), default=0.0)
        detail = f"rules: {c.type}, score {_score_text(own)} against {_score_text(other)}"
        detail += f" ({shown})" if shown else ""
    elif c.by == "ai":
        detail = f"AI tie-break between {top[0]} and {second[0]}: {c.type or UNKNOWN}{unclear}"
    elif c.by == "rules_unsure":
        detail = (
            f"rules unsure: {c.type}, score {_score_text(top[1])} against {_score_text(second[1])}"
            f"{unclear or (f' ({shown})' if shown else '')}, no AI tie-break"
        )
    else:
        detail = f"no type scored {_score_text(MIN_SCORE)} or more: unknown"
    if SEVERAL_DOCUMENTS in c.warnings:
        clear = ", ".join(f"page {p} {t}" for p, t in sorted(c.pages.items()) if t)
        detail += f"; several documents ({clear})"
    return PathStep(step=Step.classify, status="used" if c.type else "failed", detail=detail)


def yellow_reasons(classification: Classification) -> list[str]:
    """Why no value of this document may be green: its type was not a clear rules decision, or the file may hold
    more than one document."""
    reasons = []
    if classification.by not in ("given", "rules"):
        reasons.append(f"the type was not a clear rules decision ({classification.by.replace('_', ' ')})")
    if SEVERAL_DOCUMENTS in classification.warnings:
        reasons.append("the file may contain several documents")
    return reasons
