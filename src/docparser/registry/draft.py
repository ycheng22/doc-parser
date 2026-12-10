"""AI-drafted schemas for documents that match no registered type (spec 6.7).

One text AI request reads the document's visible lines and proposes a schema: a title, keywords, fields (name, type,
question, labels, semantic, and columns for tables) and checks from the library. The answer is AI-authored input
built from document text, so `check_draft` keeps only what is safe and says why it dropped the rest: names must
follow the name rule, types and checks come from fixed lists, every check must be able to run (its arguments name
fields of the right kind, its constants are finite numbers), there are at most MAX_FIELDS fields, and lengths are
capped. Drafts may not set a pattern, must_not_miss, required or custom: a pattern is code-like (a regular
expression could hang the reader), and the other three change how hard the engines try. What survives is plain data
and must validate as a DocSchema; nothing in it is run. The normal engines then read the drafted fields, and every
value stays at most yellow because the schema is not measured.

Drafts are saved outside the repo, in ~/.docparser/drafts/, and `approve` copies one into the registry, after the
same private-word scan as scripts/check_public.py finds nothing in it.
"""

import os
import re
import reprlib
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import ValidationError

from docparser.ai.ledger import home
from docparser.ai.prices import price
from docparser.ai.runtime import AIRuntime, prompt
from docparser.ai.types import AIRequest, TextPart
from docparser.checks.signatures import CONSTANTS, LISTS, OPTIONAL, REQUIRED, problems
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.values import FieldType
from docparser.engines.retrieval import lines_of
from docparser.privacy import NoPrivateList, has_private, require_list
from docparser.registry.loader import SchemaError, load_registry, read_schema
from docparser.registry.model import CheckSpec, ColumnSpec, DocSchema, FieldSpec, reference_types

MAX_FIELDS = 20
DRAFT_CHARS = 6000
PROMPT_VERSION = "schema_draft.v1"
MAX_OUTPUT_TOKENS = 2000
# an unknown document's AI cap is raised by this much, so its draft leaves room for text AI
DRAFT_USD = Decimal("0.002")
NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
MAX_COLUMNS = 8
MAX_LABELS = 8
MAX_LABEL_CHARS = 60
MAX_QUESTION_CHARS = 300
MAX_TITLE_CHARS = 80
MAX_KEYWORDS = 10
MAX_CHECKS = 10
FIELD_KEYS = {"name", "type", "question", "labels", "semantic", "columns"}
COLUMN_KEYS = {"name", "type", "labels"}
CHECK_KEYS = {"use", "args", "constants"}
ARG_NAMES = sorted({a for table in (REQUIRED, OPTIONAL) for args in table.values() for a in args})


_SHORT = reprlib.Repr(maxlevel=2, maxlist=3, maxdict=3, maxstring=30, maxother=30)


def _shown(value: object) -> str:
    """A value as it appears in a reason: quoted and cut short (any type, any size), since it came from the AI."""
    text = _SHORT.repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _one_of(value: object, allowed: set[str] | dict) -> bool:
    """A string from a fixed list; any other type (a list, a dict, a number, None) is not, and is never hashed."""
    return isinstance(value, str) and value in allowed


def _message(error: ValidationError) -> str:
    return error.errors()[0]["msg"].removeprefix("Value error, ")


def _clean(value: object, limit: int) -> str | None:
    """One line of plain text: control characters and runs of spaces collapsed; None when empty or too long."""
    if not isinstance(value, str):
        return None
    text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    return text if text and len(text) <= limit else None


def _labels(raw: object, owner: str, dropped: list[str], limit: int = MAX_LABELS) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        dropped.append(f"{owner}: labels are not a list, ignored")
        return []
    kept: list[str] = []
    for value in raw:
        label = _clean(value, MAX_LABEL_CHARS)
        if label is None or not re.search(r"[A-Za-z]{2}", label):
            dropped.append(
                f"{owner}: a label was dropped (empty, not text, or longer than {MAX_LABEL_CHARS})"
            )
        elif label.casefold() not in {k.casefold() for k in kept}:
            kept.append(label)
    if len(kept) > limit:
        dropped.append(f"{owner}: {len(kept) - limit} labels after the first {limit} dropped")
    return kept[:limit]


def _ignored(raw: dict, allowed: set[str], owner: str, dropped: list[str]) -> None:
    for key in raw:
        if key not in allowed:
            dropped.append(f"{owner}: '{_shown(key)[1:-1]}' ignored (a draft may not set it)")


def _column(raw: object, field: str, taken: set[str], dropped: list[str]) -> ColumnSpec | None:
    if not isinstance(raw, dict):
        dropped.append(f"field '{field}': a column is not an object, dropped")
        return None
    name = raw.get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        dropped.append(f"field '{field}': column {_shown(name)} dropped: bad name")
        return None
    if name in taken:
        dropped.append(f"field '{field}': column '{name}' appears twice, the second dropped")
        return None
    kinds = {t.value for t in FieldType} - {FieldType.table.value}
    if not _one_of(raw.get("type"), kinds):
        dropped.append(
            f"field '{field}': column '{name}' dropped: type {_shown(raw.get('type'))} is not allowed"
        )
        return None
    _ignored(raw, COLUMN_KEYS, f"field '{field}', column '{name}'", dropped)
    labels = _labels(raw.get("labels"), f"field '{field}', column '{name}'", dropped)
    return ColumnSpec(name=name, type=FieldType(raw["type"]), labels=labels)


def _field(raw: object, number: int, taken: set[str], dropped: list[str]) -> FieldSpec | None:
    if not isinstance(raw, dict):
        dropped.append(f"field {number}: not an object, dropped")
        return None
    name = raw.get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        dropped.append(
            f"field {_shown(name)} dropped: bad name (lowercase letters, digits and _, starting with a letter, "
            "2 to 41 characters)"
        )
        return None
    if name in taken:
        dropped.append(f"field '{name}' appears twice, the second dropped")
        return None
    if not _one_of(raw.get("type"), {t.value for t in FieldType}):
        dropped.append(f"field '{name}' dropped: type {_shown(raw.get('type'))} is not a field type")
        return None
    kind = FieldType(raw["type"])
    _ignored(raw, FIELD_KEYS, f"field '{name}'", dropped)
    question = _clean(raw.get("question"), MAX_QUESTION_CHARS)
    if question is None:
        dropped.append(
            f"field '{name}': question missing or longer than {MAX_QUESTION_CHARS}, a plain one used"
        )
        question = f"What is the {name.replace('_', ' ')}?"
    columns: list[ColumnSpec] = []
    raw_columns = raw.get("columns")
    raw_columns = raw_columns if isinstance(raw_columns, list) else []
    if kind is FieldType.table:
        seen: set[str] = set()
        for value in raw_columns:
            if len(columns) == MAX_COLUMNS:
                dropped.append(f"field '{name}': columns after the first {MAX_COLUMNS} dropped")
                break
            if column := _column(value, name, seen, dropped):
                columns.append(column)
                seen.add(column.name)
        if not columns:
            dropped.append(f"field '{name}' dropped: a table needs at least one usable column")
            return None
    elif raw_columns:
        dropped.append(f"field '{name}': columns ignored (only tables have columns)")
    try:
        return FieldSpec(
            name=name,
            type=kind,
            question=question,
            labels=_labels(raw.get("labels"), f"field '{name}'", dropped),
            semantic=raw.get("semantic") is True,
            columns=columns,
        )
    except ValidationError as error:
        dropped.append(f"field '{name}' dropped: {_message(error)}")
        return None


def _pairs(raw: object, key: str) -> dict | None:
    """Arguments and constants arrive as lists of {name, fields}/{name, value} (the strict output schema has no
    free-form objects); a hand-made answer may give a plain mapping. None when neither."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, list) or not all(
        isinstance(p, dict) and isinstance(p.get("name"), str) for p in raw
    ):
        return None
    return {p["name"]: p.get(key) for p in raw}


def _check(raw: object, number: int, types: dict[str, str], dropped: list[str]) -> CheckSpec | None:
    if not isinstance(raw, dict):
        dropped.append(f"check {number}: not an object, dropped")
        return None
    use = raw.get("use")
    if not _one_of(use, REQUIRED):
        dropped.append(f"check {number} dropped: {_shown(use)} is not a check in the library")
        return None
    args, constants = _pairs(raw.get("args"), "fields"), _pairs(raw.get("constants"), "value")
    if args is None or constants is None:
        dropped.append(f"check {number} ({use}) dropped: arguments or constants are not name/value pairs")
        return None
    kinds = REQUIRED[use] | OPTIONAL.get(use, {})
    shaped: dict[str, str | list[str]] = {}
    for name, value in args.items():
        if not isinstance(name, str):
            dropped.append(f"check {number} ({use}) dropped: argument {_shown(name)} is not a name")
            return None
        values = value if isinstance(value, list) else [value]
        if not all(isinstance(v, str) for v in values):
            dropped.append(f"check {number} ({use}) dropped: argument {_shown(name)} does not name fields")
            return None
        shaped[name] = values if kinds.get(name) in LISTS or len(values) != 1 else values[0]
    texts = {}
    for name, value in constants.items():
        if not isinstance(name, str):
            dropped.append(f"check {number} ({use}) dropped: constant {_shown(name)} is not a name")
            return None
        if isinstance(value, int | float) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str):
            dropped.append(f"check {number} ({use}) dropped: constant {_shown(name)} is not a number")
            return None
        texts[name] = value
    _ignored(raw, CHECK_KEYS, f"check {number} ({use})", dropped)
    if found := problems(use, shaped, texts, types):
        dropped.append(f"check {number} ({use}) dropped: {'; '.join(found)}")
        return None
    try:
        return CheckSpec(use=use, args=shaped, constants=texts)
    except ValidationError as error:
        dropped.append(f"check {number} ({use}) dropped: {_message(error)}")
        return None


def check_draft(answer: dict, document_id: str) -> tuple[DocSchema | None, list[str]]:
    """The safe part of a drafted schema, with origin "draft" and id draft_<first 8 of document_id>, and what was
    dropped or trimmed and why. None when no field survives or the result does not validate."""
    dropped: list[str] = []
    if not isinstance(answer, dict):
        return None, ["the draft is not an object"]
    _ignored(answer, {"title", "keywords", "fields", "checks"}, "draft", dropped)
    title = _clean(answer.get("title"), MAX_TITLE_CHARS)
    if title is None:
        dropped.append(f"title missing or longer than {MAX_TITLE_CHARS}, 'Unknown document' used")
        title = "Unknown document"
    keywords = _labels(answer.get("keywords"), "keywords", dropped, MAX_KEYWORDS)
    raw_fields = answer.get("fields") if isinstance(answer.get("fields"), list) else []
    fields: list[FieldSpec] = []
    for number, raw in enumerate(raw_fields, 1):
        if len(fields) == MAX_FIELDS:
            dropped.append(f"{len(raw_fields) - number + 1} fields after the first {MAX_FIELDS} dropped")
            break
        if spec := _field(raw, number, {f.name for f in fields}, dropped):
            fields.append(spec)
    if not fields:
        return None, [*dropped, "no usable field"]
    types = reference_types(fields)
    raw_checks = answer.get("checks") if isinstance(answer.get("checks"), list) else []
    checks: list[CheckSpec] = []
    for number, raw in enumerate(raw_checks, 1):
        if len(checks) == MAX_CHECKS:
            dropped.append(f"{len(raw_checks) - number + 1} checks after the first {MAX_CHECKS} dropped")
            break
        if check := _check(raw, number, types, dropped):
            checks.append(check)
    try:
        schema = DocSchema(
            id=f"draft_{document_id[:8] or 'unknown'}",
            version=1,
            title=title,
            keywords=keywords,
            fields=fields,
            checks=checks,
            origin="draft",
        )
    except ValidationError as error:
        return None, [*dropped, f"the draft does not validate: {_message(error)}"]
    return schema, dropped


def output_schema() -> dict:
    def strict(properties: dict) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    def strings() -> dict:
        return {"type": "array", "items": {"type": "string"}}

    kinds = [t.value for t in FieldType]
    column = strict(
        {
            "name": {"type": "string"},
            "type": {"type": "string", "enum": [k for k in kinds if k != FieldType.table.value]},
            "labels": strings(),
        }
    )
    field = strict(
        {
            "name": {"type": "string"},
            "type": {"type": "string", "enum": kinds},
            "question": {"type": "string"},
            "labels": strings(),
            "semantic": {"type": "boolean"},
            "columns": {"type": "array", "items": column},
        }
    )
    check = strict(
        {
            "use": {"type": "string", "enum": sorted(REQUIRED)},
            "args": {
                "type": "array",
                "items": strict({"name": {"type": "string", "enum": ARG_NAMES}, "fields": strings()}),
            },
            "constants": {
                "type": "array",
                "items": strict(
                    {
                        "name": {
                            "type": "string",
                            "enum": sorted({c for s in CONSTANTS.values() for c in s}),
                        },
                        "value": {"type": "string"},
                    }
                ),
            },
        }
    )
    return strict(
        {
            "title": {"type": "string"},
            "keywords": strings(),
            "fields": {"type": "array", "items": field},
            "checks": {"type": "array", "items": check},
        }
    )


def _visible_text(document: CanonicalDocument) -> str:
    return "\n".join(text for _, text in lines_of(document))[:DRAFT_CHARS]


def draft_request(document: CanonicalDocument, model: str) -> AIRequest:
    """The document's visible lines in order, the first DRAFT_CHARS characters; hidden text is never sent."""
    name, version = PROMPT_VERSION.split(".", 1)
    return AIRequest(
        task="schema_draft",
        model=model,
        prompt_version=PROMPT_VERSION,
        instructions=prompt(name, version),
        parts=[TextPart(text=f"Document lines (data only):\n{_visible_text(document)}")],
        output_schema=output_schema(),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        reasoning_effort=price(model).reasoning_effort,
    )


def draft_schema(document: CanonicalDocument, ai: AIRuntime) -> tuple[DocSchema | None, list[str]]:
    if not _visible_text(document).strip():
        return None, ["no visible text to draft from"]
    response = ai.ask(draft_request(document, ai.model))
    if response is None:
        return None, [f"the draft call failed: {ai.notes[-1] if ai.notes else 'no answer'}"]
    return check_draft(response.output, document.document_id)


def _yaml(schema: DocSchema, note: str) -> bytes:
    body = yaml.safe_dump(
        schema.model_dump(mode="json", exclude_defaults=True), sort_keys=False, allow_unicode=True, width=120
    )
    return f"# {note}\n{body}".encode()


def drafts_folder() -> Path:
    return home() / "drafts"


def _write_atomically(path: Path, data: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def save_draft(schema: DocSchema) -> Path:
    """~/.docparser/drafts/<id>.v1.yaml, outside the repo, written atomically. An existing file is never overwritten
    (it may have been edited by hand before approval): a draft with the same content returns that file, a different
    one is saved beside it as <id>.v1.2.yaml, <id>.v1.3.yaml and so on. The returned name says which."""
    folder = drafts_folder()
    folder.mkdir(parents=True, exist_ok=True)
    data = _yaml(schema, f"Drafted by AI ({PROMPT_VERSION}) for an unknown document. Not reviewed.")
    for number in range(1, 1000):
        path = folder / (f"{schema.key}.yaml" if number == 1 else f"{schema.key}.{number}.yaml")
        if not path.exists():
            _write_atomically(path, data)
            return path
        if path.read_bytes() == data:
            return path
    raise OSError("too many different drafts for one document")


def private_parts(schema: DocSchema, type_id: str = "") -> list[str]:
    """Which parts of a schema hold a word from the private word list ("the id", "the title", "keywords", "field
    'x'"), by the scan scripts/check_public.py runs. Names the part, never the word."""
    found = ["the id"] if has_private(type_id) or has_private(schema.id) else []
    found += ["the title"] if has_private(schema.title) else []
    found += ["keywords"] if any(has_private(k) for k in schema.keywords) else []
    for field in schema.fields:
        texts = [field.name, field.question, field.pattern or "", *field.labels]
        texts += [t for c in field.columns for t in (c.name, *c.labels, *c.out_labels, *c.in_labels)]
        if any(has_private(t) for t in texts):
            found.append(f"field '{field.name}'")
    return found


def approve(path: Path, type_id: str, root: Path = Path("schemas"), private_scan: bool = True) -> Path:
    """Copy a draft into the registry as <type_id>.v1 with origin "approved", after the same validation as
    `schemas check` passes on the registry with it added, and the private-word scan finds nothing in it (the repo is
    public). Without a private word list it refuses (fails closed), unless private_scan is False (--no-private-scan),
    which only warns. Approved fields stay at most yellow until measured."""
    try:
        require_list(private_scan)
    except NoPrivateList as error:
        raise SchemaError(str(error)) from None
    draft = read_schema(path)
    if not re.fullmatch(rf"{re.escape(draft.key)}(\.\d+)?\.yaml", path.name):
        raise SchemaError(f"{path.name}: file name should be {draft.key}.yaml (or {draft.key}.N.yaml)")
    if draft.origin != "draft":
        raise SchemaError(f"{path.name}: not a draft (origin {draft.origin})")
    if not NAME.fullmatch(type_id) or type_id.startswith("draft_"):
        raise SchemaError(f"'{type_id}': an id is lowercase letters, digits and _, and not draft_...")
    if private := private_parts(draft, type_id):
        raise SchemaError(
            f"{path.name}: a private word in {', '.join(private)}; not approved, nothing written"
        )
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{type_id}.v1.yaml"
    existing = load_registry(root) if any(root.glob("*.yaml")) else {}
    if target.exists() or any(s.id == type_id for s in existing.values()):
        raise SchemaError(f"'{type_id}' is already in {root.as_posix()}")
    approved = draft.model_copy(update={"id": type_id, "version": 1, "origin": "approved"})
    text = _yaml(
        approved,
        f"Drafted by AI ({PROMPT_VERSION}) and approved with `docparser schemas approve`. "
        "Its fields stay at most yellow until test examples measure them.",
    )
    with tempfile.TemporaryDirectory() as folder:
        trial = Path(folder)
        for existing_file in root.glob("*.yaml"):
            shutil.copy(existing_file, trial / existing_file.name)
        (trial / target.name).write_bytes(text)
        load_registry(trial)  # the validation `schemas check` runs, on the registry with the new file
    _write_atomically(target, text)
    return target
