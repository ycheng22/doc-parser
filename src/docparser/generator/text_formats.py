"""Documents as structured text: bank statements and transaction exports as JSON and XML.

A summary of the scalar fields, the schema's one table as rows, and the yes/no answers and visible injections as
notes. Key names come from the layout's printed labels, so held-out wording stays held out. Locations are JSON
pointers and XPaths, counting siblings from 1.
"""

import json
import re
from decimal import Decimal
from random import Random
from xml.sax.saxutils import escape

from docparser.contracts.locations import Location, Node
from docparser.contracts.values import FieldType
from docparser.generator.households import DocData
from docparser.generator.labels import labels_for, schema, table_field
from docparser.generator.sheets import note_keys, summary_fields

Places = dict[str, list[Location]]
COLUMNS = {
    "A": {"date": "date", "description": "description", "amount": "amount"},
    "B": {"date": "postedDate", "description": "memo", "amount": "amount"},
    "C": {"date": "txn_date", "description": "payee", "amount": "value"},
    "D": {"date": "date", "description": "details", "amount": "amount"},
    "E": {"date": "bookingDate", "description": "narrative", "amount": "amount"},
}
# XML root element: (usual, layout C). Types not listed use ("statement", "accountStatement").
ROOTS = {"transaction_export": ("export", "transactionExport")}


def _key(label: str, camel: bool) -> str:
    words = re.findall(r"[A-Za-z0-9]+", label.lower())
    return words[0] + "".join(w.title() for w in words[1:]) if camel else "_".join(words)


def _summary_keys(doc: DocData, layout: str, rng: Random, camel: bool) -> list[tuple[str, str, str]]:
    """(field, key, value) for the fields this document has."""
    found = []
    for name in summary_fields(doc.document_type):
        value = doc.fields[name]
        if value is not None:
            found.append((name, _key(rng.choice(labels_for(doc.document_type, name, layout)), camel), value))
    return found


def _is_money(doc: DocData, field: str) -> bool:
    return schema(doc.document_type).field(field).type is FieldType.money


def _columns(doc: DocData, layout: str) -> tuple[str, dict[str, str]]:
    """The table's field name, and the key for each of its columns."""
    table = table_field(doc.document_type)
    names = [c.name for c in schema(doc.document_type).field(table).columns]
    return table, {c: COLUMNS[layout].get(c, c) for c in names}


def _notes(doc: DocData) -> tuple[list[str], list[str]]:
    """(printed note keys in order, the ones that answer a field)."""
    keys = note_keys(doc.document_type)
    return [k for k in keys[:-1] if k in doc.notes], keys[:-2]


def _amount(value: str, rng: Random) -> object:
    """Money as a JSON number or as text, as exports do both."""
    return float(value) if rng.random() < 0.5 and len(value.split(".")[0]) < 13 else value


def to_json(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    camel = layout in {"B", "E"}
    numbers = rng.random() < 0.5
    places: Places = {}
    summary: dict[str, object] = {}
    for field, key, value in _summary_keys(doc, layout, rng, camel):
        summary[key] = _amount(value, rng) if numbers and _is_money(doc, field) else value
        places[field] = [Node(path=f"/summary/{key}")]
    table, names = _columns(doc, layout)
    money = {c.name for c in schema(doc.document_type).field(table).columns if c.type is FieldType.money}
    rows = []
    for n, t in enumerate(doc.fields[table]):
        rows.append({names[c]: (_amount(t[c], rng) if c in money and numbers else t[c]) for c in names})
        for c in names:
            places[f"{table}.{n}.{c}"] = [Node(path=f"/{table}/{n}/{names[c]}")]
    body: dict[str, object] = {"summary": summary, table: rows}
    printed, answers = _notes(doc)
    if printed:
        body["notes"] = [doc.notes[k] for k in printed]
        for i, k in enumerate(printed):
            if k in answers:
                places[k] = [Node(path=f"/notes/{i}")]
    if pending := doc.extras.get("pending"):
        body["pending"] = [{names[c]: p[c] for c in names} for p in pending]
    text = json.dumps(body, indent=2 if layout != "D" else None, ensure_ascii=False)
    return (text + "\n").encode("utf-8"), places


def to_xml(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    camel = layout in {"B", "E"}
    usual, other = ROOTS.get(doc.document_type, ("statement", "accountStatement"))
    root = usual if layout != "C" else other
    places: Places = {}
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', f"<{root}>", "  <summary>"]
    for field, key, value in _summary_keys(doc, layout, rng, camel):
        if layout == "E" and schema(doc.document_type).field(field).type is FieldType.text:
            lines[-1] = lines[-1][:-1] + f' {key}="{escape(value)}">'
            places[field] = [Node(path=f"/{root}/summary/@{key}")]
            continue
        lines.append(f"    <{key}>{escape(value)}</{key}>")
        places[field] = [Node(path=f"/{root}/summary/{key}")]
    lines.append("  </summary>")
    table, names = _columns(doc, layout)
    lines.append(f"  <{table}>")
    for n, t in enumerate(doc.fields[table], 1):
        lines.append("    <transaction>")
        for c, key in names.items():
            value = t[c]
            if c == "amount" and layout == "D":
                value = f"{abs(Decimal(value)):.2f}"
                kind = "debit" if t[c].startswith("-") else "credit"
                lines.append(f'      <{key} type="{kind}">{value}</{key}>')
            else:
                lines.append(f"      <{key}>{escape(value)}</{key}>")
            places[f"{table}.{n - 1}.{c}"] = [Node(path=f"/{root}/{table}/transaction[{n}]/{key}")]
        lines.append("    </transaction>")
    lines.append(f"  </{table}>")
    notes, answers = _notes(doc)
    for i, k in enumerate(notes, 1):
        lines.append(f"  <note>{escape(doc.notes[k])}</note>")
        if k in answers:
            places[k] = [Node(path=f"/{root}/note[{i}]" if len(notes) > 1 else f"/{root}/note")]
    if pending := doc.extras.get("pending"):
        lines.append("  <pending>")
        for p in pending:
            cells = "".join(f"<{key}>{escape(p[c])}</{key}>" for c, key in names.items())
            lines.append(f"    <transaction>{cells}</transaction>")
        lines.append("  </pending>")
    lines.append(f"</{root}>")
    return ("\n".join(lines) + "\n").encode("utf-8"), places
