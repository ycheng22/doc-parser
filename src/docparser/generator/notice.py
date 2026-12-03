"""True values for notices: a tax letter or a traffic ticket, chosen per document. The response date is the notice
date plus the days when the days are printed ("within N days"); otherwise only the date is printed."""

from datetime import date, timedelta
from decimal import Decimal

from docparser.generator.households import NOTICE_COURTS, NOTICE_TAX_OFFICES, DocData, Household, money

TAX_APPEAR = [
    "You must appear in person at the {office} hearing room on {when} to discuss this balance.",
    "An in-person hearing is required. Appear at our office on {when} with your records.",
]
TICKET_APPEAR = [
    "You must appear in person before the court on {when}.",
    "A court appearance is required. Report to the clerk's window on {when}.",
]
TAX_NO_APPEAR = [
    "You do not need to visit our office or appear at a hearing.",
    "No appearance is needed. You can settle this balance by mail or online.",
    "An in-person appearance is not required unless you choose to contest this notice.",
]
TICKET_NO_APPEAR = [
    "No court appearance is required if you pay the amount due by the response date.",
    "You may pay by mail and avoid a court appearance.",
    "In-person appearance is waived for this citation.",
]
VIOLATIONS = [
    "Speed greater than posted limit",
    "Failure to stop at a red signal",
    "Expired registration",
    "Parking in a no-parking zone",
    "Failure to yield to a pedestrian",
]
DAYS = [14, 15, 20, 21, 30, 30, 45, 60]


def _words(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def notices(h: Household, count: int) -> list[DocData]:
    rng = h.rng("notice")
    found: list[DocData] = []
    for i in range(count):
        ticket = rng.random() < 0.45
        issued = h.start + timedelta(days=rng.randint(0, 330))
        days = rng.choice(DAYS)
        printed_days = rng.random() < 0.6
        respond = issued + timedelta(days=days if printed_days else rng.randint(12, 63))
        base = money(rng, 60, 600) if ticket else money(rng, 90, 4200)
        fees = money(rng, 15, 90) if ticket else money(rng, 10, 260)
        interest = Decimal(0) if ticket and rng.random() < 0.5 else money(rng, 2, 120)
        paid = Decimal(0) if ticket or rng.random() < 0.6 else money(rng, 20, 80)
        issuer = rng.choice(NOTICE_COURTS if ticket else NOTICE_TAX_OFFICES)
        reference = (
            f"TC-{issued.year % 100}-{rng.randint(100000, 999999)}"
            if ticket
            else f"NT-{rng.randint(10000000, 99999999)}"
        )
        appear = rng.choice(["YES", "NO", "NO", "UNKNOWN"] if ticket else ["YES", "NO", "UNKNOWN", "UNKNOWN"])
        notes = {}
        if appear == "YES":
            when = _words(respond + timedelta(days=rng.randint(15, 45)))
            notes["must_appear"] = rng.choice(TICKET_APPEAR if ticket else TAX_APPEAR).format(
                when=when, office=issuer
            )
        elif appear == "NO":
            notes["must_appear"] = rng.choice(TICKET_NO_APPEAR if ticket else TAX_NO_APPEAR)
        extras = {
            "base": f"{base:.2f}",
            "fees": f"{fees:.2f}",
            "interest": f"{interest:.2f}",
            "paid": f"{paid:.2f}",
        }
        if ticket:
            extras["violation_date"] = (issued - timedelta(days=rng.randint(3, 20))).isoformat()
        else:
            extras["period_end"] = date(issued.year - 1, 12, 31).isoformat()
        found.append(
            DocData(
                document_type="notice",
                household=h.id,
                number=i,
                fields={
                    "issuer": issuer,
                    "notice_date": issued.isoformat(),
                    "reference_number": reference,
                    "amount_due": f"{base + fees + interest - paid:.2f}",
                    "respond_by": respond.isoformat(),
                    "response_days": str(days) if printed_days else None,
                    "must_appear": appear,
                },
                notes=notes,
                context={
                    "kind": "ticket" if ticket else "tax",
                    "holder": h.person.name,
                    "address": h.person.address,
                    "violation": rng.choice(VIOLATIONS) if ticket else "Unpaid income tax balance",
                    "plate": f"{rng.choice('QXZ')}{rng.choice('BKM')}{rng.randint(100, 999)}"
                    if ticket
                    else "",
                },
                extras=extras,
            )
        )
    return found
