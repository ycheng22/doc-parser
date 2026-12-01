"""Where something is inside a source file."""

from typing import Annotated, Literal

from pydantic import Field

from docparser.contracts.base import Model


class PageBox(Model):
    """Box on a page. Pages count from 1; coordinates are 0..1 of the page, origin top-left."""

    kind: Literal["page_box"] = "page_box"
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class Cell(Model):
    kind: Literal["cell"] = "cell"
    sheet: str
    address: str


class CsvCell(Model):
    """Row and column count from 1; the header row counts."""

    kind: Literal["csv_cell"] = "csv_cell"
    row: int
    column: int


class Paragraph(Model):
    kind: Literal["paragraph"] = "paragraph"
    index: int
    section: str | None = None


class Node(Model):
    """JSON pointer, XPath or CSS path."""

    kind: Literal["node"] = "node"
    path: str


Location = Annotated[PageBox | Cell | CsvCell | Paragraph | Node, Field(discriminator="kind")]
