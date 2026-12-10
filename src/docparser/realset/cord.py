"""CORD v2 receipts (test split, 100 receipts, CC BY 4.0) as a corpus in the manifest format, split `real`.

Downloaded with the standard library from the Hugging Face dataset-server rows API. Truth comes from CORD's
gt_parse, mapped conservatively to the receipt schema:
- total <- total.total_price, subtotal <- sub_total.subtotal_price, tax <- sub_total.tax_price;
- items <- menu (label <- nm, amount <- price), only when every menu entry has one name and one readable price and
  none has sub-entries (toppings, set contents), whose place in the items table is unclear.
A field CORD does not label on a receipt (always: merchant, date, tip, returnable) is left out of the truth, so it is
not scored. An amount that is a list, or that cannot be read for certain, is left out too.
Amounts are mostly Indonesian rupiah, with "." or "," as the thousands separator: "45.000" is 45000.00. A leading
"(" marks a negative amount, closed or not: "(45.000)" and "(45.000" are -45000.00.
Locations come from CORD's word boxes (value words only, not label words).
A row whose JSON or ground truth cannot be read stops the build with a message (no traceback), and so does an image
that repeats an earlier one: a document id is the image's sha256, and two receipts must never share one.
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from decimal import Decimal
from pathlib import Path

from docparser.contracts.locations import PageBox
from docparser.contracts.truth import Truth, TruthField

DATASET = "naver-clova-ix/cord-v2"
ROWS = "https://datasets-server.huggingface.co/rows"
PAGE = 10  # the server refuses larger pages of this dataset (scan size limit)
COUNT = 100
FIELDS = {
    "total": ("total", "total_price"),
    "subtotal": ("sub_total", "subtotal_price"),
    "tax": ("sub_total", "tax_price"),
}
ATTRIBUTION = (
    "CORD v2 test split (naver-clova-ix/cord-v2 on Hugging Face), CC BY 4.0.\n"
    "Park et al., CORD: A Consolidated Receipt Dataset for Post-OCR Parsing, 2019.\n"
    "Images unchanged; truth mapped by docparser.realset.cord. Not for git.\n"
)


def _get(url: str, tries: int = 4) -> bytes:
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers={"User-Agent": "docparser"}), timeout=60
            ) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == tries - 1:
                raise RuntimeError(
                    f"cannot reach {urllib.parse.urlsplit(url).netloc} ({error}); the CORD download needs "
                    "the Hugging Face dataset-server"
                ) from error
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def _rows() -> list[dict]:
    rows = []
    for offset in range(0, COUNT, PAGE):
        query = urllib.parse.urlencode(
            {"dataset": DATASET, "config": "default", "split": "test", "offset": offset, "length": PAGE}
        )
        try:
            page = json.loads(_get(f"{ROWS}?{query}"))
        except ValueError as error:
            raise RuntimeError(
                f"the dataset-server sent CORD rows that are not JSON (offset {offset})"
            ) from error
        if not isinstance(page, dict) or "rows" not in page:
            error = page.get("error") if isinstance(page, dict) else None
            raise RuntimeError(f"the dataset-server refused the CORD rows: {str(error)[:200]}")
        rows += page["rows"]
    if sorted(r["row_idx"] for r in rows) != list(range(COUNT)):
        raise RuntimeError(f"expected CORD test rows 0..{COUNT - 1}, got {len(rows)} rows")
    return sorted(rows, key=lambda r: r["row_idx"])


_GROUPED = re.compile(r"\d{1,3}(?:([.,])\d{3})+")  # thousands groups with one separator: 45.000, 1,250,000


def amount(raw: object) -> str | None:
    """A CORD amount as the schema's money string ("45000.00"), or None when it cannot be read for certain."""
    if not isinstance(raw, str):
        return None  # a list of amounts, or nothing
    text = raw.strip()
    negative = text.startswith("(")  # "(45.000)", or "(45.000" with its closing bracket lost
    text = text.strip("()").strip()
    text = re.sub(r"^(?:rp\.?|[@*:])\s*", "", text, flags=re.IGNORECASE).strip()
    if text.startswith("-"):
        negative, text = True, text[1:].strip()
    if m := _GROUPED.fullmatch(text):
        value = Decimal(text.replace(m[1], ""))
    elif re.fullmatch(r"\d+", text):
        value = Decimal(text)
    elif re.fullmatch(r"\d+\.\d{2}", text) or re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{2}", text):
        value = Decimal(text.replace(",", ""))
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{2}", text):
        value = Decimal(text.replace(".", "").replace(",", "."))
    else:
        return None
    return f"{-value if negative and value else value:.2f}"


def _boxes(lines: list[dict], category: str, size: dict) -> list[PageBox]:
    found = []
    for line in lines:
        if line["category"] != category:
            continue
        for word in line["words"]:
            if word.get("is_key"):
                continue  # a label word, such as TOTAL
            q = word["quad"]
            xs, ys = [q["x1"], q["x2"], q["x3"], q["x4"]], [q["y1"], q["y2"], q["y3"], q["y4"]]
            found.append(
                PageBox(
                    page=1,
                    x0=max(0.0, min(xs) / size["width"]),
                    y0=max(0.0, min(ys) / size["height"]),
                    x1=min(1.0, max(xs) / size["width"]),
                    y1=min(1.0, max(ys) / size["height"]),
                )
            )
    return found


def _items(menu: object) -> tuple[list[dict] | None, str]:
    entries = menu if isinstance(menu, list) else [menu] if isinstance(menu, dict) else []
    if not entries:
        return None, "no menu"
    rows = []
    for entry in entries:
        if "sub" in entry:
            return None, "sub-entries"
        name, price = entry.get("nm"), amount(entry.get("price"))
        if not isinstance(name, str) or not name.strip():
            return None, "entry without one name"
        if price is None:
            return None, "entry without a readable price"
        rows.append({"label": " ".join(name.split()), "amount": price})
    return rows, "mapped"


def truth_fields(parse: dict, lines: list[dict], size: dict, why: Counter) -> dict[str, TruthField]:
    """The receipt fields CORD labels, with their word boxes. `why` counts why a field was left out."""
    fields: dict[str, TruthField] = {}
    for name, (group, key) in FIELDS.items():
        part = parse.get(group)
        raw = part.get(key) if isinstance(part, dict) else None
        if raw is None:
            why[f"{name}: not labelled"] += 1
            continue
        value = amount(raw)
        if value is None:
            why[f"{name}: {'several amounts' if isinstance(raw, list) else 'not read for certain'}"] += 1
            continue
        fields[name] = TruthField(value=value, locations=_boxes(lines, f"{group}.{key}", size))
    rows, reason = _items(parse.get("menu"))
    if rows is None:
        why[f"items: {reason}"] += 1
    else:
        boxes = _boxes(lines, "menu.nm", size) + _boxes(lines, "menu.price", size)
        fields["items"] = TruthField(value=rows, locations=boxes)
    return fields


def build_cord(out: Path) -> tuple[int, Counter, Counter]:
    """Download and write the corpus. Returns (receipts, receipts per field, reasons fields were left out)."""
    rows = _rows()
    (out / "source").mkdir(parents=True, exist_ok=True)
    (out / "receipt" / "photo" / "cord").mkdir(parents=True, exist_ok=True)
    have, why, truths = Counter(), Counter(), []
    ids: dict[str, int] = {}  # document id -> the CORD row that has it
    for row in rows:
        try:
            index, image, raw = row["row_idx"], row["row"]["image"], row["row"]["ground_truth"]
            source = image["src"]
        except (KeyError, TypeError) as error:
            raise RuntimeError("a CORD row lacks its index, image or ground truth") from error
        data = _get(source)
        if not data.startswith(b"\xff\xd8"):
            raise RuntimeError(f"CORD test {index}: the image is not a JPEG")
        document_id = hashlib.sha256(data).hexdigest()
        if (first := ids.setdefault(document_id, index)) != index:
            raise RuntimeError(
                f"CORD test {index}: the same image as CORD test {first}; document ids would collide"
            )
        try:
            gt = json.loads(raw)
            size = gt["meta"]["image_size"]
            fields = truth_fields(gt["gt_parse"], gt.get("valid_line", []), size, why)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise RuntimeError(
                f"CORD test {index}: its ground truth is not readable ({type(error).__name__})"
            ) from error
        file = f"receipt/photo/cord/{index:03}.jpg"
        (out / file).write_bytes(data)
        (out / "source" / f"{index:03}.json").write_text(raw, encoding="utf-8")
        have.update(fields.keys())
        truths.append(
            Truth(
                document_id=document_id,
                file=file,
                document_type="receipt",
                format="photo",
                layout="cord",
                split="real",
                household=f"cord-{index:03}",
                pages=1,
                fields=fields,
            )
        )
    lines = [t.model_dump_json(exclude={"planted", "difficulty", "handwritten"}) for t in truths]
    (out / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "ATTRIBUTION.txt").write_text(ATTRIBUTION, encoding="utf-8")
    return len(truths), have, why
