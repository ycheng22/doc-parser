"""Build the generated document set and its answer keys."""

import hashlib
import io
from collections.abc import Iterator
from pathlib import Path
from random import Random
from typing import Literal

import pypdfium2
from PIL import Image

from docparser.contracts.locations import Location
from docparser.contracts.truth import Difficulty, Format, Split, Truth, TruthField
from docparser.generator.bank_statement import bank_statements
from docparser.generator.degrade import degrade, move_box
from docparser.generator.documents import to_docx, to_html_file, to_markdown
from docparser.generator.generic import to_docx_generic, to_markdown_generic
from docparser.generator.handwriting import WRITTEN, pen_marks
from docparser.generator.hard import harden_all
from docparser.generator.households import DocData, make_household
from docparser.generator.html import LAYOUTS, to_html
from docparser.generator.pay_stub import pay_stubs
from docparser.generator.planted import KINDS, plant
from docparser.generator.receipt import receipts
from docparser.generator.render import LayoutError, Renderer, clean_pdf
from docparser.generator.sheets import to_csv, to_xlsx
from docparser.generator.text_formats import to_json, to_xml
from docparser.generator.types import BREADTH, BREADTH_HOUSEHOLDS
from docparser.pdfium import LOCK

FORMATS: dict[str, list[Format]] = {
    "pay_stub": ["pdf", "scan", "docx", "html"],
    "bank_statement": ["pdf", "xlsx", "csv", "json", "xml"],
    "receipt": ["photo", "html", "md"],
}
SPLIT: dict[str, Split] = {"A": "dev", "B": "dev", "C": "calibration", "D": "calibration", "E": "test"}
EXTENSION = {
    "pdf": "pdf",
    "scan": "pdf",
    "photo": "jpg",
    "xlsx": "xlsx",
    "csv": "csv",
    "json": "json",
    "xml": "xml",
    "docx": "docx",
    "html": "html",
    "md": "md",
}
STRUCTURED = {
    "xlsx",
    "csv",
    "json",
    "xml",
}  # formats without hidden text, where a variant may leave fields out
_PDFIUM = LOCK  # PDFium crashes when used from two threads
TRANSACTIONS_ONLY_CSV = {"C", "D"}
PEN_SHOWN = {"photo", "html"}  # formats that render the pen font; Markdown has no fonts


HARD_HOUSEHOLDS = 10_000_000  # hard documents come from other households than plain ones


def _documents(seed: int, layout: str, difficulty: Difficulty = "plain") -> Iterator[DocData]:
    """Endless documents from households used by this layout only."""
    n = seed * 1000 + LAYOUTS.index(layout) * 100_000_000 + (HARD_HOUSEHOLDS if difficulty == "hard" else 0)
    while True:
        household = make_household(n)
        stubs, bought = pay_stubs(household, 6), receipts(household, 8)
        docs = stubs + bought + bank_statements(household, stubs, bought, 3)
        if difficulty == "hard":
            docs = [pen_marks(d, Random(f"pen:{d.household}:{d.number}")) for d in harden_all(docs)]
        yield from docs
        n += 1


def _breadth_documents(seed: int, layout: str) -> Iterator[DocData]:
    """Endless breadth documents, every type from each household, from households of this layout only."""
    n = seed * 1000 + BREADTH_HOUSEHOLDS + LAYOUTS.index(layout) * 100_000_000
    while True:
        household = make_household(n)
        for spec in BREADTH.values():
            yield from spec.values(household, spec.per_household)
        n += 1


def _allowed_problems(document_type: str, file_format: str, layout: str) -> list[str]:
    kinds = list(KINDS[document_type])
    if file_format in {"csv", "json", "xml"} and "injection_hidden" in kinds:
        kinds.remove("injection_hidden")
    if file_format == "csv" and layout in TRANSACTIONS_ONLY_CSV:  # only rows are printed
        kinds = [k for k in kinds if k == "duplicate_row"]
    return kinds


def _pages_to_pdf(images: list[Image.Image]) -> bytes:
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=200, quality=80)
    return clean_pdf(out.getvalue())


def _make(
    doc: DocData,
    file_format: str,
    layout: str,
    rng: Random,
    renderer: Renderer,
    difficulty: Difficulty = "plain",
) -> tuple[bytes, dict[str, list[Location]], int]:
    if file_format in STRUCTURED:
        writer = {"xlsx": to_xlsx, "csv": to_csv, "json": to_json, "xml": to_xml}[file_format]
        data, places = writer(doc, layout, rng)
        return data, places, 1
    if file_format in {"docx", "md"} and doc.document_type in BREADTH:
        writer = {"docx": to_docx_generic, "md": to_markdown_generic}[file_format]
        data, places = writer(doc, layout, rng)
        return data, places, 1
    if file_format in {"docx", "html", "md"}:
        writer = {"docx": to_docx, "html": to_html_file, "md": to_markdown}[file_format]
        data, places = writer(doc, layout, rng, difficulty)
        return data, places, 1
    made = renderer.render(to_html(doc, layout, rng, difficulty))
    if file_format == "pdf":
        return made.pdf, dict(made.boxes), len(made.pages)
    images, matrices, sizes = [], [], []
    for png in made.pages:
        with Image.open(io.BytesIO(png)) as opened:
            sizes.append(opened.size)
        image, matrix = degrade(png, file_format, rng, rough=difficulty == "hard")
        images.append(image)
        matrices.append(matrix)
    places = {
        name: [move_box(b, matrices[b.page - 1], sizes[b.page - 1], images[b.page - 1].size) for b in boxes]
        for name, boxes in made.boxes.items()
    }
    if file_format == "scan":
        return _pages_to_pdf(images), places, len(images)
    if len(images) != 1:
        raise ValueError("a photo holds one page")
    out = io.BytesIO()
    images[0].save(out, "JPEG", quality=80)
    return out.getvalue(), places, 1


def _truth_fields(
    doc: DocData, places: dict[str, list[Location]], *, optional: bool
) -> dict[str, TruthField]:
    """Truth is what the file prints. Only spreadsheet variants may leave fields out."""
    found = {}
    for name, value in doc.fields.items():
        locations = list(places.get(name, []))
        if isinstance(value, list):
            locations = [loc for key, locs in places.items() if key.startswith(f"{name}.") for loc in locs]
        elif row := doc.row_answers.get(name):
            locations += [loc for key, locs in places.items() if key.startswith(f"{row}.") for loc in locs]
        if value is not None and value != "UNKNOWN" and not locations:
            if not optional:
                raise ValueError(f"{doc.document_type}: {name} was not printed")
            value = "UNKNOWN" if value in {"YES", "NO"} else None
        found[name] = TruthField(value=value, locations=locations)
    return found


def build_corpus(
    seed: int,
    per_cell: int,
    out: Path,
    difficulty: Difficulty = "plain",
    kind: Literal["core", "breadth"] = "core",
    layouts: tuple[str, ...] = LAYOUTS,
    skip_misfits: bool = False,
    skipped: list[str] | None = None,
) -> int:
    """core: pay stubs, bank statements and receipts. breadth: the types in generator/types.py (plain only).
    layouts: build only these layouts (each keeps its own households and seeds, so the rest of a corpus is unchanged).
    skip_misfits: a document that does not fit its page is skipped (its path added to `skipped`, if given) and the
    next one takes its place, instead of stopping."""
    if unknown := [layout for layout in layouts if layout not in LAYOUTS]:
        raise ValueError(f"unknown layouts: {', '.join(unknown)}")
    if kind == "breadth" and difficulty != "plain":
        raise ValueError("breadth documents come in plain difficulty only")
    formats = FORMATS if kind == "core" else {name: spec.formats for name, spec in BREADTH.items()}
    truths: list[Truth] = []
    with Renderer() as renderer:
        for layout in layouts:
            waiting = {(t, f): per_cell for t, kinds in formats.items() for f in kinds}
            documents = (
                _documents(seed, layout, difficulty) if kind == "core" else _breadth_documents(seed, layout)
            )
            for doc in documents:
                file_format = next(
                    (f for f in formats[doc.document_type] if waiting[doc.document_type, f]), None
                )
                if file_format is None:
                    if not any(waiting.values()):
                        break
                    continue
                waiting[doc.document_type, file_format] -= 1
                n = per_cell - waiting[doc.document_type, file_format] - 1
                rng = Random(f"{seed}:{doc.document_type}:{file_format}:{layout}:{n}")
                doc = plant(doc, rng, _allowed_problems(doc.document_type, file_format, layout))
                path = Path(doc.document_type) / file_format / layout / f"{n:03}.{EXTENSION[file_format]}"
                try:
                    data, places, pages = _make(doc, file_format, layout, rng, renderer, difficulty)
                except LayoutError as error:
                    if not skip_misfits:
                        raise LayoutError(f"{difficulty} {path.as_posix()}: {error}") from error
                    waiting[doc.document_type, file_format] += (
                        1  # a document that cannot be laid out is skipped
                    )
                    if skipped is not None:
                        skipped.append(path.as_posix())
                    continue
                (out / path).parent.mkdir(parents=True, exist_ok=True)
                (out / path).write_bytes(data)
                truths.append(
                    Truth(
                        document_id=hashlib.sha256(data).hexdigest(),
                        file=path.as_posix(),
                        document_type=doc.document_type,
                        format=file_format,
                        layout=layout,
                        split=SPLIT[layout],
                        household=doc.household,
                        pages=pages,
                        fields=_truth_fields(doc, places, optional=file_format in STRUCTURED),
                        planted=doc.planted,
                        difficulty=difficulty,
                        handwritten=list(WRITTEN)
                        if "pen" in doc.context and file_format in PEN_SHOWN
                        else [],
                    )
                )
    truths.sort(key=lambda t: t.file)
    lines = [
        t.model_dump_json(
            exclude={
                k
                for k, empty in (("difficulty", t.difficulty == "plain"), ("handwritten", not t.handwritten))
                if empty
            }
        )
        for t in truths
    ]
    (out / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(truths)


def read_manifest(corpus: Path) -> list[Truth]:
    lines = (corpus / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    return [Truth.model_validate_json(line) for line in lines]


def page_images(file: Path, dpi: int = 150) -> list[Image.Image]:
    """Every page of a PDF or image file, as RGB."""
    if file.suffix.lower() != ".pdf":
        with Image.open(file) as opened:
            return [opened.convert("RGB")]
    with _PDFIUM:
        pdf = pypdfium2.PdfDocument(file)
        try:
            return [page.render(scale=dpi / 72).to_pil().convert("RGB") for page in pdf]
        finally:
            pdf.close()
