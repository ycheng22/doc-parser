"""OCR results kept on disk, so a rerun reads the same words instead of running OCR again.

The key is made from the prepared image's bytes, the engine and its settings: change any of them and the page is read
again. Files hold only word text, scores and boxes, under ~/.docparser/ocr/ (outside the repo).
"""

import hashlib
import json
from collections.abc import Callable

from docparser.ai.ledger import home
from docparser.ocr.engine import OcrWord


def key_of(*parts: str | bytes) -> str:
    digest = hashlib.sha256()
    for part in parts:
        data = part if isinstance(part, bytes) else part.encode("utf-8")
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def cached(key: str, compute: Callable[[], list[OcrWord]]) -> list[OcrWord]:
    path = home() / "ocr" / key[:2] / f"{key}.json"
    if path.exists():
        return [OcrWord.model_validate(w) for w in json.loads(path.read_text(encoding="utf-8"))]
    words = compute()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps([w.model_dump() for w in words]), encoding="utf-8")
    temporary.replace(path)
    return words
