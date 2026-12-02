"""The one place that knows which OCR library is used. Chosen by measurement (scripts/ocr_bakeoff.py): docTR read
80.1% of development truth values exactly, RapidOCR 74.8%, at about the same speed on CPU.

Models: FAST-base for text detection and CRNN-VGG16-BN for recognition, pretrained by the docTR project and fetched
to its cache on first use (outside the repo). Runs on CPU; uses a GPU only if PyTorch already sees one.
"""

import threading
from importlib.metadata import version

import numpy as np

from docparser.contracts.base import Model

DETECTION, RECOGNITION = "fast_base", "crnn_vgg16_bn"
ENGINE_ID = f"doctr {version('python-doctr')} {DETECTION}+{RECOGNITION}"

_model = None
_lock = threading.Lock()


class OcrWord(Model):
    text: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1 in pixels of the image given
    score: float  # the engine's own, 0..1


def _predictor():
    global _model
    if _model is None:
        from doctr.models import ocr_predictor

        _model = ocr_predictor(det_arch=DETECTION, reco_arch=RECOGNITION, pretrained=True)
    return _model


def read_image(image: np.ndarray) -> list[OcrWord]:
    """Words on an RGB uint8 image, in the engine's reading order."""
    h, w = image.shape[:2]
    words: list[OcrWord] = []
    with _lock:  # one model, one page at a time
        result = _predictor()([np.ascontiguousarray(image[..., :3])])
    for page in result.pages:
        for block in page.blocks:
            for line in block.lines:
                for word in line.words:
                    if not word.value.strip():
                        continue
                    (x0, y0), (x1, y1) = word.geometry
                    words.append(
                        OcrWord(
                            text=word.value,
                            box=(x0 * w, y0 * h, x1 * w, y1 * h),
                            score=round(float(word.confidence), 4),
                        )
                    )
    return words
