"""True values for bills and invoices. The autopay answer is YES (autopay is on), NO (it says autopay is not on) or
UNKNOWN (it says nothing about autopay being on, even when it offers to set autopay up)."""

from datetime import timedelta
from decimal import Decimal

from docparser.generator.households import BILL_VENDORS, DocData, Household, cents, money

AUTOPAY_YES = [
    "Autopay is active. We will draft the amount due from the account on file ending {last4} on the due date.",
    "Thank you for using automatic payment. Your bank account on file ending {last4} will be debited for the amount due, and no action is needed.",
    "This bill will be paid automatically from your account on file ending {last4}.",
]
AUTOPAY_NO = [
    "You are not enrolled in autopay. Please pay by the due date.",
    "Automatic payment is not set up for this account, so payment must reach us by the due date.",
    "This account is not on autopay.",
]
OFFER = [
    "Set up autopay at {site} and never miss a due date.",
    "Ask about automatic payments at {site}.",
    "Sign up for autopay online at {site}; it takes two minutes.",
]
CHANNELS = [
    "Pay online at {site}, by phone, or by mailing a check with the stub below.",
    "Payment options: online at {site}, by mail, or in person at our office.",
]


def bills(h: Household, count: int) -> list[DocData]:
    rng = h.rng("bill")
    found: list[DocData] = []
    for i in range(count):
        vendor, menu = rng.choice(BILL_VENDORS)
        chosen = rng.sample(menu, rng.randint(2, len(menu)))
        lines = [
            {"description": name, "amount": f"{money(rng, low, high):.2f}"} for name, low, high in chosen
        ]
        subtotal = sum((Decimal(row["amount"]) for row in lines), Decimal(0))
        tax = cents(
            subtotal * rng.choice([Decimal(0), Decimal("0.06"), Decimal("0.0725"), Decimal("0.0825")])
        )
        issued = h.start + timedelta(days=rng.randint(0, 330))
        due = issued + timedelta(days=rng.choice([14, 15, 20, 21, 25, 30]))
        last_paid = issued - timedelta(days=rng.randint(4, 24))
        site = f"pay.{vendor.split()[0].lower()}.example"
        answer = rng.choice(["YES", "NO", "UNKNOWN"])
        notes: dict[str, str] = {}
        if answer == "YES":
            notes["autopay"] = rng.choice(AUTOPAY_YES).format(last4=h.bank.account_last4)
        elif answer == "NO":
            notes["autopay"] = rng.choice(AUTOPAY_NO)
        if answer != "YES" and rng.random() < 0.6:
            notes["offer"] = rng.choice(OFFER).format(site=site)  # an offer is not autopay being on
        notes["channels"] = rng.choice(CHANNELS).format(site=site)
        found.append(
            DocData(
                document_type="bill",
                household=h.id,
                number=i,
                fields={
                    "vendor": vendor,
                    "invoice_number": f"INV-{rng.randint(100000, 999999)}",
                    "issue_date": issued.isoformat(),
                    "due_date": due.isoformat(),
                    "lines": lines,
                    "tax": f"{tax:.2f}",
                    "amount_due": f"{subtotal + tax:.2f}",
                    "autopay": answer,
                },
                notes=notes,
                context={
                    "holder": h.person.name,
                    "address": h.person.address,
                    "account": f"{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}",
                },
                extras={
                    "subtotal": f"{subtotal:.2f}",
                    "late_fee": f"{money(rng, 5, 35):.2f}",
                    "last_payment": f"{money(rng, 30, 400):.2f}",
                    "last_payment_date": last_paid.isoformat(),
                },
            )
        )
    return found
