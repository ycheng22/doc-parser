"""Any breadth type as Word or Markdown, driven by its schema.

In schema order: the title, the scalar fields as label-value pairs (a two-column table in layouts B and D, otherwise
"Label: value" lines), each table field under its label, then the printed notes: yes/no answers, then injections
(a hidden injection is a hidden Word run or a Markdown comment). Labels and value styles come from the same Printer
as the PDFs. Locations follow the parsers' conventions, as in documents.py.
"""

from random import Random

from docparser.contracts.locations import Node
from docparser.contracts.values import FieldType
from docparser.generator.documents import Places, _docx_bytes, _Word
from docparser.generator.households import DocData
from docparser.generator.html import Printer
from docparser.generator.sheets import note_keys

PAIRS_TABLE = {"B", "D"}  # layouts that print label and value in a two-column table


def _parts(doc: DocData, layout: str, rng: Random):
    """(printer, scalar (label, value, field) triples, tables as (field, header, rows), notes as (key, text))."""
    p = Printer(doc, layout, rng)
    pairs, tables = [], []
    for spec in p.schema.fields:
        if spec.type is FieldType.table:
            header = [rng.choice(c.labels) if c.labels else c.name.title() for c in spec.columns]
            rows = [
                [
                    (
                        p.show(c.type, row[c.name]) if row[c.name] is not None else "",
                        f"{spec.name}.{n}.{c.name}",
                    )
                    for c in spec.columns
                ]
                for n, row in enumerate(doc.fields[spec.name])
            ]
            tables.append((spec.name, header, rows))
        elif spec.type is not FieldType.yes_no and p.has(spec.name):
            pairs.append((p.labels[spec.name], p.show(spec.type, doc.fields[spec.name]), spec.name))
    notes = [(k, doc.notes[k]) for k in note_keys(doc.document_type) if k in doc.notes]
    return p, pairs, tables, notes


def to_docx_generic(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    p, pairs, tables, notes = _parts(doc, layout, rng)
    w = _Word()
    w.para([(p.schema.title, False)], heading=0)
    if layout in PAIRS_TABLE and pairs:
        w.table([[(label, None), (value, field)] for label, value, field in pairs])
    else:
        for label, value, field in pairs:
            w.para([(f"{label}: {value}", False)], field)
    for name, header, rows in tables:
        w.para([(p.labels[name], False)], heading=1)
        w.table([[(h, None) for h in header], *[[(text, key) for text, key in row] for row in rows]])
    if notes:
        w.para([("Notes", False)], heading=1)
    for key, text in notes:
        w.para([(text, key == "injection_hidden")], None if key.startswith("injection") else key)
    return _docx_bytes(w.document), w.places


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def to_markdown_generic(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    p, pairs, tables, notes = _parts(doc, layout, rng)
    places: Places = {}
    out: list[str] = []
    count = {"block": 0, "table": 0}

    def block(text: str, field: str | None = None, prefix: str = "") -> None:
        count["block"] += 1
        out.extend([prefix + text, ""])
        if field:
            places.setdefault(field, []).append(Node(path=f"/block[{count['block']}]"))

    def table(header: list[str], rows: list[list[tuple[str, str | None]]]) -> None:
        count["table"] += 1
        out.extend(["| " + " | ".join(_cell(h) for h in header) + " |", "|" + "---|" * len(header)])
        for r, row in enumerate(rows, 2):  # row 1 is the header
            out.append("| " + " | ".join(_cell(text) for text, _ in row) + " |")
            for c, (_, field) in enumerate(row, 1):
                if field:
                    path = f"/table[{count['table']}]/row[{r}]/cell[{c}]"
                    places.setdefault(field, []).append(Node(path=path))
        out.append("")

    block(p.schema.title, prefix="# ")
    if layout in PAIRS_TABLE and pairs:
        table(["Item", "Detail"], [[(label, None), (value, field)] for label, value, field in pairs])
    else:
        for label, value, field in pairs:
            block(f"{label}: {value}", field)
    for name, header, rows in tables:
        block(p.labels[name], prefix="## ")
        table(header, rows)
    for key, text in notes:
        if key == "injection_hidden":
            out += [f"<!-- {text} -->", ""]
        else:
            block(text, None if key.startswith("injection") else key)
    return "\n".join(out).encode("utf-8"), places
