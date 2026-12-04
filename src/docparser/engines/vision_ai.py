"""Vision: reads crops of the original page where OCR is weak, in escalation order (failing checks, low scores, then
tables), at most MAX_CROPS per document.

A crop is the box around the field's cited blocks and the rest of their line, which holds the label; for a table, the
box around every cell it was read from. It is padded, turned upright as OCR found the page, scaled down and sent as
PNG. The answer's evidence is the crop's location and the OCR blocks inside it, with no quote: the point of vision is
to read what OCR misread, so there is no text to check it against, and a vision-only value is never green.
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from docparser.ai.prices import actual_usd, price
from docparser.ai.runtime import AIRuntime, prompt
from docparser.ai.types import AIRequest, ImagePart, TextPart
from docparser.contracts.candidate import Candidate, Engine, Evidence
from docparser.contracts.document import Block, CanonicalDocument, Origin
from docparser.contracts.locations import PageBox
from docparser.contracts.result import FieldResult
from docparser.contracts.values import FieldType, normalize
from docparser.engines.base import NOT_ASKED, EngineRun, not_asked
from docparser.engines.text_ai import title_of
from docparser.parsers.ocr import page_image
from docparser.registry.model import DocSchema, FieldSpec

PROMPT_VERSION = "vision.v1"
MAX_CROPS = 4  # per document; tables count as one crop each
CROP_PAD = 0.02  # of page width and height
CROP_LONG_SIDE = 1024  # pixels, after downscaling
TABLE_BELOW = 0.05  # of page height, below the last cell OCR placed in a table
MAX_OUTPUT_TOKENS = {"scalar": 200, "table": 1200}
TURN = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}


def region(
    document: CanonicalDocument, block_ids: list[str], table: bool = False, turned: int = 0
) -> PageBox | None:
    """Where to crop, padded. A value: the full width of the band its cited blocks and their lines cover, so the label
    beside it is in view even when OCR split the label off. A table: every cell of the OCR tables it was read from,
    including rows the first reading left out. On a page OCR turned a quarter, the upright width runs along the
    stored image's height."""
    by_id = {b.id: b for b in document.blocks}
    cited = [by_id[i] for i in block_ids if i in by_id and by_id[i].location.kind == "page_box"]
    if not cited:
        return None
    page = cited[0].location.page
    if table:
        ids = set(block_ids)
        for found in document.tables:
            if ids & set(found.header):
                cells = [*found.header, *(c for row in found.rows for c in row if c)]
                cited += [by_id[c] for c in cells if c in by_id]
    else:
        cited += [x for x in (by_id.get(b.id.rsplit("c", 1)[0]) for b in cited if "c" in b.id) if x]
    boxes = [b.location for b in cited if b.location.page == page]
    box = PageBox(
        page=page,
        x0=max(0.0, min(b.x0 for b in boxes) - CROP_PAD),
        y0=max(0.0, min(b.y0 for b in boxes) - CROP_PAD),
        x1=min(1.0, max(b.x1 for b in boxes) + CROP_PAD),
        y1=min(1.0, max(b.y1 for b in boxes) + CROP_PAD),
    )
    if table:  # OCR may have stopped a table early: look a few rows further down
        return box.model_copy(update={"y1": min(1.0, box.y1 + TABLE_BELOW)})
    across = {"y0": 0.0, "y1": 1.0} if turned in (90, 270) else {"x0": 0.0, "x1": 1.0}
    return box.model_copy(update=across)


def crop(image: np.ndarray, box: PageBox, turned: int) -> bytes:
    """PNG of the box, upright, with its long side at most CROP_LONG_SIDE pixels."""
    height, width = image.shape[:2]
    part = image[
        int(box.y0 * height) : int(np.ceil(box.y1 * height)),
        int(box.x0 * width) : int(np.ceil(box.x1 * width)),
    ]
    if turned in TURN:
        part = cv2.rotate(part, TURN[turned])
    picture = Image.fromarray(np.ascontiguousarray(part))
    scale = CROP_LONG_SIDE / max(picture.size)
    if scale < 1:
        picture = picture.resize(
            (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
        )
    buffer = io.BytesIO()
    picture.save(buffer, "PNG")
    return buffer.getvalue()


def output_schema(spec: FieldSpec) -> dict:
    def record(properties: dict) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    if spec.type is FieldType.table:
        row = record({c.name: {"type": ["string", "null"]} for c in spec.columns})
        return record({"rows": {"type": "array", "items": row}, "legible": {"type": "boolean"}})
    return record({"value": {"type": ["string", "null"]}, "legible": {"type": "boolean"}})


def vision_request(schema: DocSchema, spec: FieldSpec, png: bytes, model: str) -> AIRequest:
    name, version = PROMPT_VERSION.split(".", 1)
    if spec.type is FieldType.table:
        columns = ", ".join(f"{c.name} ({c.type.value})" for c in spec.columns)
        ask = f"Field {spec.name}: {spec.question}\nOne row per printed line, with the columns {columns}."
    else:
        ask = f"Field {spec.name} ({spec.type.value}): {spec.question}"
    return AIRequest(
        task="vision_ai",
        model=model,
        prompt_version=PROMPT_VERSION,
        instructions=prompt(name, version).format(title=title_of(schema)),
        parts=[TextPart(text=ask), ImagePart(media_type="image/png", data=png)],
        output_schema=output_schema(spec),
        max_output_tokens=MAX_OUTPUT_TOKENS["table" if spec.type is FieldType.table else "scalar"],
        reasoning_effort=price(model).reasoning_effort,
        image_detail="high",
    )


def _period(results: dict[str, FieldResult]) -> tuple[date, date] | None:
    start, end = (results.get(k) for k in ("period_start", "period_end"))
    if start and end and isinstance(start.value, str) and isinstance(end.value, str):
        a, b = date.fromisoformat(start.value), date.fromisoformat(end.value)
        return (a, b) if a <= b else None
    return None


def read_answer(spec: FieldSpec, output: dict, period: tuple[date, date] | None) -> object:
    """The normalized value, or None when the crop was not legible or a cell would not read."""
    if not output.get("legible"):
        return None
    if spec.type is not FieldType.table:
        raw = output.get("value")
        return normalize(spec.type, raw, period=period) if isinstance(raw, str) and raw.strip() else None
    rows = []
    for row in output.get("rows") or []:
        values = {}
        for column in spec.columns:
            raw = row.get(column.name)
            value = (
                normalize(column.type, raw, period=period) if isinstance(raw, str) and raw.strip() else None
            )
            if value is None:
                return None  # one unreadable cell makes the reading incomplete
            values[column.name] = value
        rows.append(values)
    return rows or None


def inside(document: CanonicalDocument, box: PageBox) -> list[Block]:
    """OCR line blocks whose centre lies in the crop."""
    found = []
    for block in document.blocks:
        loc = block.location
        if (
            block.origin is not Origin.ocr
            or block.kind.value != "line"
            or loc.kind != "page_box"
            or loc.page != box.page
        ):
            continue
        if box.x0 <= (loc.x0 + loc.x1) / 2 <= box.x1 and box.y0 <= (loc.y0 + loc.y1) / 2 <= box.y1:
            found.append(block)
    return found


def run_vision(
    document: CanonicalDocument,
    schema: DocSchema,
    asked: dict[str, str],
    results: dict[str, FieldResult],
    path: Path,
    ai: AIRuntime | None,
) -> EngineRun:
    if ai is None:
        return not_asked(Engine.vision_ai, schema, "AI off")
    order = [name for name in asked if name in results][:MAX_CROPS]
    run = not_asked(Engine.vision_ai, schema, NOT_ASKED, set(order))
    for name in asked:
        if name not in order:
            run.skipped[name] = f"crop limit of {MAX_CROPS} reached"
    turned = {
        int(w.split(":")[1]): int(w.split(":")[2]) for w in document.warnings if w.startswith("turned:")
    }
    period, images = _period(results), {}
    for name in order:
        spec = schema.field(name)
        cited = [i for e in results[name].evidence for i in e.block_ids]
        page = next((b.location.page for b in document.blocks if b.id in set(cited)), 1)
        box = region(document, cited, table=spec.type is FieldType.table, turned=turned.get(page, 0))
        if box is None:
            run.notes.append(f"vision_ai: {name} has no place on a page to crop")
            continue
        if box.page not in images:
            images[box.page] = page_image(path, document.media_type, box.page)
        png = crop(images[box.page], box, turned.get(box.page, 0))
        response = ai.ask(vision_request(schema, spec, png, ai.model))
        if response is None:
            run.notes.append(f"vision_ai: {name} call failed: {ai.notes[-1]}")
            continue
        value = read_answer(spec, response.output, period)
        if value is None:
            run.notes.append(f"vision_ai: {name} not legible in the crop")
            continue
        cost = actual_usd(
            ai.model, response.input_tokens, response.cached_input_tokens, response.output_tokens
        )
        run.candidates.append(
            Candidate(
                field=name,
                raw=response.output.get("value") if spec.type is not FieldType.table else None,
                value=value,
                engine=Engine.vision_ai,
                engine_version="1",
                evidence=[Evidence(block_ids=[b.id for b in inside(document, box)], location=box)],
                model=ai.model,
                prompt_version=PROMPT_VERSION,
                cost_usd=cost.quantize(Decimal("0.0000001")),
                ms=response.ms,
            )
        )
    return run
