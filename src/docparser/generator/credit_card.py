"""True values for credit card statements. Charges are positive; payments and credits are negative."""

from datetime import date, timedelta
from decimal import Decimal

from docparser.contracts.values import FieldType, normalize
from docparser.generator.bank_statement import _next_month
from docparser.generator.households import CARD_ISSUERS, CARD_MERCHANTS, DocData, Household, cents, money

PAYMENTS = ["PAYMENT - THANK YOU", "ONLINE PAYMENT RECEIVED", "AUTOPAY PAYMENT"]
PROMO_ENDS = [
    "Your introductory 0% APR on purchases ends on {when}. After that date the standard purchase APR applies.",
    "Promotional balance transfer rate of 1.99% expires on {when}.",
    "Reminder: your 0% intro rate on balance transfers will end {when}.",
]
PROMO_NOT_ENDING = [
    "There are no promotional or introductory rates on this account.",
    "Your introductory purchase APR ended on {before}; no other promotional rates are active.",
    "Your introductory 0% APR on balance transfers continues until {later}.",
]


def _words(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def credit_card_statements(h: Household, count: int) -> list[DocData]:
    rng = h.rng("credit_card_statement")
    issuer = rng.choice(CARD_ISSUERS)
    last4 = f"{rng.randint(0, 9999):04}"
    apr = normalize(FieldType.percent, f"{Decimal(rng.randint(1524, 2999)) / 100:.2f}")
    limit = Decimal(rng.choice([1500, 2500, 4000, 6000, 8000, 12000]))
    balance = money(rng, 0, 2400)
    start = h.start
    found: list[DocData] = []
    for i in range(count):
        end = _next_month(start) - timedelta(days=1)
        due = end + timedelta(days=rng.choice([21, 25, 28]))

        def day(start: date = start, span: int = (end - start).days) -> date:
            return start + timedelta(days=rng.randint(0, span))

        rows: list[tuple[date, str, Decimal]] = []
        if balance > 0:
            paid = rng.choice([balance, min(balance, money(rng, 25, 600)), min(balance, Decimal(35))])
            rows.append((day(), rng.choice(PAYMENTS), -paid))
        for _ in range(rng.randint(5, 18)):
            merchant, low, high = rng.choice(CARD_MERCHANTS)
            rows.append((day(), merchant, money(rng, low, high)))
        if rng.random() < 0.25:
            merchant, low, high = rng.choice(CARD_MERCHANTS)
            rows.append((day(), f"RETURN {merchant}", -money(rng, low, high)))
        carried = balance + sum((a for _, _, a in rows if a < 0), Decimal(0))
        interest = cents(carried * Decimal(apr) / 1200) if carried > 0 and rng.random() < 0.6 else Decimal(0)
        if interest > 0:
            rows.append((end, "INTEREST CHARGE ON PURCHASES", interest))
        if rng.random() < 0.1:
            rows.append((start, "ANNUAL MEMBERSHIP FEE", Decimal("95.00")))
        rows = sorted(dict.fromkeys(rows), key=lambda r: r[0])  # no repeated rows
        new = balance + sum((a for _, _, a in rows), Decimal(0))
        minimum = Decimal(0) if new <= 0 else min(new, max(Decimal(35), cents(new * Decimal("0.025"))))

        promo = rng.choice(["YES", "NO", "UNKNOWN"])
        notes = {}
        if promo == "YES":
            when = _words(end + timedelta(days=rng.randint(5, 55)))
            notes["promo_rate_ending"] = rng.choice(PROMO_ENDS).format(when=when)
        elif promo == "NO":
            notes["promo_rate_ending"] = rng.choice(PROMO_NOT_ENDING).format(
                before=_words(start - timedelta(days=rng.randint(20, 200))),
                later=_words(end + timedelta(days=rng.randint(150, 400))),
            )
        charges = sum((a for _, _, a in rows if a > 0), Decimal(0))
        credits = -sum((a for _, _, a in rows if a < 0), Decimal(0))
        found.append(
            DocData(
                document_type="credit_card_statement",
                household=h.id,
                number=i,
                fields={
                    "issuer": issuer,
                    "account_last4": last4,
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "previous_balance": f"{balance:.2f}",
                    "new_balance": f"{new:.2f}",
                    "minimum_payment": f"{minimum:.2f}",
                    "payment_due_date": due.isoformat(),
                    "purchase_apr": apr,
                    "transactions": [
                        {"date": d.isoformat(), "description": label, "amount": f"{amount:.2f}"}
                        for d, label, amount in rows
                    ],
                    "promo_rate_ending": promo,
                },
                notes=notes,
                context={"holder": h.person.name, "address": h.person.address},
                extras={
                    "credit_limit": f"{limit:.2f}",
                    "available_credit": f"{max(limit - new, Decimal(0)):.2f}",
                    "charges": f"{charges:.2f}",
                    "credits": f"{credits:.2f}",
                    "interest": f"{interest:.2f}",
                    "cash_apr": f"{Decimal(apr) + Decimal('4.00'):.2f}",
                },
            )
        )
        balance = new
        start = _next_month(start)
    return found
