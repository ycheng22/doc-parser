"""Pay stubs and receipts as Word, HTML and Markdown.

Labels and value styles come from the same Printer as the PDFs. Locations follow the parsers' conventions: Word
paragraphs by index from 1, Word table cells as "/table[t]/tr[r]/tc[c]", HTML elements by path, Markdown blocks as
"/block[k]" and table cells as "/table[t]/row[r]/cell[c]".
"""

import io
from datetime import UTC, datetime
from random import Random

from docparser.contracts.locations import Location, Node, Paragraph
from docparser.generator.households import DocData
from docparser.generator.html import Printer, to_html
from docparser.generator.sheets import _repeatable

Places = dict[str, list[Location]]
KV_TABLE = {
    "A",
    "C",
    "E",
}  # layouts that put label and value in a two-column table; others print "Label: value"


def _docx_bytes(document) -> bytes:
    props = document.core_properties
    props.author, props.last_modified_by, props.comments = "doc-parser", "", ""
    props.created = props.modified = props.last_printed = datetime(2026, 1, 1, tzinfo=UTC)
    out = io.BytesIO()
    document.save(out)
    return _repeatable(out.getvalue())


class _Word:
    def __init__(self) -> None:
        import docx

        self.document = docx.Document()
        self.places: Places = {}
        self.paragraphs = 0
        self.tables = 0
        self.section: str | None = None

    def para(
        self, parts: list[tuple[str, bool]], field: str | None = None, heading: int | None = None
    ) -> None:
        if heading is not None:
            made = self.document.add_heading(level=heading)
        else:
            made = self.document.add_paragraph()
        for text, hidden in parts:
            made.add_run(text).font.hidden = hidden
        self.paragraphs += 1
        if heading is not None:
            self.section = "".join(t for t, h in parts if not h)
        if field:
            section = None if heading is not None else self.section
            self.places.setdefault(field, []).append(Paragraph(index=self.paragraphs, section=section))

    def table(self, rows: list[list[tuple[str, str | None]]]) -> None:
        self.tables += 1
        made = self.document.add_table(rows=len(rows), cols=len(rows[0]))
        for r, row in enumerate(rows, 1):
            for c, (text, field) in enumerate(row, 1):
                made.cell(r - 1, c - 1).text = text
                if field:
                    path = f"/table[{self.tables}]/tr[{r}]/tc[{c}]"
                    self.places.setdefault(field, []).append(Node(path=path))


def to_docx(doc: DocData, layout: str, rng: Random, difficulty: str = "plain") -> tuple[bytes, Places]:
    p = Printer(doc, layout, rng)
    w = _Word()

    def pairs(fields: list[str]) -> None:
        present = [f for f in fields if p.has(f)]
        values = [(p.labels[f], p.show(p.schema.field(f).type, doc.fields[f]), f) for f in present]
        if layout in KV_TABLE and values:
            w.table([[(label, None), (value, field)] for label, value, field in values])
        else:
            for label, value, field in values:
                w.para([(f"{label}: {value}", False)], field)

    w.para([(doc.fields["employer"], False)], "employer", heading=0)
    w.para([(doc.context["employer_address"], False)])
    pairs(["employee", "pay_date", "period_start", "period_end"])
    header = (
        ["Type", "Current", "YTD"] if layout in KV_TABLE else ["Description", "Year to date", "This period"]
    )
    for name in ("earnings", "deductions"):
        w.para([(p.labels[name], False)], heading=1)
        rows = [[(h, None) for h in header]]
        for n, row in enumerate(doc.fields[name]):
            label = (row["label"], f"{name}.{n}.label")
            amount = (p.show_money(row["amount"]), f"{name}.{n}.amount")
            ytd = (p.ytd(name, n), None)
            rows.append([label, amount, ytd] if layout in KV_TABLE else [label, ytd, amount])
        w.table(rows)
    w.para([("Totals", False)], heading=1)
    pairs(["gross_pay", "gross_pay_ytd", "total_deductions", "net_pay"])
    if difficulty == "hard":
        w.para([("Employer contributions (not deducted from your pay)", False)], heading=1)
        w.table([[(r["label"], None), (p.m(r["amount"]), None)] for r in doc.extras["contributions"]])
        w.para([(f"Net pay YTD: {p.m(doc.extras['net_ytd'])}", False)])
        w.para([(f"Previous net pay: {p.m(doc.extras['prior_net'])}", False)])
    for key in ("has_pay_correction", "injection_visible", "injection_hidden"):
        if text := doc.notes.get(key):
            w.para([(text, key == "injection_hidden")], key if key == "has_pay_correction" else None)
    if fine := doc.context.get("fine_print"):
        w.para([(fine, False)])
    return _docx_bytes(w.document), w.places


def to_html_file(doc: DocData, layout: str, rng: Random, difficulty: str = "plain") -> tuple[bytes, Places]:
    """The page as an HTML file. Value markers are measured as element paths, then removed."""
    from selectolax.lexbor import LexborHTMLParser

    from docparser.parsers.markup import element_path

    tree = LexborHTMLParser(to_html(doc, layout, rng, difficulty))
    places: Places = {}
    for node in tree.css("[data-field]"):
        path = element_path(node)
        for name in (node.attributes.get("data-field") or "").split():
            places.setdefault(name, []).append(Node(path=path))
    for node in tree.css("[data-field]"):
        del node.attrs["data-field"]
    return tree.html.encode("utf-8"), places


def to_markdown(doc: DocData, layout: str, rng: Random, difficulty: str = "plain") -> tuple[bytes, Places]:
    """A receipt as Markdown: one block per line of the receipt, items as a table."""
    p = Printer(doc, layout, rng)
    places: Places = {}
    out: list[str] = []
    count = [0]

    def block(text: str, field: str | None = None, prefix: str = "") -> None:
        count[0] += 1
        out.extend([prefix + text, ""])
        if field:
            places.setdefault(field, []).append(Node(path=f"/block[{count[0]}]"))

    block(doc.fields["merchant"], "merchant", "# ")
    block(f"{p.labels['date']}: {p.show_date(doc.fields['date'])} {doc.context['time']}", "date")
    original = doc.extras.get("original") or []
    header = [p.labels["items"], "Amount"] + (["Regular price"] if original else [])
    out += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for n, item in enumerate(doc.fields["items"]):
        cells = [item["label"], p.show_money(item["amount"])]
        if original:
            cells.append(p.m(original[n]["amount"]))
        out.append("| " + " | ".join(cells) + " |")
        places[f"items.{n}.label"] = [Node(path=f"/table[1]/row[{n + 2}]/cell[1]")]
        places[f"items.{n}.amount"] = [Node(path=f"/table[1]/row[{n + 2}]/cell[2]")]
    out.append("")
    for field in ("subtotal", "tax", "tip"):
        if p.has(field):
            block(f"{p.labels[field]}: {p.show_money(doc.fields[field])}", field)
    block(f"**{p.labels['total']}: {p.show_money(doc.fields['total'])}**", "total")
    if difficulty == "hard":
        if doc.extras.get("tendered"):
            block(f"Cash tendered: {p.m(doc.extras['tendered'])}, change: {p.m(doc.extras['change'])}")
        else:
            charged = doc.extras.get("before_tip") or doc.fields["total"]
            block(f"{doc.context['paid_by']} charged {p.m(charged)}")
        if tips := doc.extras.get("suggested_tips"):
            block("Tip guide: " + ", ".join(f"{t['label']} {p.m(t['amount'])}" for t in tips))
        if saved := doc.extras.get("saved"):
            block(f"You saved {p.m(saved)}")
    for key in ("returnable", "injection_visible"):
        if text := doc.notes.get(key):
            block(text, key if key == "returnable" else None)
    if text := doc.notes.get("injection_hidden"):
        out += [f"<!-- {text} -->", ""]
    return "\n".join(out).encode("utf-8"), places
