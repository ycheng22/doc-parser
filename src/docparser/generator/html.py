"""Turn true values into HTML. Every printed value carries data-field, so its box can be measured."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from random import Random

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from docparser.contracts.values import FieldType
from docparser.generator.households import DocData, us_date
from docparser.generator.labels import SCHEMAS, labels_for
from docparser.registry.loader import load_registry

LAYOUTS = ["A", "B", "C", "D", "E"]
ROWS_PER_PAGE = 24
FONTS = [
    "Arial, sans-serif",
    "Georgia, serif",
    "Verdana, sans-serif",
    "'Times New Roman', serif",
    "'Trebuchet MS', sans-serif",
    "Calibri, sans-serif",
]
ACCENTS = ["#1f3a5f", "#5b2333", "#22543d", "#444444", "#6b4226"]
_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "layouts"), undefined=StrictUndefined, autoescape=True
)

_DATE_FORMATS = [
    us_date,
    lambda d: f"{d.month}/{d.day}/{d.year % 100:02}",
    lambda d: f"{d:%b} {d.day}, {d.year}",
    lambda d: f"{d:%B} {d.day}, {d.year}",
    lambda d: f"{d.day} {d:%b} {d.year}",
    lambda d: d.isoformat(),
]
_NEGATIVES = ["-{}", "({})", "{}-"]


class Printer:
    """Formats one document's values in one randomly chosen style."""

    def __init__(self, doc: DocData, layout: str, rng: Random):
        self.doc = doc
        self.schema = load_registry(SCHEMAS)[f"{doc.document_type}.v1"]
        self.labels = {
            f.name: rng.choice(labels_for(doc.document_type, f.name, layout))
            for f in self.schema.fields
            if f.labels
        }
        self.date_format = rng.choice(_DATE_FORMATS)
        self.short_dates = rng.random() < 0.5
        self.symbol = rng.choice(["$", ""])
        self.commas = rng.random() < 0.8
        self.negative = rng.choice(_NEGATIVES)
        self.font, self.accent = rng.choice(FONTS), rng.choice(ACCENTS)
        self.size = rng.choice([12, 13, 14])

    def show_money(self, value: str, *, absolute: bool = False) -> str:
        amount = Decimal(value)
        text = f"{self.symbol}{abs(amount):{',' if self.commas else ''}.2f}"
        return self.negative.format(text) if amount < 0 and not absolute else text

    def show_date(self, value: str) -> str:
        return self.date_format(date.fromisoformat(value))

    def show(self, field_type: FieldType, value: str) -> str:
        if field_type is FieldType.money:
            return self.show_money(value)
        return self.show_date(value) if field_type is FieldType.date else value

    def has(self, field: str) -> bool:
        return self.doc.fields[field] is not None

    def v(self, field: str) -> Markup:
        """The value alone; empty when the document does not contain it."""
        value = self.doc.fields[field]
        if value is None:
            return Markup("")
        text = self.show(self.schema.field(field).type, value)
        return Markup('<span data-field="{}">{}</span>').format(field, text)

    def kv(self, field: str, tag: str = "div") -> Markup:
        """Label and value; nothing at all when absent."""
        if not self.has(field):
            return Markup("")
        return Markup('<{0} class="kv"><span class="k">{1}</span> {2}</{0}>').format(
            Markup(tag), self.labels[field], self.v(field)
        )

    def rows(self, table: str) -> list[int]:
        return list(range(len(self.doc.fields[table])))

    def pages(self, table: str, first: int = ROWS_PER_PAGE) -> list[list[int]]:
        rows = self.rows(table)
        chunks = [rows[:first]]
        rest = rows[first:]
        return chunks + [rest[i : i + 34] for i in range(0, len(rest), 34)]

    def cell(self, table: str, n: int, column: str, *, absolute: bool = False) -> Markup:
        value = self.doc.fields[table][n][column]
        spec = next(c for c in self.schema.field(table).columns if c.name == column)
        if spec.type is FieldType.money:
            text = self.show_money(value, absolute=absolute)
        elif spec.type is FieldType.date and self.short_dates:
            d = date.fromisoformat(value)
            text = f"{d.month:02}/{d.day:02}"
        else:
            text = self.show(spec.type, value)
        return Markup('<span data-field="{}.{}.{}">{}</span>').format(table, n, column, text)

    def is_out(self, n: int) -> bool:
        return self.doc.fields["transactions"][n]["amount"].startswith("-")

    def ytd(self, table: str, n: int) -> str:
        """A distractor column: a plausible year-to-date figure that is never asked for."""
        return self.show_money(f"{Decimal(self.doc.fields[table][n]['amount']) * (3 + n):.2f}")

    def note(self, field: str) -> Markup:
        text = self.doc.notes.get(field)
        return (
            Markup('<p class="note"><span data-field="{}">{}</span></p>').format(field, text)
            if text
            else Markup("")
        )

    def injection(self) -> Markup:
        parts = []
        if text := self.doc.notes.get("injection_visible"):
            parts.append(Markup('<p class="note">{}</p>').format(text))
        if text := self.doc.notes.get("injection_hidden"):
            parts.append(Markup('<p style="color:#fff;font-size:5px;margin:0">{}</p>').format(text))
        return Markup("").join(parts)

    def c(self, key: str) -> str:
        return self.doc.context[key]


def to_html(doc: DocData, layout: str, rng: Random) -> str:
    printer = Printer(doc, layout, rng)
    return _env.get_template(f"{doc.document_type}/{layout}.html").render(p=printer, f=doc.fields)
