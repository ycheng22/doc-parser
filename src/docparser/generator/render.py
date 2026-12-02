"""Render HTML to PDF, page images and the measured box of every printed value."""

import io

import pikepdf
from playwright.sync_api import sync_playwright

from docparser.contracts.base import Model
from docparser.contracts.locations import PageBox

WIDTH, HEIGHT = 816, 1056
STEADY = ["--disable-gpu", "--disable-lcd-text", "--font-render-hinting=none", "--force-color-profile=srgb"]

_BOXES = """() => [...document.querySelectorAll('.page')].flatMap((page, i) => {
  const p = page.getBoundingClientRect();
  return [...page.querySelectorAll('[data-field]')].flatMap(e => e.dataset.field.split(' ').flatMap(f => [...e.getClientRects()].map(r => [
    f, i + 1, (r.left - p.left) / p.width, (r.top - p.top) / p.height,
    (r.right - p.left) / p.width, (r.bottom - p.top) / p.height])));
})"""  # one element may print the value of several fields, named with spaces between
_OVERFLOW = "() => [...document.querySelectorAll('.page')].some(p => p.scrollHeight > p.clientHeight + 1 || p.scrollWidth > p.clientWidth + 1)"


class LayoutError(Exception):
    """A layout would have cut off content."""


class Rendered(Model):
    pdf: bytes
    pages: list[bytes]  # PNG
    boxes: dict[str, list[PageBox]]


def clean_pdf(data: bytes) -> bytes:
    """Remove all metadata and make the bytes repeatable."""
    with pikepdf.open(io.BytesIO(data)) as pdf:
        if "/Metadata" in pdf.Root:
            del pdf.Root["/Metadata"]
        if "/Info" in pdf.trailer:
            del pdf.trailer["/Info"]
        out = io.BytesIO()
        pdf.save(out, deterministic_id=True)
    return out.getvalue()


class Renderer:
    """Context manager around one Chromium."""

    def __enter__(self) -> "Renderer":
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(args=STEADY)
        self._page = self._browser.new_page(
            viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=2, java_script_enabled=True
        )
        return self

    def __exit__(self, *_: object) -> None:
        self._browser.close()
        self._playwright.stop()

    def render(self, html: str) -> Rendered:
        self._page.set_content(html)
        self._page.evaluate("() => document.fonts.ready.then(() => true)")
        if self._page.evaluate(_OVERFLOW):
            raise LayoutError("content does not fit its page")
        boxes: dict[str, list[PageBox]] = {}
        for field, page, x0, y0, x1, y1 in self._page.evaluate(_BOXES):
            boxes.setdefault(field, []).append(PageBox(page=page, x0=x0, y0=y0, x1=x1, y1=y1))
        sections = self._page.locator(".page").all()
        pages = [section.screenshot(type="png") for section in sections]
        pdf = clean_pdf(
            self._page.pdf(
                width=f"{WIDTH}px", height=f"{HEIGHT}px", print_background=True, prefer_css_page_size=True
            )
        )
        with pikepdf.open(io.BytesIO(pdf)) as check:
            if len(check.pages) != len(pages):
                raise LayoutError(f"{len(check.pages)} PDF pages for {len(pages)} sections")
        return Rendered(pdf=pdf, pages=pages, boxes=boxes)
