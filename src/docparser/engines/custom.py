"""Custom questions (spec 6.7): a user's own question on any document.

A question becomes a field named q1, q2... with `custom` set. It is a question of meaning, so code engines never
read it; escalation sends it to text AI as "semantic", in a request of its own (text_ai.v3, which frames the
questions as data), after every engine has finished with the schema's own fields. Those fields, their requests,
values and colours are therefore the same with and without questions. A question has no labels to search for, so a
document that fits in one request is sent whole. An answer needs a line and a quote like any text AI answer, so a
question never goes to vision (a vision reading has no quote). Every answer is at most yellow: custom questions are
not measured. Questions are never written into the repo.
"""

from decimal import Decimal
from pathlib import Path

import yaml

from docparser.ai.runtime import AIRuntime
from docparser.contracts.candidate import Engine
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult
from docparser.contracts.values import FieldType
from docparser.engines.base import EngineRun, not_asked
from docparser.engines.retrieval import MAX_CHARS, Line, lines_of, retrieve
from docparser.engines.text_ai import run_text_ai
from docparser.registry.draft import MAX_QUESTION_CHARS, _clean
from docparser.registry.model import DocSchema, FieldSpec
from docparser.resolve.escalate import escalate
from docparser.resolve.resolver import resolve

QUESTIONS = Path(__file__).parents[3] / "config" / "questions.yaml"
YES_NO_STARTS = {"is", "are", "does", "do", "did", "can", "will", "was", "has", "have"}
TASK = "custom_question"
QUESTION_USD = Decimal(
    "0.0015"
)  # each document's allowance for its questions' request, above the schema's cap
TOKENS_PER_QUESTION, MIN_TOKENS, MAX_TOKENS = 150, 300, 1500
NOT_MEASURED = "a custom question, not measured"
TEXT_ONLY = "a custom question goes to text AI only"
NO_VISION = "a custom question needs a line and a quote, and a vision reading has no quote to check"


def custom_field(question: str, field_type: FieldType | None = None, index: int = 1) -> FieldSpec:
    """A user's question as a field: name "q<index>", semantic, custom. Without a type, a question that starts with
    is/are/does/do/did/can/will/was/has/have is yes/no, anything else text."""
    text = _clean(question, MAX_QUESTION_CHARS)
    if text is None:
        raise ValueError(f"a question is one line of text, 1 to {MAX_QUESTION_CHARS} characters")
    if field_type is FieldType.table:
        raise ValueError("a question cannot be answered as a table")
    if field_type is None:
        first = text.split()[0].casefold().strip("\"'(")
        field_type = FieldType.yes_no if first in YES_NO_STARTS else FieldType.text
    return FieldSpec(name=f"q{index}", type=field_type, question=text, semantic=True, custom=True)


def with_questions(schema: DocSchema, questions: list[FieldSpec]) -> DocSchema:
    """The schema with the questions appended: same id and version. A question whose name the schema (or an earlier
    question) already uses takes the next free q<n>."""
    taken = {f.name for f in schema.fields}
    added, n = [], 1
    for question in questions:
        name = question.name
        while name in taken:
            name, n = f"q{n}", n + 1
        taken.add(name)
        added.append(question.model_copy(update={"name": name, "semantic": True, "custom": True}))
    return DocSchema.model_validate(schema.model_dump() | {"fields": [*schema.fields, *added]})


def load_questions(
    registry: dict[str, DocSchema],
    path: Path = QUESTIONS,
    unregistered: set[str] | frozenset[str] = frozenset(),
) -> dict[str, list[tuple[FieldSpec, str]]]:
    """config/questions.yaml: {type: [{question, as, answer_field}]} -> type -> [(field, answer_field)]. The
    answer_field names the schema field whose truth scores the answer. A type in `unregistered` (a real set's type
    that no schema describes, such as card_agreement) has no schema to check against: its answer_field names a field
    of that set's truth."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    known = {schema.id: schema for schema in registry.values()}
    found: dict[str, list[tuple[FieldSpec, str]]] = {}
    for type_id, entries in raw.items():
        if type_id not in known and type_id not in unregistered:
            raise ValueError(f"{path.name}: unknown type '{type_id}'")
        found[type_id] = []
        for index, entry in enumerate(entries, 1):
            answer = entry["answer_field"]
            if type_id in known and answer not in {f.name for f in known[type_id].fields}:
                raise ValueError(f"{path.name}: {type_id} has no field '{answer}'")
            kind = FieldType(entry["as"]) if entry.get("as") else None
            found[type_id].append((custom_field(entry["question"], kind, index), answer))
    return found


def whole_or_retrieved(
    document: CanonicalDocument, schema: DocSchema, fields: list[str]
) -> tuple[list[Line], int]:
    """A question has no labels to search for, and its words need not be printed: a document whose visible lines fit
    in one request is sent whole, in order; a longer one goes through the same search as the schema's fields."""
    found = lines_of(document)
    if sum(len(text) + 6 for _, text in found) > MAX_CHARS:  # "L12: " and the line break, as retrieval counts
        return retrieve(document, schema, fields)
    return [Line(alias=f"L{n}", block_ids=ids, text=text) for n, (ids, text) in enumerate(found, 1)], len(
        found
    )


def _code_skips(engine: Engine, schema: DocSchema) -> EngineRun:
    run = not_asked(engine, schema, TEXT_ONLY)
    run.notes = [f"{engine.value}: not read by code: {TEXT_ONLY}"]
    return run


def answer_questions(
    document: CanonicalDocument,
    schema: DocSchema,
    questions: list[FieldSpec],
    ai: AIRuntime | None,
    *,
    vision: bool = False,
) -> dict[str, FieldResult]:
    """The questions' results, resolved on their own (no checks: a schema's checks never cover a question). Called
    after the schema's fields are done; with `ai` it makes one text AI request for all the questions."""
    full = with_questions(schema, questions)
    only = full.model_copy(update={"fields": [f for f in full.fields if f.custom], "checks": []})
    runs = [
        _code_skips(Engine.native, only),
        _code_skips(Engine.rules, only),
        not_asked(Engine.column_map, only, TEXT_ONLY),
    ]
    asked = escalate(document, only, resolve(document, only, runs)).text  # each: "semantic"
    if ai is not None:
        ai.extra_usd += QUESTION_USD
    tokens = min(MAX_TOKENS, max(MIN_TOKENS, TOKENS_PER_QUESTION * (len(asked) + 1)))
    text = run_text_ai(
        document, only, asked, ai, task=TASK, max_output_tokens=tokens, select=whole_or_retrieved
    )
    text.asked = dict(asked)
    runs.append(text)
    if vision:
        runs.append(not_asked(Engine.vision_ai, only, NO_VISION))
    return resolve(document, only, runs)
