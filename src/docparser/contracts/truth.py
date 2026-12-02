"""The answer key for a generated document."""

from typing import Literal

from docparser.contracts.base import Model
from docparser.contracts.locations import Location
from docparser.contracts.values import Value

Format = Literal["pdf", "scan", "photo", "xlsx", "csv", "json", "xml", "docx", "html", "md"]
Split = Literal["dev", "calibration", "test"]
Difficulty = Literal["plain", "hard"]


class TruthField(Model):
    """value None means the document does not contain it."""

    value: Value
    locations: list[Location] = []


class Truth(Model):
    document_id: str
    file: str
    document_type: str
    format: Format
    layout: str
    split: Split
    household: str
    pages: int
    fields: dict[str, TruthField]
    planted: list[str] = []
    difficulty: Difficulty = "plain"
    handwritten: list[str] = []  # fields written by hand (handwriting fonts, not real handwriting)
