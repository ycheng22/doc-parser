"""True values for pay stubs."""

from datetime import timedelta
from decimal import Decimal

from docparser.generator.households import DocData, Household, cents, money, us_date

CORRECTION_ROWS = ["Retro adjustment", "Prior period correction", "Adj - prior pay period"]
NO_CORRECTION = [
    "No adjustments to earlier pay periods are included.",
    "This statement contains no prior period corrections.",
    "Adjustments for previous periods: none.",
]


def pay_stubs(h: Household, count: int) -> list[DocData]:
    rng = h.rng("pay_stub")
    plan = h.pay
    stubs: list[DocData] = []
    ytd: dict[int, Decimal] = {}
    for i in range(count):
        pay_date = plan.first_pay_date + timedelta(days=14 * i)
        period_end = pay_date - timedelta(days=5)
        period_start = period_end - timedelta(days=13)

        earnings = [("Regular", plan.regular)]
        for label, chance, low, high in [
            ("Overtime", 0.4, 60, 420),
            ("Holiday", 0.25, 120, 380),
            ("Bonus", 0.1, 200, 900),
        ]:
            if rng.random() < chance:
                earnings.append((label, money(rng, low, high)))
        correction = rng.choice(["YES", "NO", "UNKNOWN"])
        notes, row_answers = {}, {}
        if correction == "YES":
            earnings.append((rng.choice(CORRECTION_ROWS), money(rng, 15, 180)))
            row_answers["has_pay_correction"] = f"earnings.{len(earnings) - 1}"
            if rng.random() < 0.5:
                earlier = us_date(period_start - timedelta(days=1))
                notes["has_pay_correction"] = f"Includes an adjustment for the pay period ending {earlier}."
        elif correction == "NO":
            notes["has_pay_correction"] = rng.choice(NO_CORRECTION)

        gross = sum((amount for _, amount in earnings), Decimal(0))
        deductions = [
            ("Federal income tax", cents(gross * plan.federal_rate)),
            ("Social Security", cents(gross * Decimal("0.062"))),
            ("Medicare", cents(gross * Decimal("0.0145"))),
            ("State income tax", cents(gross * plan.state_rate)),
            ("Medical", plan.medical),
        ]
        if plan.retirement_rate:
            deductions.append(("401(k)", cents(gross * plan.retirement_rate)))
        total = sum((amount for _, amount in deductions), Decimal(0))

        earlier_this_year = (pay_date.timetuple().tm_yday - 1) // 14 if pay_date.year not in ytd else 0
        ytd[pay_date.year] = ytd.get(pay_date.year, plan.regular * earlier_this_year) + gross

        def table(rows: list[tuple[str, Decimal]]) -> list[dict[str, str | None]]:
            return [{"label": label, "amount": f"{amount:.2f}"} for label, amount in rows]

        stubs.append(
            DocData(
                document_type="pay_stub",
                household=h.id,
                number=i,
                fields={
                    "employer": h.employer.name,
                    "employee": h.person.name,
                    "pay_date": pay_date.isoformat(),
                    "period_start": period_start.isoformat(),
                    "period_end": period_end.isoformat(),
                    "earnings": table(earnings),
                    "gross_pay": f"{gross:.2f}",
                    "gross_pay_ytd": f"{ytd[pay_date.year]:.2f}",
                    "deductions": table(deductions),
                    "total_deductions": f"{total:.2f}",
                    "net_pay": f"{gross - total:.2f}",
                    "has_pay_correction": correction,
                },
                notes=notes,
                row_answers=row_answers,
                context={
                    "employer_address": h.employer.address,
                    "employee_address": h.person.address,
                    "ssn": h.person.ssn_masked,
                },
            )
        )
    return stubs
