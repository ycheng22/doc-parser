"""Turn true values into HTML. Every printed value carries data-field, so its box can be measured."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from random import Random

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from docparser.contracts.values import FieldType
from docparser.generator.handwriting import WRITTEN, font_face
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
        if field_type is FieldType.percent:
            return f"{value}%"
        return self.show_date(value) if field_type is FieldType.date else value

    def has(self, field: str) -> bool:
        return self.doc.fields[field] is not None

    def v(self, field: str) -> Markup:
        """The value alone; empty when the document does not contain it."""
        value = self.doc.fields[field]
        if value is None:
            return Markup("")
        text = self.show(self.schema.field(field).type, value)
        if field in WRITTEN and "pen" in self.doc.context:
            return Markup('<span class="pen" data-field="{}">{}</span>').format(field, text)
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

    def others(self) -> Markup:
        """Notes that answer nothing and are not injections, such as an offer or a payment option, as paragraphs."""
        skip = {f.name for f in self.schema.fields if f.type is FieldType.yes_no}
        skip |= {"injection_visible", "injection_hidden"}
        return Markup("").join(
            Markup('<p class="note">{}</p>').format(text)
            for key, text in self.doc.notes.items()
            if key not in skip
        )

    def clauses(self, page: int) -> Markup:
        """A policy page's clauses in reading order (notes named p<page>_<n>); the clause that answers a yes/no field
        is printed on the page named by context["<field>_page"] and carries its marker."""
        answers = {f.name for f in self.schema.fields if f.type is FieldType.yes_no}
        out = []
        for key, text in self.doc.notes.items():
            numbered = re.fullmatch(r"p(\d+)_\d+", key)
            if key in answers:
                where = int(self.doc.context.get(f"{key}_page") or self.doc.context["flood_page"])
            elif numbered:
                where = int(numbered.group(1))
            else:
                continue
            if where != page:
                continue
            heading, _, body = text.partition(". ")
            inner = Markup("<b>{}.</b> {}").format(heading, body)
            if key in answers:
                inner = Markup('<span data-field="{}">{}</span>').format(key, inner)
            out.append(Markup('<p class="clause">{}</p>').format(inner))
        return Markup("").join(out)

    def c(self, key: str) -> str:
        return self.doc.context[key]

    def pen_css(self) -> Markup:
        """Style for handwritten values; empty when nothing is handwritten."""
        if "pen" not in self.doc.context:
            return Markup("")
        c = self.doc.context
        return Markup(
            "{} .pen {{ font-family: 'Pen'; font-size: 1.4em; color: {}; display: inline-block; "
            "transform: rotate({}deg); line-height: 1; }}"
        ).format(Markup(font_face(c["pen"])), c["ink"], c["tilt"])

    # Used by hard layouts only.

    def charged(self) -> Markup:
        """The amount on the card slip: the total, or the amount before a handwritten tip."""
        return Markup(self.m(self.x("before_tip"))) if "pen" in self.doc.context else self.v("total")

    def x(self, key: str, default: object = None) -> object:
        """A distracting value; never part of the answer key."""
        return self.doc.extras.get(key, default)

    def m(self, value: str | None) -> str:
        """Money that answers nothing, in this document's style."""
        return "" if value is None else self.show_money(value)

    def split(self, table: str, pages: int, first: int, rows: list[int] | None = None) -> list[list[int]]:
        """Rows over `pages` pages, `first` of them on page one."""
        rows = self.rows(table) if rows is None else rows
        first = min(first, len(rows))
        per = -(-(len(rows) - first) // max(pages - 1, 1))
        rest = rows[first:]
        return [rows[:first]] + [rest[i : i + per] for i in range(0, len(rest), per)]

    def spread(self, table: str, first: int, rows: list[int] | None = None) -> list[list[int]]:
        """A long table over 4 to 6 pages."""
        pages = min(6, max(4, -(-len(self.rows(table)) // 28)))
        return self.split(table, pages, first, rows)

    def money_in_first(self) -> list[int]:
        """Transaction rows with money in first, then money out, each in date order."""
        rows = self.rows("transactions")
        return [n for n in rows if not self.is_out(n)] + [n for n in rows if self.is_out(n)]

    def by_date(self, rows: list[int]) -> list[tuple[Markup, list[int]]]:
        """Rows grouped by date; the date is printed once and answers every row in its group."""
        groups: list[tuple[str, list[int]]] = []
        for n in rows:
            day = self.doc.fields["transactions"][n]["date"]
            if groups and groups[-1][0] == day:
                groups[-1][1].append(n)
            else:
                groups.append((day, [n]))
        return [
            (
                Markup('<span data-field="{}">{}</span>').format(
                    " ".join(f"transactions.{n}.date" for n in members), self.show_date(day)
                ),
                members,
            )
            for day, members in groups
        ]

    def daily_totals(self, rows: list[int]) -> dict[int, str]:
        """For the last row of each date: the day's net change, printed as a distractor."""
        found: dict[int, str] = {}
        for _, members in self.by_date(rows):
            amounts = [Decimal(self.doc.fields["transactions"][n]["amount"]) for n in members]
            found[members[-1]] = self.show_money(f"{sum(amounts, Decimal(0)):.2f}")
        return found

    def balance(self, n: int) -> str:
        """Running balance after row n, from the true opening balance."""
        rows = self.doc.fields["transactions"][: n + 1]
        running = Decimal(self.doc.context["opening"]) + sum((Decimal(t["amount"]) for t in rows), Decimal(0))
        return self.show_money(f"{running:.2f}")


def to_html(doc: DocData, layout: str, rng: Random, difficulty: str = "plain") -> str:
    printer = Printer(doc, layout, rng)
    folder = doc.document_type if difficulty == "plain" else f"{doc.document_type}/{difficulty}"
    return _env.get_template(f"{folder}/{layout}.html").render(p=printer, f=doc.fields, rng=rng)
