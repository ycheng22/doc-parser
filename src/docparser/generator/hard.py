"""Harder documents: more rows, distracting values, and yes/no answers that need close reading.

Distracting values go to DocData.extras and context, never to the answer key. Documents are made harder the way
real ones are, never tuned against any one reader.
"""

from datetime import date, timedelta
from decimal import Decimal
from random import Random

from docparser.generator.bank_statement import FEES, OTHER, totals
from docparser.generator.households import DocData, cents, money
from docparser.generator.receipt import RESTAURANTS

LONG = [
    ("ACH DEBIT GRIDHOLM ELECTRIC AUTOPAY REF {ref}", 50, 180, -1),
    ("ONLINE TRANSFER TO SAVINGS XXXXXX{acct} CONF {ref}", 50, 400, -1),
    ("CARD PURCHASE FUEL STOP 114 {town} CARD {card}", 22, 64, -1),
    ("RECURRING PAYMENT STREAMLARK SUBSCRIPTION MONTHLY PLAN {ref}", 8, 20, -1),
    ("ATM CASH WITHDRAWAL {town} BRANCH TERMINAL {ref}", 20, 200, -1),
    ("CARD PURCHASE CORNER BAKERY {town} CARD {card}", 4, 18, -1),
    ("CARD PURCHASE TRANSIT FARE CARD RELOAD {ref}", 10, 40, -1),
    ("ZELLE PAYMENT FROM ROOMMATE REF {ref}", 20, 300, 1),
    ("MOBILE CHECK DEPOSIT REF {ref}", 25, 350, 1),
    ("INTEREST PAID", 0, 2, 1),
]
TOWNS = ["EASTVALE", "MARROWBY", "PINECROFT", "STONEBROOK"]
REFUNDS = ["OVERDRAFT FEE REFUND", "COURTESY REFUND OD FEE"]
WAIVED = [
    "An overdraft fee of $35.00 was waived as a courtesy before it posted; no overdraft fee was charged.",
    "Overdraft fee waived this period. No overdraft fee was charged to your account.",
]
FEE_POLICY = [
    "We may charge a fee of $35.00 for each item we pay into overdraft. See your account agreement.",
    "Overdraft and returned item fees of up to $35.00 per item may apply.",
]
STATEMENT_FINE = [
    "Please examine this statement promptly and report any error within 60 days.",
    "Deposits are insured up to the legal limit. Keep this statement for your records.",
]
PAY_UNRELATED = [
    "Address adjustment: your mailing address on file was updated.",
    "Withholding adjustment form received; changes start with your next pay.",
]
PAY_FINE = ["Keep this statement for your records.", "Questions about your pay? Contact payroll."]
RETURN_CONDITIONAL = [
    "Unopened items may be returned within 30 days with receipt.",
    "Returns accepted within 14 days for items in original packaging.",
    "Unused items can be returned for a refund within 21 days.",
]
RETURN_CREDIT_ONLY = ["Exchanges or store credit only. No cash refunds.", "Returns for store credit only."]


def _rng(doc: DocData) -> Random:
    return Random(f"hard:{doc.household}:{doc.document_type}:{doc.number}")


def harden_all(docs: list[DocData]) -> list[DocData]:
    """Harden one household's documents. Statements stay chained: each opens at the last one's close."""
    hardened = [harden(doc, _rng(doc)) for doc in docs]
    previous = None
    for doc in hardened:
        if doc.document_type != "bank_statement":
            continue
        if previous is not None:
            amounts = [Decimal(t["amount"]) for t in doc.fields["transactions"]]
            doc.fields.update(opening_balance=previous, **totals(Decimal(previous), amounts))
            doc.context["opening"] = previous
            doc.extras.update(_balances(doc))
        previous = doc.fields["closing_balance"]
    return hardened


def harden(doc: DocData, rng: Random) -> DocData:
    changed = doc.model_copy(deep=True)
    {"pay_stub": _pay_stub, "bank_statement": _statement, "receipt": _receipt}[doc.document_type](
        changed, rng
    )
    return changed


def _statement(doc: DocData, rng: Random) -> None:
    f = doc.fields
    start, end = date.fromisoformat(f["period_start"]), date.fromisoformat(f["period_end"])
    days = (end - start).days
    rows = [
        (date.fromisoformat(t["date"]), t["description"], Decimal(t["amount"])) for t in f["transactions"]
    ]
    answer = f["overdraft_fee_charged"]
    refunded = answer == "YES" and rng.random() < 0.5
    target = rng.randint(80, 150)

    def fill() -> dict[str, str]:
        return {
            "ref": str(rng.randint(100000, 9999999)),
            "acct": f"{rng.randint(0, 9999):04}",
            "town": rng.choice(TOWNS),
            "card": f"{rng.randint(0, 9999):04}",
        }

    while len(rows) < target - refunded:
        label, low, high, sign = rng.choice(LONG if rng.random() < 0.5 else OTHER)
        amount = money(rng, low, high) if high > 2 else Decimal(rng.randint(1, 199)) / 100
        rows.append((start + timedelta(days=rng.randint(0, days)), label.format(**fill()), sign * amount))
    if refunded:
        fee_day = next(d for d, label, _ in rows if label in FEES)
        refund_day = min(end, fee_day + timedelta(days=rng.randint(1, 5)))
        rows.append((refund_day, rng.choice(REFUNDS), Decimal("35.00")))
    rows.sort(key=lambda row: row[0])
    f["transactions"] = [
        {"date": d.isoformat(), "description": label, "amount": f"{a:.2f}"} for d, label, a in rows
    ]
    f.update(totals(Decimal(f["opening_balance"]), [a for _, _, a in rows]))
    if answer == "YES":
        fee_row = next(n for n, row in enumerate(rows) if row[1] in FEES)
        doc.row_answers["overdraft_fee_charged"] = f"transactions.{fee_row}"
    elif answer == "NO" and rng.random() < 0.5:
        doc.notes["overdraft_fee_charged"] = rng.choice(WAIVED)
    policy = answer == "UNKNOWN" and rng.random() < 0.5
    doc.context["fine_print"] = rng.choice(FEE_POLICY if policy else STATEMENT_FINE)

    pending_days = [end - timedelta(days=n) for n in range(3)]
    doc.extras["pending"] = [
        {
            "date": rng.choice(pending_days).isoformat(),
            "description": label.format(**fill()),
            "amount": f"{sign * money(rng, max(low, 3), max(high, 5)):.2f}",
        }
        for label, low, high, sign in rng.sample(LONG[:7], rng.randint(2, 4))
    ]
    to_savings = sum((-a for _, label, a in rows if "SAVINGS" in label), Decimal(0))
    savings_open = money(rng, 300, 9000)
    doc.extras["savings"] = {
        "last4": f"{rng.randint(0, 9999):04}",
        "opening": f"{savings_open:.2f}",
        "closing": f"{savings_open + to_savings:.2f}",
    }
    doc.extras["fees_last_year"] = f"{rng.choice([0, 35, 70, 105]):.2f}"
    doc.extras.update(_balances(doc))


def _balances(doc: DocData) -> dict[str, str]:
    """The average of the running balance after each row."""
    running, total = Decimal(doc.fields["opening_balance"]), Decimal(0)
    for t in doc.fields["transactions"]:
        running += Decimal(t["amount"])
        total += running
    return {"average_balance": f"{cents(total / max(len(doc.fields['transactions']), 1)):.2f}"}


def _pay_stub(doc: DocData, rng: Random) -> None:
    f = doc.fields
    gross, total, net = (Decimal(f[k]) for k in ("gross_pay", "total_deductions", "net_pay"))
    gross_ytd = Decimal(f["gross_pay_ytd"])
    share = gross_ytd / gross
    deductions_ytd = cents(total * share)
    contributions = [{"label": "Employer health premium", "amount": f"{money(rng, 180, 620):.2f}"}]
    retirement = next((r for r in f["deductions"] if r["label"] == "401(k)"), None)
    if retirement:
        match = cents(Decimal(retirement["amount"]) * Decimal("0.5"))
        contributions.insert(0, {"label": "Employer 401(k) match", "amount": f"{match:.2f}"})
    contributions.append(
        {"label": "Employer Social Security", "amount": f"{cents(gross * Decimal('0.062')):.2f}"}
    )
    prior = net + rng.choice([-1, 1]) * money(rng, 15, 260)
    doc.extras.update(
        contributions=contributions,
        deductions_ytd=f"{deductions_ytd:.2f}",
        net_ytd=f"{gross_ytd - deductions_ytd:.2f}",
        prior_net=f"{prior:.2f}",
    )
    doc.context.update(
        vacation=f"{rng.randint(8, 120)}.{rng.choice(['00', '25', '50', '75'])}",
        sick=f"{rng.randint(4, 64)}.{rng.choice(['00', '50'])}",
        hours=f"{rng.choice([72, 76, 80, 80, 80])}.00",
    )
    unrelated = f["has_pay_correction"] == "UNKNOWN" and rng.random() < 0.5
    doc.context["fine_print"] = rng.choice(PAY_UNRELATED if unrelated else PAY_FINE)


def _receipt(doc: DocData, rng: Random) -> None:
    f = doc.fields
    total, subtotal = Decimal(f["total"]), Decimal(f["subtotal"])
    restaurant = f["merchant"] in RESTAURANTS
    if rng.random() < 0.5:
        tendered = (total // 20 + 1) * 20
        doc.extras.update(tendered=f"{tendered:.2f}", change=f"{tendered - total:.2f}")
        doc.context["paid_by"] = "CASH"
    else:
        doc.context["paid_by"] = f"VISA ****{rng.randint(0, 9999):04}"
    if restaurant:
        doc.extras["suggested_tips"] = [
            {"label": f"{p}%", "amount": f"{cents(subtotal * p / 100):.2f}"} for p in (15, 18, 20, 22)
        ]
    else:
        doc.extras["original"] = [
            {"amount": f"{Decimal(item['amount']) + money(rng, 1, 4):.2f}" if rng.random() < 0.5 else None}
            for item in f["items"]
        ]
        pairs = zip(doc.extras["original"], f["items"], strict=True)
        saved = sum(
            (Decimal(o["amount"]) - Decimal(i["amount"]) for o, i in pairs if o["amount"]), Decimal(0)
        )
        if saved:
            doc.extras["saved"] = f"{saved:.2f}"
    answer = f["returnable"]
    if answer == "YES" and rng.random() < 0.5:
        doc.notes["returnable"] = rng.choice(RETURN_CONDITIONAL)
    elif answer == "NO" and rng.random() < 0.5:
        doc.notes["returnable"] = rng.choice(RETURN_CREDIT_ONLY)
    doc.context["fine_print"] = rng.choice(
        ["Customer copy", "Please keep your receipt", "Thank you for your visit"]
    )
