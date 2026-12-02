"""Make a page image easier to read, and keep the matrix that maps original pixels to cleaned ones.

Steps, each switchable so their worth can be measured:
- outline (photos): find the sheet of paper, the largest four-sided shape, and warp it flat;
- deskew: turn so text lines run level, angle found by the sharpest row profile;
- lighting: divide by a heavily blurred copy, which removes shadows, stains and glare (skipped on black-and-white
  fax-style pages, which have no shading left to remove);
- scale: resize by a fixed factor.

Every box read on the cleaned image goes back to the original with `to_original`, because evidence and truth boxes
are on the file as it is.
"""

from dataclasses import dataclass, field
from typing import Literal

import cv2
import numpy as np


@dataclass(frozen=True)
class Settings:
    """Defaults are what helped on development images (phase 2 plan, Tasks 3 and 4): the page outline lifted plain
    photos from 96.2% to 98.1% of values read. Deskew did not change what docTR reads, but a page tilted by 2 degrees
    splits one printed line into several layout lines and scrambles the words of names and dates, so it is on. Even
    lighting did not help and is off."""

    outline: bool = True
    deskew: bool = True
    lighting: bool = False
    scale: float = 1.0

    def key(self) -> str:
        return f"outline={self.outline};deskew={self.deskew};lighting={self.lighting};scale={self.scale}"


@dataclass
class Prepared:
    image: np.ndarray  # RGB uint8
    matrix: np.ndarray  # 3x3, original pixels -> prepared pixels
    turned: int = 0  # quarter turns applied after cleanup: 0, 90, 180 or 270 degrees
    notes: list[str] = field(default_factory=list)


DEFAULT = Settings()
MAX_SKEW = 6.0  # degrees searched either way


def prepare(image: np.ndarray, *, kind: Literal["scan", "photo"], settings: Settings = DEFAULT) -> Prepared:
    matrix = np.eye(3)
    out, notes = image, []
    if settings.outline and kind == "photo":
        found = _page_outline(out)
        if found is None:
            notes.append("no page outline found; image used as it is")
        else:
            warp, size = found
            out = cv2.warpPerspective(out, warp, size, flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
            matrix = warp @ matrix
    if settings.deskew:
        angle = _skew(out)
        if abs(angle) >= 0.1:
            h, w = out.shape[:2]
            turn = np.vstack([cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0), [0, 0, 1]])
            out = cv2.warpPerspective(out, turn, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
            matrix = turn @ matrix
    if settings.lighting and not _black_and_white(out):
        out = _even_lighting(out)
    if settings.scale != 1.0:
        h, w = out.shape[:2]
        size = (round(w * settings.scale), round(h * settings.scale))
        out = cv2.resize(out, size, interpolation=cv2.INTER_CUBIC if settings.scale > 1 else cv2.INTER_AREA)
        matrix = np.diag([settings.scale, settings.scale, 1.0]) @ matrix
    return Prepared(image=np.ascontiguousarray(out), matrix=matrix, notes=notes)


def quarter_turn(prepared: Prepared, degrees: int) -> Prepared:
    """The prepared image turned counter-clockwise by a multiple of 90 degrees, with its matrix updated."""
    if degrees % 360 == 0:
        return prepared
    h, w = prepared.image.shape[:2]
    codes = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}
    turned = cv2.rotate(prepared.image, codes[degrees % 360])
    move = {
        90: np.array([[0, 1, 0], [-1, 0, w - 1], [0, 0, 1]], float),
        180: np.array([[-1, 0, w - 1], [0, -1, h - 1], [0, 0, 1]], float),
        270: np.array([[0, -1, h - 1], [1, 0, 0], [0, 0, 1]], float),
    }[degrees % 360]
    return Prepared(
        image=turned,
        matrix=move @ prepared.matrix,
        turned=(prepared.turned + degrees) % 360,
        notes=prepared.notes,
    )


def to_original(
    box: tuple[float, float, float, float], prepared: Prepared
) -> tuple[float, float, float, float]:
    """The upright box, in original pixels, around a box's four corners mapped back."""
    x0, y0, x1, y1 = box
    corners = np.float32([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]])
    back = cv2.perspectiveTransform(corners, np.linalg.inv(prepared.matrix))[0]
    return float(back[:, 0].min()), float(back[:, 1].min()), float(back[:, 0].max()), float(back[:, 1].max())


def _grey(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image


def _page_outline(image: np.ndarray) -> tuple[np.ndarray, tuple[int, int]] | None:
    """The warp that lays the paper flat, and the flat size; None when no clear sheet is found."""
    h, w = image.shape[:2]
    small = 800 / max(h, w)
    grey = cv2.GaussianBlur(
        cv2.resize(_grey(image), None, fx=small, fy=small, interpolation=cv2.INTER_AREA), (5, 5), 0
    )
    _, mask = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    largest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(largest)
    if area < 0.05 * mask.size or area > 0.98 * mask.size:
        return None  # no sheet, or the sheet fills the frame and there is nothing to flatten
    quad = cv2.approxPolyDP(largest, 0.02 * cv2.arcLength(largest, True), True)
    if len(quad) != 4:
        return None
    corners = _ordered(quad.reshape(4, 2).astype(np.float32) / small)
    top, bottom = np.linalg.norm(corners[1] - corners[0]), np.linalg.norm(corners[2] - corners[3])
    left, right = np.linalg.norm(corners[3] - corners[0]), np.linalg.norm(corners[2] - corners[1])
    width, height = round(max(top, bottom)), round(max(left, right))
    target = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    return cv2.getPerspectiveTransform(corners, target).astype(float), (width, height)


def _ordered(points: np.ndarray) -> np.ndarray:
    """Top-left, top-right, bottom-right, bottom-left."""
    total, difference = points.sum(axis=1), np.diff(points, axis=1).ravel()
    return np.float32(
        [
            points[total.argmin()],
            points[difference.argmin()],
            points[total.argmax()],
            points[difference.argmax()],
        ]
    )


def _skew(image: np.ndarray) -> float:
    """Degrees to turn counter-clockwise so text lines are level: the angle whose row sums vary most."""
    grey = _grey(image)
    small = 1000 / max(grey.shape)
    grey = cv2.resize(grey, None, fx=small, fy=small, interpolation=cv2.INTER_AREA)
    ink = cv2.adaptiveThreshold(grey, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15).astype(
        np.float32
    )
    h, w = ink.shape
    if ink.sum() < 0.002 * ink.size:
        return 0.0  # blank page
    best, best_angle = -1.0, 0.0
    for step in (0.5, 0.1):
        centre = best_angle
        for angle in np.arange(
            centre - (MAX_SKEW if step == 0.5 else 0.5),
            centre + 1e-9 + (MAX_SKEW if step == 0.5 else 0.5),
            step,
        ):
            turn = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
            rows = cv2.warpAffine(ink, turn, (w, h)).sum(axis=1)
            score = float(np.var(rows))
            if score > best:
                best, best_angle = score, float(angle)
    return best_angle


def _black_and_white(image: np.ndarray) -> bool:
    grey = _grey(image)
    return float(np.mean((grey < 40) | (grey > 215))) > 0.97


def _even_lighting(image: np.ndarray) -> np.ndarray:
    grey = _grey(image).astype(np.float32)
    size = max(31, (min(grey.shape) // 20) | 1)
    paper = cv2.morphologyEx(grey, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    paper = cv2.GaussianBlur(paper, (size, size), 0)
    even = np.clip(grey / np.maximum(paper, 1.0) * 255.0, 0, 255).astype(np.uint8)
    return cv2.cvtColor(even, cv2.COLOR_GRAY2RGB)
