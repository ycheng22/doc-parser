"""Make clean page images look scanned or photographed, and move truth boxes with them."""

import io
from random import Random
from typing import Literal

import cv2
import numpy as np
from PIL import Image

from docparser.contracts.locations import PageBox

Matrix = np.ndarray


def degrade(png: bytes, mode: Literal["scan", "photo"], rng: Random) -> tuple[Image.Image, Matrix]:
    """The degraded image, and the 3x3 matrix from input pixels to output pixels."""
    with Image.open(io.BytesIO(png)) as opened:
        image = np.array(opened.convert("RGB"))
    noise = np.random.default_rng(rng.getrandbits(32))
    if mode == "scan":
        scale = 1700 / image.shape[1]  # 8.5 inches at 200 DPI
        size = (1700, round(image.shape[0] * scale))
        shrink = np.diag([scale, scale, 1.0])
        turn = np.vstack(
            [cv2.getRotationMatrix2D((size[0] / 2, size[1] / 2), rng.uniform(-2, 2), 1), [0, 0, 1]]
        )
        matrix = turn @ shrink
        out = cv2.warpPerspective(image, matrix, size, flags=cv2.INTER_AREA, borderValue=(250, 250, 250))
        grey = cv2.cvtColor(out, cv2.COLOR_RGB2GRAY).astype(np.float32)
        grey = (
            grey * rng.uniform(0.9, 1.0) + noise.normal(0, rng.uniform(3, 9), grey.shape) + rng.uniform(0, 10)
        )
        out = cv2.cvtColor(np.clip(grey, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2RGB)
    else:
        h, w = image.shape[:2]
        corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        moved = corners + np.float32(
            [[rng.uniform(-0.04, 0.04) * w, rng.uniform(-0.03, 0.03) * h] for _ in range(4)]
        )
        moved = moved * 0.92 + np.float32([w * 0.04, h * 0.04])
        matrix = cv2.getPerspectiveTransform(corners, moved)
        out = cv2.warpPerspective(image, matrix, (w, h), borderValue=(110, 100, 90)).astype(np.float32)
        angle = rng.uniform(0, 2 * np.pi)
        ys, xs = np.mgrid[0:h, 0:w]
        ramp = (np.cos(angle) * xs / w + np.sin(angle) * ys / h + 1.5) / 3
        out *= (1 - rng.uniform(0.1, 0.4) * ramp)[..., None]
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.3))
        out = np.clip(out + noise.normal(0, rng.uniform(2, 6), out.shape), 0, 255).astype(np.uint8)
    quality = rng.randint(60, 85)
    buffer = io.BytesIO()
    Image.fromarray(out).save(buffer, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buffer.getvalue())).convert("RGB"), matrix


def move_box(box: PageBox, matrix: Matrix, size_in: tuple[int, int], size_out: tuple[int, int]) -> PageBox:
    """The upright box around the moved corners. Sizes are (width, height)."""
    xs, ys = [box.x0 * size_in[0], box.x1 * size_in[0]], [box.y0 * size_in[1], box.y1 * size_in[1]]
    corners = np.float32([[[x, y] for x in xs for y in ys]])
    moved = cv2.perspectiveTransform(corners, matrix)[0] / np.float32(size_out)
    low, high = np.clip(moved.min(axis=0), 0, 1), np.clip(moved.max(axis=0), 0, 1)
    return PageBox(page=box.page, x0=float(low[0]), y0=float(low[1]), x1=float(high[0]), y1=float(high[1]))
