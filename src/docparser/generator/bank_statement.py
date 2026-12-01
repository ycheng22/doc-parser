"""True values for bank statements, consistent with the household's pay stubs and receipts."""

from datetime import date, timedelta
from decimal import Decimal

from docparser.generator.households import DocData, Household, money

OTHER = [
    ("ATM WITHDRAWAL", 20, 200, -1),
    ("CITY WATER UTILITY", 30, 90, -1),
    ("FERNWAVE INTERNET", 45, 85, -1),
    ("STREAMLARK SUBSCRIPTION", 8, 20, -1),
    ("GRIDHOLM ELECTRIC", 50, 180, -1),
    ("TRANSFER TO SAVINGS", 50, 400, -1),
    ("FUEL STOP 114", 22, 64, -1),
    ("MOBILE CHECK DEPOSIT", 25, 350, 1),
    ("REFUND ONLINE ORDER", 10, 90, 1),
]
FEES = ["OVERDRAFT FEE", "NSF ITEM FEE", "INSUFFICIENT FUNDS CHARGE"]
NO_FEE = [
    "Total overdraft and returned item fees this period: $0.00",
    "You were not charged any overdraft fees during this statement period.",
]


def _next_month(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, d.day)


def bank_statements(h: Household, stubs: list[DocData], receipts: list[DocData], count: int) -> list[DocData]:
    rng = h.rng("bank_statement")
    known: list[tuple[date, str, Decimal]] = []
    for stub in stubs:
        paid = date.fromisoformat(stub.fields["pay_date"]) + timedelta(days=rng.randint(0, 1))
        known.append((paid, f"PAYROLL {h.employer.name.upper()}", Decimal(stub.fields["net_pay"])))
    for receipt in receipts:
        posted = date.fromisoformat(receipt.fields["date"]) + timedelta(days=rng.randint(0, 2))
        known.append((posted, f"POS {receipt.fields['merchant'].upper()}", -Decimal(receipt.fields["total"])))

    statements: list[DocData] = []
    balance = money(rng, 800, 6000)
    start = h.start
    for i in range(count):
        end = _next_month(start) - timedelta(days=1)
        rows = [row for row in known if start <= row[0] <= end]
        for _ in range(rng.randint(8, 24)):
            label, low, high, sign = rng.choice(OTHER)
            day = start + timedelta(days=rng.randint(0, (end - start).days))
            rows.append((day, label, sign * money(rng, low, high)))
        answer = rng.choice(["YES", "NO", "UNKNOWN"])
        if answer == "YES":
            day = start + timedelta(days=rng.randint(0, (end - start).days))
            rows.append((day, rng.choice(FEES), Decimal("-35.00")))
        rows.sort(key=lambda row: row[0])
        row_answers = {}
        if answer == "YES":
            row_answers["overdraft_fee_charged"] = (
                f"transactions.{next(n for n, r in enumerate(rows) if r[1] in FEES)}"
            )

        statements.append(
            DocData(
                document_type="bank_statement",
                household=h.id,
                number=i,
                fields={
                    "bank": h.bank.name,
                    "account_last4": h.bank.account_last4,
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "opening_balance": f"{balance:.2f}",
                    "transactions": [
                        {"date": d.isoformat(), "description": label, "amount": f"{amount:.2f}"}
                        for d, label, amount in rows
                    ],
                    **totals(balance, [amount for _, _, amount in rows]),
                    "overdraft_fee_charged": answer,
                },
                notes={"overdraft_fee_charged": rng.choice(NO_FEE)} if answer == "NO" else {},
                row_answers=row_answers,
                context={"holder": h.person.name, "address": h.person.address, "opening": f"{balance:.2f}"},
            )
        )
        balance += sum((amount for _, _, amount in rows), Decimal(0))
        start = _next_month(start)
    return statements


def totals(opening: Decimal, amounts: list[Decimal]) -> dict[str, str]:
    return {
        "total_credits": f"{sum((a for a in amounts if a > 0), Decimal(0)):.2f}",
        "total_debits": f"{-sum((a for a in amounts if a < 0), Decimal(0)):.2f}",
        "closing_balance": f"{opening + sum(amounts, Decimal(0)):.2f}",
    }
