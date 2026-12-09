"""PDF text: words, lines and cells (parts of a line split by wide gaps), each with its box on the page.

A word is hidden when its colour is close to what lies under it, when it is under 4 points tall, or when it is off the
page. Lines, cells and tables come from parsers/layout.py.

Pages are routed one by one. A page is read by OCR (parsers/ocr.py) instead of its text layer when:
- it has an image and no visible words;
- over 20% of its characters are unmapped, private-use or U+FFFD;
- its text is drawn as shapes: many curves and almost no characters;
- it is a searchable scan: a page-sized image under text in invisible render mode (another tool's OCR, which can be
  misread like any OCR, so it is read again and never treated as native text).
A page with native text and a large image holding no native words keeps its text, and the image region is read by
OCR beside it. Without OCR, or past the OCR limits, such pages keep the warning needs_ocr:<page>. Every other image
on a page whose text layer is kept (a small picture, a stamp, a large image under native words) is never read: their
count is the warning image_not_read:<n>, so nothing is reported absent.
"""

from importlib.metadata import version

import numpy as np
import pdfplumber
import pypdfium2
import pypdfium2.raw as pdfium_c

from docparser.contracts.document import Block, CanonicalDocument, Table
from docparser.intake.inspect import MAX_PIXELS, Inspected
from docparser.ocr.engine import ENGINE_ID
from docparser.parsers.layout import build_page
from docparser.parsers.ocr import RENDER_DPI as OCR_DPI
from docparser.parsers.ocr import Budget, ocr_page
from docparser.pdfium import LOCK

MIN_POINTS = 4.0
SAME_COLOUR = 0.12  # RGB distance, each channel 0..1
GARBLED_SHARE = 0.2


def _rgb(colour: object) -> tuple[float, float, float] | None:
    if colour is None:
        return None
    values = [float(v) for v in colour] if isinstance(colour, list | tuple) else [float(colour)]
    if len(values) == 1:
        return (values[0],) * 3
    if len(values) == 3:
        return values[0], values[1], values[2]
    if len(values) == 4:
        c, m, y, k = values
        return (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    return None


def _garbled(text: str) -> bool:
    return text.startswith("(cid:") or any(0xE000 <= ord(ch) <= 0xF8FF or ch == "\ufffd" for ch in text)


def _background(word: dict, fills: list[dict]) -> tuple[float, float, float]:
    cx, cy = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
    under = [f for f in fills if f["x0"] <= cx <= f["x1"] and f["top"] <= cy <= f["bottom"]]
    return (
        _rgb(under[-1].get("non_stroking_color"))
        if under and _rgb(under[-1].get("non_stroking_color"))
        else (1.0, 1.0, 1.0)
    )


def _is_hidden(word: dict, fills: list[dict], width: float, height: float) -> bool:
    if word["x1"] <= 0 or word["x0"] >= width or word["bottom"] <= 0 or word["top"] >= height:
        return True
    if word.get("size", MIN_POINTS) < MIN_POINTS:
        return True
    ink = _rgb(word.get("non_stroking_color")) or (0.0, 0.0, 0.0)
    paper = _background(word, fills)
    return max(abs(a - b) for a, b in zip(ink, paper, strict=True)) < SAME_COLOUR


RENDER_DPI = 150
MIN_CONTRAST = 40  # of 255: less than this inside a word's box and no one can see it
VECTOR_CURVES = 100  # a page drawn with more curves than this and fewer characters than FEW_CHARACTERS
FEW_CHARACTERS = 20
LARGE_IMAGE = 0.15  # share of the page an image must cover to be read by OCR beside native text
PAGE_SIZED_IMAGE = 0.5
INVISIBLE_SHARE = 0.8  # share of text objects in invisible render mode that makes a searchable scan


def _ink_and_invisible(path, index: int) -> tuple[np.ndarray, float]:
    """The page rendered in grey, as PDFium draws it (text in invisible mode, covered by a box later, or in the colour
    of what lies under it leaves no contrast), and the share of its text objects drawn in invisible mode."""
    with LOCK:
        document = pypdfium2.PdfDocument(path)
        try:
            page = document[index]
            image = page.render(scale=_scale(page, RENDER_DPI), grayscale=True).to_numpy()
            modes = [
                pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw)
                for obj in page.get_objects(filter=(pdfium_c.FPDF_PAGEOBJ_TEXT,))
            ]
        finally:
            document.close()
    invisible = sum(m == pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE for m in modes) / len(modes) if modes else 0.0
    return (image if image.ndim == 2 else image[..., 0]), invisible


def _render(path, index: int) -> np.ndarray:
    """The page in colour at the OCR resolution."""
    with LOCK:
        document = pypdfium2.PdfDocument(path)
        try:
            image = document[index].render(scale=_scale(document[index], OCR_DPI)).to_numpy()
        finally:
            document.close()
    return np.ascontiguousarray(image[..., :3])


def _scale(page, dpi: int) -> float:
    """Pixels per point at `dpi`, lowered so the render stays under the intake image limit: a PDF page may be
    200 inches wide, which at 300 DPI would need gigabytes."""
    points = float(page.get_width()) * float(page.get_height())
    return min(dpi / 72, (MAX_PIXELS / max(points, 1.0)) ** 0.5)


def _has_ink(word: dict, ink, page_width: float) -> bool:
    scale = ink.shape[1] / page_width  # the render's own pixels per point
    height, width = ink.shape[:2]
    x0, x1 = max(0, int(word["x0"] * scale)), min(width, int(word["x1"] * scale) + 1)
    y0, y1 = max(0, int(word["top"] * scale)), min(height, int(word["bottom"] * scale) + 1)
    if x1 <= x0 or y1 <= y0:
        return False
    box = ink[y0:y1, x0:x1]
    return int(box.max()) - int(box.min()) >= MIN_CONTRAST


def _ocr_reason(page, visible: list[dict], invisible_share: float) -> str | None:
    characters = [c["text"] for c in page.chars if c["text"].strip()]
    garbled = sum(_garbled(c) for c in characters)
    area = float(page.width) * float(page.height)
    imaged = sum(_area(i) for i in page.images) >= PAGE_SIZED_IMAGE * area  # one image, or strips and tiles
    if page.images and characters and invisible_share >= INVISIBLE_SHARE and imaged:
        return "searchable scan"
    if not visible and page.images:
        return "image only"
    if characters and garbled / len(characters) > GARBLED_SHARE:
        return "garbled text"
    if len(characters) < FEW_CHARACTERS and len(page.curves) > VECTOR_CURVES:
        return "text drawn as shapes"
    return None


def _area(item: dict) -> float:
    return max(0.0, float(item["x1"]) - float(item["x0"])) * max(
        0.0, float(item["bottom"]) - float(item["top"])
    )


def _empty_images(page, visible: list[dict]) -> list[tuple[float, float, float, float]]:
    """Large images with no visible native word on them, in points."""
    area = float(page.width) * float(page.height)
    regions = []
    for image in page.images:
        x0, top, x1, bottom = (float(image[k]) for k in ("x0", "top", "x1", "bottom"))
        if _area(image) < LARGE_IMAGE * area:
            continue
        centres = (((w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2) for w in visible)
        if not any(x0 <= cx <= x1 and top <= cy <= bottom for cx, cy in centres):
            regions.append((x0, top, x1, bottom))
    return regions


def parse_pdf(inspected: Inspected, *, ocr: bool = True) -> CanonicalDocument:
    blocks: list[Block] = []
    tables: list[Table] = []
    warnings: list[str] = []
    budget = Budget()
    used_ocr = False
    unread = 0  # images on pages read by their text layer, outside the regions OCR reads
    with pdfplumber.open(inspected.path) as pdf:
        pages = len(pdf.pages)
        for number, page in enumerate(pdf.pages, 1):
            width, height = float(page.width), float(page.height)
            words = page.extract_words(extra_attrs=["size", "non_stroking_color"], keep_blank_chars=False)
            fills = [r for r in page.rects if r.get("fill")]
            ink, invisible_share = _ink_and_invisible(inspected.path, number - 1)
            for word in words:
                word["hidden"] = _is_hidden(word, fills, width, height) or not _has_ink(word, ink, width)
            visible = [w for w in words if not w["hidden"]]
            reason = _ocr_reason(page, visible, invisible_share)
            if reason is not None:
                if not (ocr and budget.allows()):
                    warnings.append(f"needs_ocr:{number}")
                    continue
                budget.spend()
                used_ocr = True
                page_blocks, page_tables, found = ocr_page(
                    _render(inspected.path, number - 1), number, "scan"
                )
                blocks += page_blocks
                tables += page_tables
                warnings += [*found, f"ocr_reason:{number}:{reason}"]
                continue
            page_blocks, page_tables = build_page(number, words, width, height)
            blocks += page_blocks
            tables += page_tables
            regions = _empty_images(page, visible)
            unread += len(page.images) - len(regions)
            if not regions:
                continue
            if not (ocr and budget.allows()):
                warnings.append(f"needs_ocr:{number}")
                continue
            budget.spend()
            used_ocr = True
            image = _render(inspected.path, number - 1)
            scale = image.shape[1] / width  # pixels per point

            def inside(box, regions=regions, scale=scale) -> bool:
                cx, cy = (box[0] + box[2]) / 2 / scale, (box[1] + box[3]) / 2 / scale
                return any(x0 <= cx <= x1 and top <= cy <= bottom for x0, top, x1, bottom in regions)

            page_blocks, page_tables, found = ocr_page(image, number, "scan", keep=inside, tag="o")
            blocks += page_blocks
            tables += page_tables
            warnings += [*found, f"ocr_reason:{number}:image without text"]
    if any(b.hidden for b in blocks):
        warnings.insert(0, "hidden_content")
    if unread:
        warnings.append(f"image_not_read:{unread}")
    return CanonicalDocument(
        document_id=inspected.document_id,
        source_name=inspected.path.name,
        media_type=inspected.media_type,
        pages=pages,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
        parser_versions={"pdfplumber": version("pdfplumber"), **({"ocr": ENGINE_ID} if used_ocr else {})},
    )
