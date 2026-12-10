"""JSON and XML: one block per leaf, located by JSON pointer or XPath; repeated records become a table. An XML
record's attributes, and those of its leaf children, are columns of that table too ('@type', 'amount/@type').

Numbers keep the text they were written with. XML is read through defusedxml, so a document type declaration or
entity is refused rather than expanded or fetched.
"""

import json
from collections import Counter
from importlib.metadata import version
from xml.etree.ElementTree import Element, ParseError

import defusedxml.ElementTree as safe_xml
from defusedxml import DefusedXmlException

from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin, Table
from docparser.contracts.locations import Node
from docparser.intake.inspect import Inspected, Reason, Rejected, decode_text


class _Builder:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self.tables: list[Table] = []

    def leaf(self, path: str, text: str) -> str:
        block = Block(
            id=path, kind=BlockKind.key_value, text=text, location=Node(path=path), origin=Origin.native
        )
        self.blocks.append(block)
        return block.id

    def table(self, path: str, keys: list[str], rows: list[list[str | None]]) -> None:
        header = []
        for key in keys:
            block = Block(
                id=f"{path}/*/{key}",
                kind=BlockKind.heading,
                text=key,
                location=Node(path=f"{path}/*/{key}"),
                origin=Origin.native,
            )
            self.blocks.append(block)
            header.append(block.id)
        self.tables.append(Table(id=f"table:{path}", location=Node(path=path), header=header, rows=rows))

    def document(self, inspected: Inspected, parser: str) -> CanonicalDocument:
        return CanonicalDocument(
            document_id=inspected.document_id,
            source_name=inspected.path.name,
            media_type=inspected.media_type,
            pages=1,
            blocks=self.blocks,
            tables=self.tables,
            parser_versions={parser: version(parser) if parser != "json" else "stdlib"},
        )


def _text(inspected: Inspected) -> str:
    text = decode_text(inspected.path.read_bytes())
    if text is None:
        raise Rejected(Reason.corrupt, "the file is not readable text")
    return text


def _pointer(path: str, key: str | int) -> str:
    return f"{path}/{str(key).replace('~', '~0').replace('/', '~1')}"


def parse_json(inspected: Inspected) -> CanonicalDocument:
    try:
        data = json.loads(_text(inspected), parse_float=str, parse_int=str)
    except (ValueError, RecursionError) as error:
        raise Rejected(Reason.corrupt, "the JSON is not valid") from error
    built = _Builder()

    def walk(value: object, path: str) -> str | None:
        if isinstance(value, dict):
            for key, inner in value.items():
                walk(inner, _pointer(path, key))
            return None
        if isinstance(value, list):
            ids = [walk(inner, _pointer(path, n)) for n, inner in enumerate(value)]
            records = [v for v in value if isinstance(v, dict)]
            if len(records) >= 2 and len(records) == len(value):
                keys = list(dict.fromkeys(k for record in records for k in record))
                rows = [
                    [
                        _pointer(_pointer(path, n), k) if k in record and _is_leaf(record[k]) else None
                        for k in keys
                    ]
                    for n, record in enumerate(records)
                ]
                built.table(path, keys, rows)
            return ids[0] if ids else None
        if value is None:
            return None
        text = ("true" if value else "false") if isinstance(value, bool) else str(value)
        return built.leaf(path, text) if text.strip() else None

    walk(data, "")
    return built.document(inspected, "json")


def _is_leaf(value: object) -> bool:
    return value is not None and not isinstance(value, dict | list) and str(value).strip() != ""


def _attributes(record: Element) -> list[str]:
    """A record's attributes and its leaf children's, as table keys relative to the record: '@type' on the row
    element, 'amount/@type' on its amount (a sign carried as type="debit"). Each is also a leaf block of its own."""
    keys = [f"@{name}" for name, value in record.attrib.items() if value.strip()]
    for child in record:
        if not len(child) and (child.text or "").strip():
            keys += [f"{child.tag}/@{name}" for name, value in child.attrib.items() if value.strip()]
    return keys


def parse_xml(inspected: Inspected) -> CanonicalDocument:
    try:
        root = safe_xml.fromstring(_text(inspected).encode("utf-8"))
    except DefusedXmlException as error:
        raise Rejected(
            Reason.unsafe, "the XML declares entities or a document type, which are not read"
        ) from error
    except ParseError as error:
        raise Rejected(Reason.corrupt, "the XML is not well formed") from error
    built = _Builder()

    def step(element: Element, siblings: Counter, seen: Counter) -> str:
        seen[element.tag] += 1
        return f"{element.tag}[{seen[element.tag]}]" if siblings[element.tag] > 1 else element.tag

    def walk(element: Element, path: str) -> None:
        for name, value in element.attrib.items():
            if value.strip():
                built.leaf(f"{path}/@{name}", value.strip())
        children = list(element)
        if not children:
            if element.text and element.text.strip():
                built.leaf(path, element.text.strip())
            return
        if element.text and element.text.strip():
            built.leaf(f"{path}/text()", element.text.strip())
        siblings, seen = Counter(c.tag for c in children), Counter()
        paths = [f"{path}/{step(child, siblings, seen)}" for child in children]
        for child, child_path in zip(children, paths, strict=True):
            walk(child, child_path)
        for tag, count in siblings.items():
            records = [(c, p) for c, p in zip(children, paths, strict=True) if c.tag == tag]
            if count >= 2 and all(len(c) for c, _ in records):
                keys = list(dict.fromkeys(g.tag for c, _ in records for g in c))
                keys += list(dict.fromkeys(a for c, _ in records for a in _attributes(c)))
                rows = []
                for record, record_path in records:
                    found = {
                        g.tag: f"{record_path}/{g.tag}"
                        for g in record
                        if not len(g) and (g.text or "").strip()
                    }
                    found |= {key: f"{record_path}/{key}" for key in _attributes(record)}
                    rows.append([found.get(k) for k in keys])
                built.table(f"{path}/{tag}", keys, rows)

    walk(root, f"/{root.tag}")
    return built.document(inspected, "defusedxml")
