"""Handwritten tip and total on hard restaurant receipts.

The fonts imitate handwriting; they are not real handwriting, and results must say so.
"""

import base64
from decimal import Decimal
from functools import cache
from pathlib import Path
from random import Random

from docparser.generator.households import DocData

FONTS = Path(__file__).parent / "fonts"
PENS = ["Caveat", "GochiHand", "ReenieBeanie"]  # each with its SIL Open Font License beside it
INKS = ["#1b2a86", "#151515", "#24408f"]
WRITTEN = ("tip", "total")


def pen_marks(doc: DocData, rng: Random) -> DocData:
    """A restaurant receipt with a tip gets its tip and total written by hand; the card slip prints the amount
    before tip. Truth is what is written."""
    if doc.document_type != "receipt" or doc.fields["tip"] is None:
        return doc
    changed = doc.model_copy(deep=True)
    changed.context.update(pen=rng.choice(PENS), ink=rng.choice(INKS), tilt=f"{rng.uniform(-5, 5):.1f}")
    before_tip = Decimal(doc.fields["total"]) - Decimal(doc.fields["tip"])
    changed.extras["before_tip"] = f"{before_tip:.2f}"
    return changed


@cache
def font_face(pen: str) -> str:
    data = base64.b64encode((FONTS / f"{pen}.ttf").read_bytes()).decode("ascii")
    return f"@font-face {{ font-family: 'Pen'; src: url(data:font/ttf;base64,{data}); }}"
