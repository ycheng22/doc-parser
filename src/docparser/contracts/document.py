"""The canonical document every parser produces."""

from enum import StrEnum

from docparser.contracts.base import Model
from docparser.contracts.locations import Location


class Origin(StrEnum):
    native = "native"
    ocr = "ocr"


class BlockKind(StrEnum):
    word = "word"
    line = "line"
    paragraph = "paragraph"
    heading = "heading"
    cell = "cell"
    key_value = "key_value"
    image_region = "image_region"


class Block(Model):
    id: str
    kind: BlockKind
    text: str
    value: str | None = None
    location: Location
    origin: Origin
    ocr_score: float | None = None
    hidden: bool = False  # a person viewing the file would not see it; never used as a value
    prev_id: str | None = None
    next_id: str | None = None


class Table(Model):
    """Header and rows hold block IDs; None is an empty cell."""

    id: str
    location: Location | None = None
    header: list[str]
    rows: list[list[str | None]]


class CanonicalDocument(Model):
    document_id: str  # SHA-256 of the file
    source_name: str
    media_type: str
    pages: int
    blocks: list[Block]
    tables: list[Table] = []
    warnings: list[str] = []
    parser_versions: dict[str, str] = {}
