"""The label wording printed on generated documents.

Kept apart from the labels in schema files, which the rule engine searches. Some wording appears only in the
calibration layouts and some only in the test layout. Never copy wording from here into a schema file: that would
let the rules see the test.
"""

from functools import cache
from pathlib import Path

from docparser.registry.loader import load_registry

SCHEMAS = Path(__file__).parents[3] / "schemas"
GROUP = {"A": "dev", "B": "dev", "C": "calibration", "D": "calibration", "E": "test"}

# (calibration only, test only). Development layouts print the schema's own labels; the others mix both.
HELD_OUT: dict[str, dict[str, tuple[list[str], list[str]]]] = {
    "pay_stub": {
        "employer": (["Organization"], ["Payer"]),
        "employee": (["Team member"], ["Worker"]),
        "pay_date": (["Date paid", "Issue date"], ["Advice date", "Deposit date"]),
        "period_start": (["Work period from"], ["For work starting"]),
        "period_end": (["Work period to"], ["For work through"]),
        "earnings": (["Wages"], ["What you earned"]),
        "gross_pay": (["Gross wages", "Pay before deductions"], ["Total wages", "Gross amount"]),
        "gross_pay_ytd": (["Gross this year"], ["Wages since January 1"]),
        "deductions": (["Taken from your pay"], ["Amounts withheld"]),
        "total_deductions": (["All deductions"], ["Sum withheld"]),
        "net_pay": (["Net wages", "Amount deposited"], ["Your pay", "Check amount"]),
    },
    "bank_statement": {
        "bank": (["Financial institution"], ["Branch of"]),
        "account_last4": (["Acct no."], ["Checking no."]),
        "period_start": (["Beginning"], ["Opened on"]),
        "period_end": (["Ending"], ["Closed on"]),
        "opening_balance": (["Balance brought forward"], ["Balance last statement"]),
        "closing_balance": (["Balance carried forward"], ["Balance this statement"]),
        "total_credits": (["Additions"], ["Total paid in"]),
        "total_debits": (["Subtractions"], ["Total paid out"]),
        "transactions": (["Account history"], ["Postings"]),
    },
    "receipt": {
        "merchant": (["Shop"], ["Vendor"]),
        "date": (["Transaction date"], ["Sold on"]),
        "items": (["Purchases"], ["Goods"]),
        "subtotal": (["Merchandise"], ["Before tax"]),
        "tax": (["State tax"], ["Tax charged"]),
        "tip": (["Service"], ["Thank-you amount"]),
        "total": (["Balance due", "Amount charged"], ["You paid", "Card charged"]),
    },
}


@cache
def _schema_labels(document_type: str, field: str) -> tuple[str, ...]:
    return tuple(load_registry(SCHEMAS)[f"{document_type}.v1"].field(field).labels)


def labels_for(document_type: str, field: str, layout: str) -> list[str]:
    """The wording this layout may print for a field."""
    known = list(_schema_labels(document_type, field))
    calibration, test = HELD_OUT[document_type][field]
    return known + {"dev": [], "calibration": calibration, "test": test}[GROUP[layout]] * 2
