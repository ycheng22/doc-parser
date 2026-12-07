"""AI on every page: one request per document, no checks, no evidence."""

import csv
import hashlib
import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import docx
from docx.table import Table as DocxTable
from openpyxl import load_workbook

from docparser.ai.prices import actual_usd, price
from docparser.ai.types import AIError, AIRequest, AIResponse, ImagePart, Provider, TextPart
from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.result import FieldResult, RunResult
from docparser.contracts.values import FieldType, Value, normalize
from docparser.generator.corpus import page_images
from docparser.registry.model import DocSchema, FieldSpec

PROMPT_VERSION = "baseline.v1"
PROMPTS = Path(__file__).parents[3] / "prompts"
MAX_OUTPUT_TOKENS = 12000  # long statements need room for 150 rows
TEXT_FILES = {".html", ".md", ".json", ".xml"}  # sent as the file's own text, markup included
Period = tuple[date, date] | None


def output_schema_for(schema: DocSchema) -> dict:
    """Strict JSON schema: every key required, nothing extra, null allowed."""

    def scalar(field_type: FieldType) -> dict:
        if field_type is FieldType.yes_no:
            return {"type": "string", "enum": ["YES", "NO", "UNKNOWN"]}
        return {"type": ["string", "null"]}

    def record(properties: dict) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    return record(
        {
            f.name: {"type": "array", "items": record({c.name: scalar(c.type) for c in f.columns})}
            if f.type is FieldType.table
            else scalar(f.type)
            for f in schema.fields
        }
    )


def _instructions(schema: DocSchema) -> str:
    fields = "\n".join(f"- {f.name} ({f.type}): {f.question}" for f in schema.fields)
    template = (PROMPTS / f"{PROMPT_VERSION}.md").read_text(encoding="utf-8")
    return template.format(title=schema.title.lower(), fields=fields)


def _cells_as_text(file: Path) -> str:
    if file.suffix == ".csv":
        rows = csv.reader(io.StringIO(file.read_text(encoding="utf-8")))
        lines = [f"R{r}C{c}: {v}" for r, row in enumerate(rows, 1) for c, v in enumerate(row, 1) if v]
        return "\n".join(lines)
    book = load_workbook(file, data_only=True)
    lines = []
    for sheet in book.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is not None:
                    value = cell.value.date().isoformat() if cell.is_date else cell.value
                    lines.append(f"{sheet.title}!{cell.coordinate}: {value}")
    return "\n".join(lines)


def _docx_text(file: Path) -> str:
    """Paragraphs and table rows in document order, as a plain text extraction gives them."""
    lines = []
    for item in docx.Document(str(file)).iter_inner_content():
        if isinstance(item, DocxTable):
            lines.extend(" | ".join(cell.text.strip() for cell in row.cells) for row in item.rows)
        elif item.text.strip():
            lines.append(item.text.strip())
    return "\n".join(lines)


def baseline_request(file: Path, schema: DocSchema, model: str, sample: int = 0) -> AIRequest:
    parts: list[TextPart | ImagePart] = []
    suffix = file.suffix.lower()
    if suffix in {".csv", ".xlsx"}:
        parts.append(TextPart(text=f"Document cells:\n{_cells_as_text(file)}"))
    elif suffix in TEXT_FILES:
        parts.append(TextPart(text=f"Document file:\n{file.read_text(encoding='utf-8')}"))
    elif suffix == ".docx":
        parts.append(TextPart(text=f"Document text:\n{_docx_text(file)}"))
    else:
        for image in page_images(file):
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=90)
            parts.append(ImagePart(media_type="image/jpeg", data=buffer.getvalue()))
    return AIRequest(
        task="baseline",
        model=model,
        prompt_version=PROMPT_VERSION,
        instructions=_instructions(schema),
        parts=parts,
        output_schema=output_schema_for(schema),
        max_output_tokens=MAX_OUTPUT_TOKENS,
        reasoning_effort=price(model).reasoning_effort,
        sample=sample,
    )


def _read(field_type: FieldType, raw: object, period: Period) -> str | None:
    """Normalized when possible; otherwise the raw text, which then scores as wrong rather than missed."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return normalize(field_type, raw, period=period) or raw


def _value(spec: FieldSpec, raw: object, period: Period) -> Value:
    if spec.type is not FieldType.table:
        return _read(spec.type, raw, period)
    rows = [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []
    return [{c.name: _read(c.type, row.get(c.name), period) for c in spec.columns} for row in rows] or None


def _period(output: dict) -> Period:
    printed = [output.get(k) for k in ("period_start", "period_end")]
    found = [normalize(FieldType.date, p) if isinstance(p, str) else None for p in printed]
    if None in found:
        return None
    start, end = (date.fromisoformat(d) for d in found)
    return (start, end) if start <= end else None


def _cost(model: str, answer: AIResponse | AIError) -> Decimal:
    """What the model charged for this answer, paid now or replayed. Lost retries appear only in the ledger."""
    return actual_usd(model, answer.input_tokens, answer.cached_input_tokens, answer.output_tokens)


def run_baseline(file: Path, schema: DocSchema, provider: Provider, model: str, sample: int = 0) -> RunResult:
    document_id = hashlib.sha256(file.read_bytes()).hexdigest()
    result = RunResult(
        run_id=f"baseline-{document_id[:12]}-s{sample}",
        document_id=document_id,
        document_type=schema.id,
        schema_id=schema.key,
        system="baseline",
        fields={},
    )
    try:
        response = provider.complete(baseline_request(file, schema, model, sample))
    except AIError as error:
        result.error, result.cost_usd = error.kind, _cost(model, error)
        return result
    period = _period(response.output)
    for spec in schema.fields:
        answer = response.output.get(spec.name)
        raw = answer if isinstance(answer, str) else None
        value = _value(spec, answer, period)
        candidate = Candidate(
            field=spec.name,
            raw=raw,
            value=value,
            engine=Engine.baseline_ai,
            engine_version="1",
            model=model,
            prompt_version=PROMPT_VERSION,
        )
        result.fields[spec.name] = FieldResult(
            field=spec.name, type=spec.type, value=value, raw=raw, candidates=[candidate]
        )
    result.cost_usd = _cost(model, response)
    result.ms = response.ms
    return result
