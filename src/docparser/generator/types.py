"""The breadth document types: how to make each one's true values, and the formats it comes in.

Every type reads its own random stream from the household (`h.rng(<type>)`), so adding a type never changes the
documents of the types before it. Breadth documents come from households of their own.

To add a type: a values function (Household, count) -> list[DocData], a schema, five layouts if any format is
rendered from HTML, held-out wording in labels.HELD_OUT, its planted problems in planted.py, and an entry here.
"""

from collections.abc import Callable

from docparser.contracts.base import Model
from docparser.contracts.truth import Format
from docparser.generator.bill import bills
from docparser.generator.credit_card import credit_card_statements
from docparser.generator.households import DocData, Household
from docparser.generator.insurance import policies
from docparser.generator.lease import leases
from docparser.generator.loan import loans
from docparser.generator.notice import notices
from docparser.generator.tax_form import tax_forms
from docparser.generator.transaction_export import transaction_exports


class TypeSpec(Model):
    values: Callable[[Household, int], list[DocData]]
    formats: list[Format]
    per_household: int


BREADTH_HOUSEHOLDS = 20_000_000  # breadth documents come from their own households
BREADTH: dict[str, TypeSpec] = {
    "credit_card_statement": TypeSpec(
        values=credit_card_statements, formats=["pdf", "html", "scan"], per_household=3
    ),
    "transaction_export": TypeSpec(
        values=transaction_exports, formats=["csv", "xlsx", "json", "xml"], per_household=2
    ),
    "tax_form": TypeSpec(values=tax_forms, formats=["pdf", "scan", "photo"], per_household=3),
    "notice": TypeSpec(values=notices, formats=["pdf", "scan", "photo"], per_household=3),
    "bill": TypeSpec(values=bills, formats=["pdf", "html", "docx", "photo"], per_household=3),
    "insurance_policy": TypeSpec(values=policies, formats=["pdf", "docx", "html"], per_household=2),
    "loan_agreement": TypeSpec(values=loans, formats=["pdf", "docx", "md"], per_household=2),
    "lease": TypeSpec(values=leases, formats=["pdf", "docx", "scan"], per_household=2),
}
