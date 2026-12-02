"""Phase 2, Task 2: compare OCR engines on development scans and photos, with no image cleanup.

Each engine runs in its own environment, so candidates never enter pyproject.toml:

    uv run --with rapidocr --with onnxruntime python scripts/ocr_bakeoff.py run rapidocr
    uv run --with python-doctr python scripts/ocr_bakeoff.py run doctr
    uv run python scripts/ocr_bakeoff.py report

For every truth field with a page box, the OCR words whose centres fall in that box are put in reading order; the
field counts as read when some run of them, normalized as the field's type, equals the truth value. Only development layouts
(A, B) are used.
"""

import json
import statistics
import sys
import time
from importlib.metadata import version
from pathlib import Path
from random import Random

import numpy as np
import pypdfium2
from PIL import Image

from docparser.contracts.values import FieldType, normalize
from docparser.registry.loader import load_registry

CORPORA = {"plain": Path("data/generated"), "hard": Path("data/hard")}
PER_FORMAT = 10  # per format and difficulty: 10 scans and 10 photos, plain and hard, 40 images
OUT = Path("runs/ocr-bakeoff")
DPI = 300


def sample() -> list[tuple[str, dict]]:
    chosen = []
    for difficulty, root in CORPORA.items():
        truths = [json.loads(line) for line in (root / "manifest.jsonl").open(encoding="utf-8")]
        for file_format in ("scan", "photo"):
            pool = [t for t in truths if t["format"] == file_format and t["split"] == "dev"]
            chosen += [
                (difficulty, t)
                for t in Random(f"bakeoff:{difficulty}:{file_format}").sample(pool, PER_FORMAT)
            ]
    return chosen


def page_image(root: Path, truth: dict) -> np.ndarray:
    path = root / truth["file"]
    if path.suffix == ".pdf":
        document = pypdfium2.PdfDocument(path)
        try:
            return document[0].render(scale=DPI / 72).to_numpy()[..., :3].copy()
        finally:
            document.close()
    return np.array(Image.open(path).convert("RGB"))


# Each reader returns words as (text, score, (x0, y0, x1, y1) in pixels).
def rapidocr_reader():
    from rapidocr import RapidOCR

    engine = RapidOCR()

    def read(image: np.ndarray) -> list[tuple[str, float, tuple[float, float, float, float]]]:
        result = engine(image, return_word_box=True)
        words = []
        for text, score, quad in _flat(result.word_results or ()):
            if quad is not None and text.strip():
                xs, ys = [p[0] for p in quad], [p[1] for p in quad]
                words.append((text, float(score), (min(xs), min(ys), max(xs), max(ys))))
        return words

    return read, f"rapidocr {version('rapidocr')} / onnxruntime {version('onnxruntime')}"


def _flat(items):
    """RapidOCR nests words in lines, except an empty result, which is one bare (text, score, box)."""
    if len(items) == 3 and isinstance(items[0], str):
        yield items
        return
    for item in items:
        yield from _flat(item)


def doctr_reader():
    from doctr.models import ocr_predictor

    model = ocr_predictor(pretrained=True)

    def read(image: np.ndarray) -> list[tuple[str, float, tuple[float, float, float, float]]]:
        h, w = image.shape[:2]
        words = []
        for page in model([image]).pages:
            for block in page.blocks:
                for line in block.lines:
                    for word in line.words:
                        (x0, y0), (x1, y1) = word.geometry
                        words.append((word.value, float(word.confidence), (x0 * w, y0 * h, x1 * w, y1 * h)))
        return words

    return read, f"python-doctr {version('python-doctr')} / torch {version('torch')}"


def run(engine: str) -> None:
    read, name = {"rapidocr": rapidocr_reader, "doctr": doctr_reader}[engine]()
    types = {s.id: {f.name: f.type for f in s.fields} for s in load_registry().values()}
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    read(np.full((64, 256, 3), 255, np.uint8))  # load models before timing
    for difficulty, truth in sample():
        image = page_image(CORPORA[difficulty], truth)
        started = time.perf_counter()
        words = read(image)
        seconds = time.perf_counter() - started
        h, w = image.shape[:2]
        fields = {}
        for name_, field in truth["fields"].items():
            field_type = types[truth["document_type"]].get(name_)
            boxes = [b for b in field["locations"] if b.get("kind") == "page_box" and b["page"] == 1]
            if not isinstance(field["value"], str) or not boxes or field_type in (None, FieldType.yes_no):
                continue
            fields[name_] = any(_reads(words, box, w, h, field_type, field["value"]) for box in boxes)
        rows.append(
            {
                "difficulty": difficulty,
                "format": truth["format"],
                "file": truth["file"],
                "seconds": seconds,
                "fields": fields,
                "mean_score": statistics.fmean(s for _, s, _ in words) if words else 0.0,
            }
        )
        print(
            f"{difficulty:5} {truth['file']:40} {seconds:5.1f}s {sum(fields.values())}/{len(fields)}",
            flush=True,
        )
    (OUT / f"{engine}.json").write_text(
        json.dumps({"engine": name, "rows": rows}, indent=1), encoding="utf-8"
    )


def _reads(words, box: dict, w: int, h: int, field_type: FieldType, wanted: str) -> bool:
    pad = 0.25 * (box["y1"] - box["y0"]) * h
    x0, y0, x1, y1 = box["x0"] * w - pad, box["y0"] * h - pad, box["x1"] * w + pad, box["y1"] * h + pad
    inside = [
        (b[1], b[0], text)
        for text, _, b in words
        if x0 <= (b[0] + b[2]) / 2 <= x1 and y0 <= (b[1] + b[3]) / 2 <= y1
    ]
    inside.sort(key=lambda item: (round(item[0] / max(1.0, 0.6 * (y1 - y0))), item[1]))
    texts = [text for _, _, text in inside]
    # any run of words in the box: neighbours caught by the padding (a label, an address) do not count as misreads
    for start in range(len(texts)):
        for end in range(start + 1, len(texts) + 1):
            joined = " ".join(texts[start:end])
            if field_type is FieldType.text:
                if " ".join(joined.split()).casefold() == " ".join(wanted.split()).casefold():
                    return True
            elif normalize(field_type, joined) == wanted:
                return True
    return False


def report() -> None:
    print("| Engine | Difficulty | Format | Fields | Read exactly | Median s/page | p95 s/page |")
    print("|---|---|---|---|---|---|---|")
    for path in sorted(OUT.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        groups: dict[tuple[str, str], list[dict]] = {}
        for row in data["rows"]:
            groups.setdefault((row["difficulty"], row["format"]), []).append(row)
            groups.setdefault(("all", "all"), []).append(row)
        for (difficulty, file_format), rows in sorted(groups.items()):
            hits = [v for r in rows for v in r["fields"].values()]
            seconds = sorted(r["seconds"] for r in rows)
            p95 = seconds[min(len(seconds) - 1, round(0.95 * (len(seconds) - 1)))]
            print(
                f"| {data['engine']} | {difficulty} | {file_format} | {len(hits)} | "
                f"{100 * sum(hits) / max(1, len(hits)):.1f}% | {statistics.median(seconds):.1f} | {p95:.1f} |"
            )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2])
    else:
        report()
