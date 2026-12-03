"""Which open fields go to which AI engine, and why (filled in by Task 2)."""

from docparser.contracts.base import Model
from docparser.contracts.document import CanonicalDocument
from docparser.contracts.result import FieldResult
from docparser.registry.model import DocSchema


class Escalation(Model):
    text: dict[str, str] = {}
    vision: dict[str, str] = {}
    skipped: dict[str, str] = {}


def escalate(document: CanonicalDocument, schema: DocSchema, results: dict[str, FieldResult]) -> Escalation:
    return Escalation()
