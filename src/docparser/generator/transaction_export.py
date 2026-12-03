"""True values for transaction exports: a date range of account activity, downloaded as a file. Signed amounts."""

from datetime import timedelta

from docparser.generator.bank_statement import OTHER
from docparser.generator.households import CARD_MERCHANTS, DocData, Household, money


def transaction_exports(h: Household, count: int) -> list[DocData]:
    rng = h.rng("transaction_export")
    found: list[DocData] = []
    for i in range(count):
        start = h.start + timedelta(days=rng.randint(0, 120))
        end = start + timedelta(days=rng.randint(13, 89))
        span = (end - start).days
        rows = []
        for _ in range(rng.randint(8, 30)):
            if rng.random() < 0.6:
                label, low, high = rng.choice(CARD_MERCHANTS)
                label, sign = f"CARD PURCHASE {label}", -1
            else:
                label, low, high, sign = rng.choice(OTHER)
            rows.append((start + timedelta(days=rng.randint(0, span)), label, sign * money(rng, low, high)))
        if rng.random() < 0.7:
            day = start + timedelta(days=rng.randint(0, span))
            rows.append((day, f"PAYROLL {h.employer.name.upper()}", money(rng, 1200, 3800)))
        rows = sorted(dict.fromkeys(rows), key=lambda r: r[0])  # no repeated rows unless planted
        found.append(
            DocData(
                document_type="transaction_export",
                household=h.id,
                number=i,
                fields={
                    "account_last4": h.bank.account_last4,
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "transactions": [
                        {"date": d.isoformat(), "description": label, "amount": f"{amount:.2f}"}
                        for d, label, amount in rows
                    ],
                },
                context={"holder": h.person.name, "opening": f"{money(rng, 300, 5000):.2f}"},
            )
        )
    return found
