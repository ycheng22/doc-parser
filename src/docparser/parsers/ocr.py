"""The OCR route: a page image to blocks and tables, with locations on the original page.

Lines, cells and tables are built on the upright, cleaned image, where text runs left to right; only then is each
block's box mapped back to the original image, because evidence and truth boxes are on the file as it is.

Limits: at most OCR_PAGES_PER_DOCUMENT pages are read, and reading stops when a document has used
OCR_SECONDS_PER_DOCUMENT. Pages past either limit keep the warning needs_ocr:<page> and are never reported as read.
"""

import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from docparser.contracts.document import Block, CanonicalDocument, Origin, Table
from docparser.contracts.locations import PageBox
from docparser.intake.inspect import Inspected
from docparser.ocr.cleanup import to_original
from docparser.ocr.engine import ENGINE_ID
from docparser.ocr.read import read_page
from docparser.ocr.repair import DOLLAR_SHARE, dollar_share, repair
from docparser.parsers.layout import build_page

RENDER_DPI = 300
OCR_PAGES_PER_DOCUMENT = 40  # deterministic: the same pages are read on every run, cached or not
OCR_SECONDS_PER_DOCUMENT = 120  # safety on slow machines; CPU
LOW_OCR_SCORE = 0.8  # median word score below which a page is marked low_ocr (set from development pages)

Box = tuple[float, float, float, float]


class Budget:
    """Pages and seconds of OCR one document may still use."""

    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.pages = 0

    def allows(self) -> bool:
        return (
            self.pages < OCR_PAGES_PER_DOCUMENT
            and time.perf_counter() - self.started < OCR_SECONDS_PER_DOCUMENT
        )

    def spend(self) -> None:
        self.pages += 1


def ocr_page(
    image: np.ndarray,
    number: int,
    kind: Literal["scan", "photo"],
    *,
    keep: Callable[[Box], bool] | None = None,
    tag: str = "",
) -> tuple[list[Block], list[Table], list[str]]:
    """Blocks of one page image. `keep` filters words by their box on the original image (in pixels), as when only an
    image region of a page with native text is read."""
    prepared, words = read_page(image, kind)
    height, width = image.shape[:2]
    upright_h, upright_w = prepared.image.shape[:2]
    chosen = [w for w in words if keep is None or keep(to_original(w.box, prepared))]
    warnings = [f"ocr:{number}"]
    if not chosen:
        return [], [], [*warnings, f"no_text_found:{number}"]
    if statistics.median(w.score for w in chosen) < LOW_OCR_SCORE:
        warnings.append(f"low_ocr:{number}")
    if prepared.turned:
        warnings.append(f"turned:{number}:{prepared.turned}")
    dollars = dollar_share([w.text for w in chosen]) >= DOLLAR_SHARE
    texts = [repair(w.text, dollars=dollars) for w in chosen]
    if fixed := sum(t != w.text for t, w in zip(texts, chosen, strict=True)):
        warnings.append(f"ocr_repaired:{number}:{fixed}")
    dicts = [
        {
            "text": text,
            "x0": w.box[0],
            "x1": w.box[2],
            "top": w.box[1],
            "bottom": w.box[3],
            "middle": (w.box[1] + w.box[3]) / 2,
            "size": w.box[3] - w.box[1],
            "hidden": False,
            "score": w.score,
        }
        for w, text in zip(chosen, texts, strict=True)
    ]
    blocks, tables = build_page(number, dicts, upright_w, upright_h, Origin.ocr, tag)
    placed = []
    for block in blocks:
        box = block.location
        x0, y0, x1, y1 = to_original(
            (box.x0 * upright_w, box.y0 * upright_h, box.x1 * upright_w, box.y1 * upright_h), prepared
        )
        location = PageBox(
            page=number,
            x0=min(1.0, max(0.0, x0 / width)),
            y0=min(1.0, max(0.0, y0 / height)),
            x1=min(1.0, max(0.0, x1 / width)),
            y1=min(1.0, max(0.0, y1 / height)),
        )
        text = repair(block.text, dollars=dollars)  # lines and cells: a date split at its dash is joined
        placed.append(block.model_copy(update={"location": location, "text": text}))
    return placed, tables, warnings


def parse_image(inspected: Inspected, *, ocr: bool = True) -> CanonicalDocument:
    """A photo or scanned image file. A TIFF with more pages has only its first read; the others are marked
    needs_ocr, so nothing on them is reported absent and no check over them confirms."""
    warnings: list[str] = []
    with Image.open(inspected.path) as opened:
        pages = getattr(opened, "n_frames", 1)
        warnings += [f"needs_ocr:{k}" for k in range(2, pages + 1)]  # only the first page is read
        image = np.array(ImageOps.exif_transpose(opened).convert("RGB"))  # as a viewer shows it
    blocks: list[Block] = []
    tables: list[Table] = []
    if ocr:
        kind: Literal["scan", "photo"] = "scan" if inspected.media_type == "image/tiff" else "photo"
        blocks, tables, found = ocr_page(image, 1, kind)
        warnings += found
    else:
        warnings.append("needs_ocr:1")
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=pages,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
        parser_versions={"ocr": ENGINE_ID} if ocr else {},
    )


def page_image(path: Path, media_type: str, page: int) -> np.ndarray:
    """The original page as RGB pixels, as stored (a photo as a viewer shows it): the image evidence boxes are on."""
    if media_type == "application/pdf":
        from docparser.parsers.pdf import _render

        return _render(path, page - 1)
    with Image.open(path) as opened:
        opened.seek(page - 1)
        return np.array(ImageOps.exif_transpose(opened).convert("RGB"))
