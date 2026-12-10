"""Which open fields go to which AI engine, and why; and which readings count as independent (spec 6.5).

A field stops when a check confirms it, when two independent readings agree, or when it is not must-not-miss and
has one clear reading with no failing check over it. Otherwise text AI is asked for questions of meaning, unread
fields, disagreements, failing checks on native text and must-not-miss fields; vision is asked where OCR is weak.
Tables go to the column map, and to vision when OCR read them. Nothing is called here.
"""

import itertools

from docparser.contracts.base import Model
from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import Block, CanonicalDocument, Origin
from docparser.contracts.result import Color, FieldResult, Reason
from docparser.contracts.values import FieldType
from docparser.evaluation.compare import _canonical
from docparser.registry.model import DocSchema, FieldSpec

VISION_BELOW = 0.9  # a cited OCR word scoring under this is weak
KIND = {
    Engine.native: "code",
    Engine.rules: "code",
    Engine.column_map: "code",
    Engine.text_ai: "text",
    Engine.vision_ai: "vision",
}


class Escalation(Model):
    text: dict[str, str] = {}  # field -> why text AI is asked
    vision: dict[str, str] = {}  # field -> why a crop is read, in the order crops are taken
    skipped: dict[str, str] = {}  # field -> why neither is asked


def cited_blocks(candidate: Candidate, document: CanonicalDocument) -> list[Block]:
    by_id = {b.id: b for b in document.blocks}
    return [by_id[i] for e in candidate.evidence for i in e.block_ids if i in by_id]


def on_one_line(blocks: list[Block]) -> bool:
    """Every positioned block shares a printed line with every other (their heights overlap by at least half the
    smaller one). Blocks without a position on a page say nothing against it."""
    boxes = [b.location for b in blocks if b.location.kind == "page_box"]
    for p, q in itertools.combinations(boxes, 2):
        overlap = min(p.y1, q.y1) - max(p.y0, q.y0)
        if p.page != q.page or overlap < 0.5 * min(p.y1 - p.y0, q.y1 - q.y0):
            return False
    return True


def independent(a: Candidate, b: Candidate, document: CanonicalDocument) -> bool:
    """Code and text AI are independent only when every block either cites is native (characters cannot be misread).
    Vision is independent of a code reading of OCR text only when the code reading's label sits on its value's line:
    the crop is placed on the blocks the reading cites, so vision then sees the label beside the value and decides for
    itself. When the label is on another line (a box grid's caption above or below its value), vision re-reads the box
    code chose, not which box is the field's; and when text AI chose the value, the crop is placed where text AI
    pointed. Both are one reading. Anything else is one reading."""
    kinds = {KIND.get(a.engine), KIND.get(b.engine)}
    if None in kinds or len(kinds) == 1 or kinds == {"vision", "text"}:
        return False
    if "vision" in kinds:
        code = a if KIND.get(a.engine) == "code" else b
        return on_one_line(cited_blocks(code, document))
    cited = cited_blocks(a, document) + cited_blocks(b, document)
    return bool(cited) and all(block.origin is Origin.native for block in cited)


def same_value(spec: FieldSpec, a: object, b: object) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        if not (isinstance(a, list) and isinstance(b, list)):
            return False

        def rows(value: list) -> list:
            return sorted(tuple(_canonical(c.type, r.get(c.name)) for c in spec.columns) for r in value)

        return rows(a) == rows(b)
    return _canonical(spec.type, a) == _canonical(spec.type, b)


def agree(spec: FieldSpec, value: object, candidates: list[Candidate], document: CanonicalDocument) -> bool:
    """Two independent accepted readings of this value."""
    same = [c for c in candidates if not c.rejected_reason and same_value(spec, c.value, value)]
    return any(independent(a, b, document) for a, b in itertools.combinations(same, 2))


def escalate(document: CanonicalDocument, schema: DocSchema, results: dict[str, FieldResult]) -> Escalation:
    found = Escalation()
    low_pages = {int(w.split(":")[1]) for w in document.warnings if w.startswith("low_ocr:")}
    by_id = {b.id: b for b in document.blocks}
    vision: list[tuple[int, str, str]] = []
    for spec in schema.fields:
        result = results.get(spec.name)
        if result is None:
            continue
        name, value = spec.name, result.value
        cited = [by_id[i] for e in result.evidence for i in e.block_ids if i in by_id]
        ocr = [b for b in cited if b.origin is Origin.ocr]
        # a check that could not judge its inputs (CheckResult.warn) casts no doubt on them. Not signatures.fails() on
        # purpose: a failing no_duplicates still counts here, which keeps AI requests as recorded
        failing = [c for c in result.checks if not c.passed and not c.warn]
        weak = any(
            (b.ocr_score is not None and b.ocr_score < VISION_BELOW) or b.location.page in low_pages
            for b in ocr
        )
        read = value not in (None, [])
        if result.color is Color.green:
            found.skipped[name] = "settled by a check" if result.reason is Reason.confirmed else "confirmed"
            continue
        if read and agree(spec, value, result.candidates, document) and not failing:
            found.skipped[name] = "two independent readings agree"
            continue
        if spec.type is FieldType.table:
            if read and ocr:
                vision.append((2, name, "OCR table"))
            else:
                found.skipped[name] = "tables go to the column map"
            continue
        if read and ocr and spec.type is not FieldType.yes_no:
            if failing:
                vision.append((0, name, "check failed on OCR text"))
            elif weak:
                vision.append((1, name, "low OCR score"))
        if spec.semantic:
            found.text[name] = "semantic"
        elif not read:
            found.text[name] = "not read"
        elif result.reason is Reason.readings_disagree and not failing:
            found.text[name] = "readings disagree"
        elif failing and not ocr:
            found.text[name] = "check failed on native text"
        elif spec.must_not_miss:
            found.text[name] = "must not miss"
        elif not any(v[1] == name for v in vision):
            found.skipped[name] = "one clear reading" if not failing else "check failed on OCR text; no crop"
    for _, name, why in sorted(vision, key=lambda v: v[0]):
        found.vision[name] = why
    return found
