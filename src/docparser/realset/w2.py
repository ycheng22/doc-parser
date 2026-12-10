"""Official IRS W-2 forms filled with made-up values, as a corpus in the manifest format, split `real`.

Needs the uv `dev` dependency group (pypdf fills the form; it is imported here only, when the builder runs).
The current fillable fw2.pdf is downloaded from irs.gov. Each of 20 households from generator/households.py (made-up
people and employers; households of their own) gets the values of generator/tax_form.py for the form's printed tax
year. Each is written twice:
- pdf: Copy B (the page an employee files) alone, filled and flattened, so the values are page text as in a W-2
  printed by payroll software (the parsers do not read form fields);
- scan: the same page rendered at 200 dpi through generator/degrade.py's scan mode, saved as an image PDF.
Truth is the 10 tax_form fields; locations are the form fields' boxes (moved with the scan).
"""

import hashlib
import io
import re
import urllib.request
from pathlib import Path
from random import Random

from PIL import Image

from docparser.contracts.locations import PageBox
from docparser.contracts.truth import Truth, TruthField
from docparser.generator.corpus import _pages_to_pdf
from docparser.generator.degrade import degrade, move_box
from docparser.generator.households import make_household
from docparser.generator.render import clean_pdf
from docparser.generator.tax_form import tax_forms
from docparser.pdfium import LOCK

URL = "https://www.irs.gov/pub/irs-pdf/fw2.pdf"
COPY_B = "CopyB[0].CopyB_Top[0]"  # the upper form on the Copy B page
COUNT = 20
HOUSEHOLDS = 900_000_000_000  # W-2 households: apart from every generated corpus
DPI = 200
# form field (its last name part) -> what it prints
BOXES = {
    "f2_01[0]": "ssn",
    "f2_02[0]": "employer_ein",
    "f2_03[0]": "employer_block",
    "f2_04[0]": "control",
    "f2_05[0]": "first_name",
    "f2_06[0]": "last_name",
    "f2_08[0]": "employee_address",
    "f2_09[0]": "wages",
    "f2_10[0]": "federal_withheld",
    "f2_11[0]": "ss_wages",
    "f2_12[0]": "ss_tax",
    "f2_13[0]": "medicare_wages",
    "f2_14[0]": "medicare_tax",
    "f2_20[0]": "code_12a",
    "f2_21[0]": "amount_12a",
    "f2_31[0]": "state",
    "f2_32[0]": "state_id",
    "f2_35[0]": "state_wages",
    "f2_37[0]": "state_tax",
}
WHERE = {  # truth field -> the form fields that print it
    "employer": ["f2_03[0]"],
    "employee": ["f2_05[0]", "f2_06[0]"],
    "employer_ein": ["f2_02[0]"],
    "wages": ["f2_09[0]"],
    "federal_withheld": ["f2_10[0]"],
    "ss_wages": ["f2_11[0]"],
    "ss_tax": ["f2_12[0]"],
    "medicare_wages": ["f2_13[0]"],
    "medicare_tax": ["f2_14[0]"],
}


def download(out: Path) -> Path:
    path = out / "fw2.pdf"
    if not path.exists():
        request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
        except OSError as error:
            raise RuntimeError(f"cannot download {URL} ({error})") from error
        if not data.startswith(b"%PDF"):
            raise RuntimeError(f"{URL} did not return a PDF")
        out.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


def _name(annotation) -> str:
    parts, node = [], annotation
    while node is not None:
        if "/T" in node:
            parts.append(str(node["/T"]))
        node = node.get("/Parent")
        node = node.get_object() if node is not None else None
    return ".".join(reversed(parts))


def _copy_b(reader) -> int:
    for n, page in enumerate(reader.pages):
        if any(COPY_B in _name(a.get_object()) for a in page.get("/Annots") or []):
            return n
    raise RuntimeError("fw2.pdf has no Copy B form")


def _year(text: str) -> str:
    years = re.findall(r"\b(20\d\d)\b", text)
    if not years:
        raise RuntimeError("fw2.pdf: no tax year printed on Copy B")
    return max(set(years), key=years.count)


def _printed(values: dict, context: dict, extras: dict) -> dict[str, str]:
    first, _, last = values["employee"].partition(" ")
    shown = {
        "ssn": context["ssn"],
        "employer_block": f"{values['employer']}\n{context['employer_address']}",
        "control": context["control"],
        "first_name": first,
        "last_name": last,
        "employee_address": context["employee_address"],
        "state": context["state"],
        "state_id": context["state_id"],
        "state_wages": extras["state_wages"],
        "state_tax": extras["state_tax"],
        **{k: values[k] for k in WHERE if k not in {"employer", "employee"}},
    }
    if extras["deferral"] != "0.00":
        shown |= {"code_12a": "D", "amount_12a": extras["deferral"]}
    return shown


def _fill(blank: bytes, page_index: int, shown: dict[str, str]) -> tuple[bytes, dict[str, PageBox]]:
    """Copy B alone, filled and flattened; and each form field's box (top-left origin, 0..1)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(blank)))
    for n in reversed(range(len(writer.pages))):
        if n != page_index:
            writer.remove_page(n)
    page = writer.pages[0]
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    boxes, values = {}, {}
    for annotation in page.get("/Annots") or []:
        widget = annotation.get_object()
        full = _name(widget)
        if COPY_B not in full or (short := full.rsplit(".", 1)[-1]) not in BOXES:
            continue
        x0, y0, x1, y1 = (float(v) for v in widget["/Rect"])
        boxes[short] = PageBox(page=1, x0=x0 / width, y0=1 - y1 / height, x1=x1 / width, y1=1 - y0 / height)
        if (value := shown.get(BOXES[short])) is not None:
            values[full] = value
    if missing := [k for k in BOXES if k not in boxes]:
        raise RuntimeError(f"fw2.pdf Copy B lacks fields {missing}: the form changed")
    writer.set_need_appearances_writer(False)
    writer.update_page_form_field_values(page, values, auto_regenerate=False, flatten=True)
    writer.remove_annotations(subtypes="/Widget")
    if "/AcroForm" in writer._root_object:
        del writer._root_object[NameObject("/AcroForm")]
    out = io.BytesIO()
    writer.write(out)
    return clean_pdf(out.getvalue()), boxes


def _render(pdf: bytes) -> bytes:
    import pypdfium2

    with LOCK:
        document = pypdfium2.PdfDocument(pdf)
        try:
            image = document[0].render(scale=DPI / 72).to_pil().convert("RGB")
        finally:
            document.close()
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _year_box(pdf: bytes, year: str) -> list[PageBox]:
    import pdfplumber

    # pdfplumber reads text with pdfminer, not PDFium; the lock is taken as for every PDF library call here, so the
    # builder is safe beside the parsers whatever pdfplumber renders with
    with LOCK, pdfplumber.open(io.BytesIO(pdf)) as document:
        page = document.pages[0]
        words = [w for w in page.extract_words() if w["text"] == year and w["top"] < page.height / 2]
        return [
            PageBox(
                page=1,
                x0=w["x0"] / page.width,
                y0=w["top"] / page.height,
                x1=w["x1"] / page.width,
                y1=w["bottom"] / page.height,
            )
            for w in words[:1]
        ]


def build_w2(out: Path) -> int:
    """Download fw2.pdf if needed and write the corpus (20 filled PDFs and 20 scans). Returns the document count."""
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("the W-2 builder needs the dev dependency group (uv sync --group dev)") from error

    blank = download(out).read_bytes()
    reader = PdfReader(io.BytesIO(blank))
    page_index = _copy_b(reader)
    year = _year(reader.pages[page_index].extract_text() or "")
    truths = []
    for n in range(COUNT):
        household = make_household(HOUSEHOLDS + n)
        doc = tax_forms(household, 1, year=int(year))[0]
        pdf, boxes = _fill(blank, page_index, _printed(doc.fields, doc.context, doc.extras))
        places = {name: [boxes[k] for k in keys] for name, keys in WHERE.items()}
        places["tax_year"] = _year_box(pdf, year)
        png = _render(pdf)
        with Image.open(io.BytesIO(png)) as opened:
            size_in = opened.size
        image, matrix = degrade(png, "scan", Random(f"w2:{n}"))
        scan = _pages_to_pdf([image])
        moved = {k: [move_box(b, matrix, size_in, image.size) for b in v] for k, v in places.items()}
        for file_format, data, where in (("pdf", pdf, places), ("scan", scan, moved)):
            file = f"tax_form/{file_format}/irs/{n:03}.pdf"
            (out / file).parent.mkdir(parents=True, exist_ok=True)
            (out / file).write_bytes(data)
            truths.append(
                Truth(
                    document_id=hashlib.sha256(data).hexdigest(),
                    file=file,
                    document_type="tax_form",
                    format=file_format,
                    layout="irs",
                    split="real",
                    household=doc.household,
                    pages=1,
                    fields={
                        k: TruthField(value=v, locations=where.get(k, [])) for k, v in doc.fields.items()
                    },
                )
            )
    truths.sort(key=lambda t: t.file)
    lines = [t.model_dump_json(exclude={"planted", "difficulty", "handwritten"}) for t in truths]
    (out / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(truths)
