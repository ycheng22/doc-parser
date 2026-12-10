"""Lexical search over the visible text of a document, for text AI (spec 6.5, no vector database).

The document is cut into lines: a printed or OCR line, a table row of a sheet or CSV, a block element of HTML, Word
or Markdown, a key of JSON or XML. Each asked field's labels and question words are scored against the lines with
BM25; the best lines go out with the line before and after, together with the first lines of the document, where
titles and issuer names sit. Hidden blocks are never searched or sent.
"""

import math
import re
from collections import Counter

from docparser.contracts.base import Model
from docparser.contracts.document import Block, BlockKind, CanonicalDocument
from docparser.engines.base import words
from docparser.engines.tables import _line_key
from docparser.registry.model import DocSchema

MAX_CHARS = 6000  # document text per request
TOP_PER_FIELD = 5  # best-scoring lines per field, each with NEIGHBOURS lines before and after
NEIGHBOURS = 2  # a sentence wrapped over short lines (photos, narrow columns) stays whole
FIRST_LINES = 5  # always sent: the top of the document
K1, B = 1.5, 0.75
STOP = set(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "does",
        "do",
        "for",
        "from",
        "if",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "the",
        "this",
        "that",
        "to",
        "was",
        "were",
        "what",
        "which",
        "who",
        "with",
        "any",
        "be",
        "been",
        "has",
        "have",
        "no",
        "not",
        "yes",
        "unknown",
        "only",
        "even",
        "such",
        "other",
        "than",
        "into",
        "these",
        "those",
        "there",
    ]
)


class Line(Model):
    alias: str  # "L1", "L2"... saves tokens
    block_ids: list[str]  # every block the line is made of; the evidence cites them all
    text: str


def _unit(block: Block, media_type: str) -> str | None:
    location = block.location
    if location.kind == "page_box":
        return block.id if block.kind is BlockKind.line else None  # words and cells repeat their line
    if location.kind == "csv_cell":
        return f"row{location.row}"
    if location.kind == "cell":
        return f"{location.sheet}!{re.sub(r'[A-Z]+', '', location.address)}"
    if block.kind is BlockKind.key_value:
        return block.id
    return _line_key(block, media_type)


def _text(block: Block) -> str:
    """A key of JSON or XML is shown with its key name, which says what the value is."""
    if block.kind is BlockKind.key_value and block.location.kind == "node":
        key = block.location.path.rstrip("/").rsplit("/", 1)[-1]
        name = words(re.sub(r"\[\d+\]$", "", key).lstrip("@"))
        return f"{name}: {block.text}" if name else block.text
    return block.text


def lines_of(document: CanonicalDocument) -> list[tuple[list[str], str]]:
    """Every visible line in document order: block IDs and text."""
    units: dict[str, list[Block]] = {}
    for block in document.blocks:
        if block.hidden or not block.text.strip():
            continue
        key = _unit(block, document.media_type)
        if key is not None:
            units.setdefault(key, []).append(block)
    return [([b.id for b in blocks], " ".join(_text(b) for b in blocks)) for blocks in units.values()]


def _stem(word: str) -> str:
    """Plurals fold to their singular: "refunds" finds "refund", "fees" finds "fee"."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _terms(text: str) -> list[str]:
    return [_stem(w) for w in words(text).split() if w not in STOP]


def _bm25(query: list[str], documents: list[list[str]]) -> list[float]:
    count = len(documents)
    average = sum(len(d) for d in documents) / count if count else 0
    frequency = Counter(term for d in documents for term in set(d))
    scores = []
    for terms in documents:
        found, score = Counter(terms), 0.0
        for term in dict.fromkeys(query):  # each term once, in query order: a set's order varies by hash seed
            if term not in found:
                continue
            idf = math.log(1 + (count - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = found[term]
            score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * len(terms) / (average or 1)))
        scores.append(score)
    return scores


def retrieve(document: CanonicalDocument, schema: DocSchema, fields: list[str]) -> tuple[list[Line], int]:
    """The lines to send for these fields, and how many visible lines were searched."""
    found = lines_of(document)
    if not found:
        return [], 0
    terms = [_terms(text) for _, text in found]
    priority: dict[int, float] = {}

    def keep(index: int, score: float) -> None:
        if 0 <= index < len(found):
            priority[index] = max(priority.get(index, 0.0), score)

    best = 0.0
    for name in fields:
        spec = schema.field(name)
        query = _terms(" ".join([*spec.labels, spec.question, name.replace("_", " ")]))
        scores = _bm25(query, terms)
        top = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i])[:TOP_PER_FIELD]
        for i in top:
            keep(i, scores[i])
            for step in range(1, NEIGHBOURS + 1):
                keep(i - step, scores[i] / (2 * step))
                keep(i + step, scores[i] / (2 * step))
            best = max(best, scores[i])
    for i in range(min(FIRST_LINES, len(found))):
        keep(i, 0.75 * best or 1.0)
    chosen = sorted(priority, key=lambda i: -priority[i])
    size, kept = 0, []
    for i in chosen:
        length = len(found[i][1]) + 6  # "L12: " and the line break
        if size + length > MAX_CHARS:
            continue
        size += length
        kept.append(i)
    lines = [
        Line(alias=f"L{n}", block_ids=found[i][0], text=found[i][1]) for n, i in enumerate(sorted(kept), 1)
    ]
    return lines, len(found)
