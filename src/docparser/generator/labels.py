"""The label wording printed on generated documents.

Kept apart from the labels in schema files, which the rule engine searches. Some wording appears only in the
calibration layouts and some only in the test layout. Never copy wording from here into a schema file: that would
let the rules see the test.
"""

from functools import cache
from pathlib import Path

from docparser.contracts.values import FieldType
from docparser.registry.loader import load_registry
from docparser.registry.model import DocSchema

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
    "credit_card_statement": {
        "issuer": (["Card provider"], ["Your card company"]),
        "account_last4": (["Card no."], ["Account ending"]),
        "period_start": (["Cycle start"], ["Billing period from"]),
        "period_end": (["Cycle end"], ["Billing period to"]),
        "previous_balance": (["Balance at start of cycle"], ["Opening amount owed"]),
        "new_balance": (["Total balance"], ["Amount owed now"]),
        "minimum_payment": (["Least you can pay"], ["Required payment"]),
        "payment_due_date": (["Payment deadline"], ["Pay no later than"]),
        "purchase_apr": (["Interest rate on purchases"], ["Standard purchase rate"]),
        "transactions": (["Card activity"], ["Charges and credits"]),
    },
    "transaction_export": {
        "account_last4": (["Acct"], ["Account ref"]),
        "period_start": (["Export start"], ["Range begins"]),
        "period_end": (["Export end"], ["Range ends"]),
        "transactions": (["Export rows"], ["Entries"]),
    },
    "tax_form": {
        "tax_year": (["Year of wages"], ["For calendar year"]),
        "employer": (["Payer name"], ["Company paying you"]),
        "employee": (["Recipient name"], ["Worker's name"]),
        "employer_ein": (["Payer tax ID"], ["Federal employer ID"]),
        "wages": (["Gross pay for the year"], ["Pay subject to income tax"]),
        "federal_withheld": (["Income tax taken out"], ["Federal tax kept back"]),
        "ss_wages": (["Pay subject to social security"], ["Social security pay"]),
        "ss_tax": (["Social security paid in"], ["Social security deducted"]),
        "medicare_wages": (["Pay subject to medicare"], ["Medicare pay"]),
        "medicare_tax": (["Medicare paid in"], ["Medicare deducted"]),
    },
    "notice": {
        "issuer": (["Sent by"], ["Originating office"]),
        "notice_date": (["Mailing date"], ["Dated"]),
        "reference_number": (["File number"], ["Our reference"]),
        "amount_due": (["Balance owed"], ["Pay this amount"]),
        "respond_by": (["Deadline"], ["Reply before"]),
        "response_days": (["Time allowed"], ["Days to reply"]),
    },
    "bill": {
        "vendor": (["Company"], ["Remit to"]),
        "invoice_number": (["Bill ref"], ["Document number"]),
        "issue_date": (["Billing date"], ["Invoice dated"]),
        "due_date": (["Settle by"], ["Remit by"]),
        "lines": (["Billed items"], ["Itemized charges"]),
        "tax": (["Sales levy"], ["Government charges"]),
        "amount_due": (["Total owed"], ["Pay this total"]),
    },
    "insurance_policy": {
        "insurer": (["Underwriter"], ["Carrier"]),
        "policy_number": (["Contract number"], ["Coverage ID"]),
        "insured": (["Covered party"], ["Policy owner"]),
        "start_date": (["Inception date"], ["Term begins"]),
        "end_date": (["Lapse date"], ["Term ends"]),
        "annual_premium": (["Yearly cost"], ["Premium due for the term"]),
        "deductible": (["Out-of-pocket amount"], ["You pay first"]),
        "coverage_limit": (["Insured amount"], ["Most we will pay"]),
        "installments": (["Billing plan"], ["Payments due"]),
    },
    "loan_agreement": {
        "lender": (["Financing company"], ["Loan issued by"]),
        "borrower": (["Customer name"], ["Signer"]),
        "loan_amount": (["Sum borrowed"], ["Funds advanced"]),
        "apr": (["Yearly rate"], ["Cost of credit per year"]),
        "term_months": (["Repayment period in months"], ["Months to repay"]),
        "monthly_payment": (["Installment"], ["You pay each month"]),
        "first_payment_date": (["Initial installment due"], ["Start of repayments"]),
        "prepayment_penalty": (["Paying ahead"], ["Settling early"]),
        "variable_rate": (["Changing interest"], ["Rate reset"]),
    },
    "lease": {
        "landlord": (["Owner of the premises"], ["Housing provider"]),
        "tenant": (["Occupant"], ["Resident"]),
        "property_address": (["Unit address"], ["Location of the dwelling"]),
        "monthly_rent": (["Rent due each month"], ["Monthly charge for the unit"]),
        "security_deposit": (["Refundable deposit"], ["Held as security"]),
        "start_date": (["Possession begins"], ["Lease commences"]),
        "end_date": (["Possession ends"], ["Lease expires"]),
        "notice_days": (["Days to give notice"], ["Advance notice required (days)"]),
        "rent_can_rise": (["Higher rent"], ["Raising the charge"]),
    },
}


@cache
def schema(document_type: str) -> DocSchema:
    return load_registry(SCHEMAS)[f"{document_type}.v1"]


def table_field(document_type: str) -> str:
    """The schema's one table field, which spreadsheets and JSON/XML exports print as their rows."""
    (name,) = [f.name for f in schema(document_type).fields if f.type is FieldType.table]
    return name


@cache
def _schema_labels(document_type: str, field: str) -> tuple[str, ...]:
    return tuple(schema(document_type).field(field).labels)


def labels_for(document_type: str, field: str, layout: str) -> list[str]:
    """The wording this layout may print for a field."""
    known = list(_schema_labels(document_type, field))
    calibration, test = HELD_OUT[document_type][field]
    return known + {"dev": [], "calibration": calibration, "test": test}[GROUP[layout]] * 2
