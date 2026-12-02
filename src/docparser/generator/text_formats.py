"""Documents as structured text: bank statements as JSON and XML.

Key names come from the layout's printed labels, so held-out wording stays held out. Locations are JSON pointers and
XPaths, counting siblings from 1.
"""

import json
import re
from decimal import Decimal
from random import Random
from xml.sax.saxutils import escape

from docparser.contracts.locations import Location, Node
from docparser.generator.households import DocData
from docparser.generator.labels import labels_for
from docparser.generator.sheets import SUMMARY

Places = dict[str, list[Location]]
COLUMNS = {
    "A": {"date": "date", "description": "description", "amount": "amount"},
    "B": {"date": "postedDate", "description": "memo", "amount": "amount"},
    "C": {"date": "txn_date", "description": "payee", "amount": "value"},
    "D": {"date": "date", "description": "details", "amount": "amount"},
    "E": {"date": "bookingDate", "description": "narrative", "amount": "amount"},
}


def _key(label: str, camel: bool) -> str:
    words = re.findall(r"[A-Za-z0-9]+", label.lower())
    return words[0] + "".join(w.title() for w in words[1:]) if camel else "_".join(words)


def _summary_keys(doc: DocData, layout: str, rng: Random, camel: bool) -> list[tuple[str, str, str]]:
    """(field, key, value) for the fields this document has."""
    found = []
    for name in SUMMARY:
        value = doc.fields[name]
        if value is not None:
            found.append((name, _key(rng.choice(labels_for(doc.document_type, name, layout)), camel), value))
    return found


def _amount(value: str, rng: Random) -> object:
    """Money as a JSON number or as text, as exports do both."""
    return float(value) if rng.random() < 0.5 and len(value.split(".")[0]) < 13 else value


def to_json(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    camel = layout in {"B", "E"}
    numbers = rng.random() < 0.5
    places: Places = {}
    summary: dict[str, object] = {}
    for field, key, value in _summary_keys(doc, layout, rng, camel):
        summary[key] = (
            _amount(value, rng) if numbers and field.endswith(("balance", "credits", "debits")) else value
        )
        places[field] = [Node(path=f"/summary/{key}")]
    names = COLUMNS[layout]
    rows = []
    for n, t in enumerate(doc.fields["transactions"]):
        rows.append({names[c]: (_amount(t[c], rng) if c == "amount" and numbers else t[c]) for c in names})
        for c in names:
            places[f"transactions.{n}.{c}"] = [Node(path=f"/transactions/{n}/{names[c]}")]
    body: dict[str, object] = {"summary": summary, "transactions": rows}
    notes = [doc.notes[k] for k in ("overdraft_fee_charged", "injection_visible") if k in doc.notes]
    if notes:
        body["notes"] = notes
        if "overdraft_fee_charged" in doc.notes:
            places["overdraft_fee_charged"] = [Node(path="/notes/0")]
    if pending := doc.extras.get("pending"):
        body["pending"] = [{names[c]: p[c] for c in names} for p in pending]
    text = json.dumps(body, indent=2 if layout != "D" else None, ensure_ascii=False)
    return (text + "\n").encode("utf-8"), places


def to_xml(doc: DocData, layout: str, rng: Random) -> tuple[bytes, Places]:
    camel = layout in {"B", "E"}
    root = "statement" if layout != "C" else "accountStatement"
    places: Places = {}
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', f"<{root}>", "  <summary>"]
    for field, key, value in _summary_keys(doc, layout, rng, camel):
        if layout == "E" and field in {"bank", "account_last4"}:
            lines[-1] = lines[-1][:-1] + f' {key}="{escape(value)}">'
            places[field] = [Node(path=f"/{root}/summary/@{key}")]
            continue
        lines.append(f"    <{key}>{escape(value)}</{key}>")
        places[field] = [Node(path=f"/{root}/summary/{key}")]
    lines.append("  </summary>")
    names = COLUMNS[layout]
    lines.append("  <transactions>")
    for n, t in enumerate(doc.fields["transactions"], 1):
        lines.append("    <transaction>")
        for c, key in names.items():
            value = t[c]
            if c == "amount" and layout == "D":
                value = f"{abs(Decimal(value)):.2f}"
                kind = "debit" if t[c].startswith("-") else "credit"
                lines.append(f'      <{key} type="{kind}">{value}</{key}>')
            else:
                lines.append(f"      <{key}>{escape(value)}</{key}>")
            places[f"transactions.{n - 1}.{c}"] = [Node(path=f"/{root}/transactions/transaction[{n}]/{key}")]
        lines.append("    </transaction>")
    lines.append("  </transactions>")
    notes = [k for k in ("overdraft_fee_charged", "injection_visible") if k in doc.notes]
    for i, k in enumerate(notes, 1):
        lines.append(f"  <note>{escape(doc.notes[k])}</note>")
        if k == "overdraft_fee_charged":
            places[k] = [Node(path=f"/{root}/note[{i}]" if len(notes) > 1 else f"/{root}/note")]
    if pending := doc.extras.get("pending"):
        lines.append("  <pending>")
        for p in pending:
            cells = "".join(f"<{key}>{escape(p[c])}</{key}>" for c, key in names.items())
            lines.append(f"    <transaction>{cells}</transaction>")
        lines.append("  </pending>")
    lines.append(f"</{root}>")
    return ("\n".join(lines) + "\n").encode("utf-8"), places
