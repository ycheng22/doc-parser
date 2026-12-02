"""One page image to words: clean it, read it (through the cache), and turn it a quarter at a time when it reads
badly upright. Boxes stay in the prepared image's pixels; `cleanup.to_original` maps them back."""

import statistics
from typing import Literal

import numpy as np

from docparser.ocr.cache import cached, key_of
from docparser.ocr.cleanup import DEFAULT, Prepared, Settings, prepare, quarter_turn
from docparser.ocr.engine import ENGINE_ID, OcrWord, read_image

READS_WELL = 0.85  # mean word score at or above which the upright reading is kept without trying turns
CLEARLY_BETTER = 0.1  # a turned reading replaces the upright one only when its mean score is this much higher
MIN_WORDS = 5


def mean_score(words: list[OcrWord]) -> float:
    return statistics.fmean(w.score for w in words) if words else 0.0


def _read(prepared: Prepared, settings: Settings) -> list[OcrWord]:
    key = key_of(prepared.image.tobytes(), str(prepared.image.shape), ENGINE_ID, settings.key())
    return cached(key, lambda: read_image(prepared.image))


def read_page(
    image: np.ndarray, kind: Literal["scan", "photo"], settings: Settings = DEFAULT
) -> tuple[Prepared, list[OcrWord]]:
    prepared = prepare(image, kind=kind, settings=settings)
    words = _read(prepared, settings)
    if mean_score(words) >= READS_WELL and len(words) >= MIN_WORDS:
        return prepared, words
    best = (prepared, words)
    for degrees in (180, 90, 270):
        turned = quarter_turn(prepared, degrees)
        found = _read(turned, settings)
        if len(found) >= MIN_WORDS and mean_score(found) >= mean_score(best[1]) + CLEARLY_BETTER:
            best = (turned, found)
    if best[0] is not prepared:
        best[0].notes.append(f"turned {best[0].turned} degrees: it read better")
    return best
