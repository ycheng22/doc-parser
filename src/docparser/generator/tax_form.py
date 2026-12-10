"""True values for W-2 wage and tax statements: one per tax year, with the Social Security and Medicare amounts
worked out from the wages (6.2% and 1.45%)."""

from decimal import Decimal

from docparser.generator.households import DocData, Household, cents, money

# Social Security wage base by year: pay above it is not taxed for Social Security, but all of it is Medicare pay.
WAGE_BASE = {2021: 142800, 2022: 147000, 2023: 160200, 2024: 168600, 2025: 176100, 2026: 184500}
MEDICARE_SURTAX_FROM = 200000  # above this, box 6 would also hold the extra 0.9%, so pay stays under it


def tax_forms(h: Household, count: int, year: int | None = None) -> list[DocData]:
    """`year`: the first form's tax year (default: the year before the household's start), then one year earlier each."""
    rng = h.rng("tax_form")
    ein = f"{rng.randint(10, 98)}-{rng.randint(1000000, 9999999)}"
    found: list[DocData] = []
    for i in range(count):
        year_of = (year if year is not None else h.start.year - 1) - i
        base = WAGE_BASE[year_of]
        if rng.random() < 0.7:  # bonus or stock pay takes the year over the Social Security wage base
            gross = money(rng, base + 500, MEDICARE_SURTAX_FROM - 1000)
        else:
            gross = cents(h.pay.regular * 26 * Decimal(rng.randint(90, 112)) / 100)
        deferral = cents(gross * h.pay.retirement_rate)
        wages = gross - deferral  # box 1 leaves out pre-tax retirement deferrals; boxes 3 and 5 do not
        ss_wages, medicare_wages = min(gross, Decimal(base)), gross
        found.append(
            DocData(
                document_type="tax_form",
                household=h.id,
                number=i,
                fields={
                    "tax_year": str(year_of),
                    "employer": h.employer.name,
                    "employee": h.person.name,
                    "employer_ein": ein,
                    "wages": f"{wages:.2f}",
                    "federal_withheld": f"{cents(wages * h.pay.federal_rate):.2f}",
                    "ss_wages": f"{ss_wages:.2f}",
                    "ss_tax": f"{cents(ss_wages * Decimal('0.062')):.2f}",
                    "medicare_wages": f"{medicare_wages:.2f}",
                    "medicare_tax": f"{cents(medicare_wages * Decimal('0.0145')):.2f}",
                },
                context={
                    "employer_address": h.employer.address,
                    "employee_address": h.person.address,
                    "ssn": h.person.ssn_masked,
                    "control": f"{rng.randint(100000, 999999)}",
                    "state": rng.choice(["QA", "ZB", "MX"]),
                    "state_id": f"{rng.randint(10000000, 99999999)}",
                },
                extras={
                    "state_wages": f"{wages:.2f}",
                    "state_tax": f"{cents(wages * h.pay.state_rate):.2f}",
                    "deferral": f"{deferral:.2f}",
                    "local_wages": f"{money(rng, 0, 1):.2f}",
                },
            )
        )
    return found
