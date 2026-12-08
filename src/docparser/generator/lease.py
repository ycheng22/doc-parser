"""True values for residential leases of three to ten pages, built from a bank of clauses.

The answer rent_can_rise is the note of that name; its page is context["rent_can_rise_page"]. YES: a clause lets rent
go up during the term. NO: a clause fixes rent for the term (some also mention a change in a renewal term, which
only starts after the lease ends). UNKNOWN: no clause about changes of rent; a renewal clause appears only beside a
deciding clause."""

import calendar
from datetime import date, timedelta

from docparser.generator.households import DocData, Household
from docparser.generator.longdoc import lay_out

LANDLORDS = [
    "Wrenfield Property Management",
    "Oakhaven Rentals LLC",
    "Birchmoor Residential Partners",
    "Silverpine Housing Co.",
    "Harlow Court Properties",
]
FIRST_PAGE_PX = 340

BANK = [
    "Parties and premises. Landlord leases to Tenant the dwelling at the property address shown above, together with the fixtures and appliances that are in it on the start date, for use as a private residence.",
    "Term. This lease begins on the start date and ends on the end date shown above. If Tenant stays after that date without a new written agreement, the tenancy continues month to month on the same terms.",
    "Payment of rent. Rent is due in advance on the first day of each month. Tenant will pay by check, bank transfer or the online portal that Landlord provides. Cash is not accepted.",
    "Late charge. If rent is not received within 5 days after it is due, Tenant will pay a late charge of 5 percent of the overdue rent. Landlord may charge a late charge only once for each late payment.",
    "Returned payments. If a check or electronic payment is returned unpaid, Tenant will pay a fee of $35 and Landlord may require that later payments be made by certified funds.",
    "Security deposit. Landlord will hold the security deposit in an account at a bank. It is not rent and may not be used by Tenant for the last month's rent without Landlord's written consent.",
    "Return of the deposit. Within 30 days after Tenant moves out and returns the keys, Landlord will return the security deposit, less any deduction for unpaid rent or for damage beyond normal wear and tear, with an itemized list.",
    "Utilities. Tenant will pay for electricity, gas, internet and telephone service used at the premises. Landlord will pay for water, sewer and trash collection unless the lease says otherwise.",
    "Use of the premises. Tenant will use the dwelling only as a private residence for the persons named in this lease. Tenant will not run a business there that brings customers to the dwelling.",
    "Occupants. Only Tenant and the people listed in this lease may live in the dwelling. A guest may stay for no more than 14 days in any six-month period without Landlord's written consent.",
    "Condition of the dwelling. Tenant has inspected the dwelling and accepts it as it is. Tenant and Landlord will complete a written checklist of its condition within three days after the start date.",
    "Maintenance by Tenant. Tenant will keep the dwelling clean and safe, remove trash promptly, replace smoke detector batteries and light bulbs, and tell Landlord at once of any leak or other needed repair.",
    "Repairs by Landlord. Landlord will keep the structure, the plumbing, the heating and the electrical system in good working order and will make needed repairs within a reasonable time after Tenant gives notice.",
    "Alterations. Tenant will not paint, install fixtures, change locks or make other changes to the dwelling without Landlord's written consent. Anything Tenant adds that is attached to the dwelling stays with it.",
    "Pets. No animals may be kept in the dwelling without Landlord's written consent. Service animals and assistance animals are allowed as the law requires, and no pet fee applies to them.",
    "Smoking. Smoking is not allowed inside the dwelling or in any shared area of the building. Tenant is responsible for any damage or odor that results from smoking by Tenant or a guest.",
    "Noise and conduct. Tenant, the occupants and guests will not make noise or act in a way that disturbs neighbors. Quiet hours are from 10 p.m. to 7 a.m. every day.",
    "Parking. Tenant may park one vehicle in the space assigned by Landlord. Vehicles that are not running or are not registered may not be stored on the property and may be removed at Tenant's expense.",
    "Entry by Landlord. Landlord may enter the dwelling to inspect it, make repairs or show it to buyers or new tenants, after giving Tenant at least 24 hours' notice, except in an emergency.",
    "Insurance. Landlord's insurance does not cover Tenant's belongings. Tenant is encouraged to buy renter's insurance for personal property and for liability for harm to others.",
    "Subletting. Tenant will not sublet the dwelling or any part of it, and will not assign this lease, without Landlord's written consent. Landlord will not unreasonably withhold consent.",
    "Damage by fire or other cause. If the dwelling cannot be lived in because of fire or other damage not caused by Tenant, Tenant may end this lease by written notice, and Tenant will not owe rent for the days it could not be used.",
    "Default. If Tenant does not pay rent when due or breaks another promise in this lease, Landlord may give Tenant written notice to fix the problem. If it is not fixed within the time allowed by law, Landlord may end the tenancy.",
    "Ending the tenancy. To end the tenancy at the end of the term, Tenant must give Landlord the written notice shown above. Tenant must return all keys and leave the dwelling clean and empty on the last day.",
    "Abandonment. If Tenant leaves the dwelling empty and unpaid for more than 14 days, Landlord may treat it as abandoned. Landlord may then take back the dwelling and handle any belongings as the law allows.",
    "Lead-based paint. If the dwelling was built before 1978, Landlord has given Tenant the required disclosure and booklet about lead-based paint hazards, and Tenant has signed the form that is attached.",
    "Notices. A notice to Tenant is given when it is delivered to the dwelling or mailed to it. A notice to Landlord is given when it is delivered or mailed to the address that Landlord has given in writing.",
    "Joint tenants. If more than one person signs as Tenant, each is fully responsible for all of the promises in this lease, including the whole rent. A notice to one of them is a notice to all.",
    "Locks and keys. Landlord will give Tenant a key for each lock. Tenant will pay the cost to replace a lost key or a lock that must be changed because a key was lost.",
    "Trash and recycling. Tenant will put trash and recycling in the containers provided and will take them to the curb on collection days. Bulky items must be taken away at Tenant's expense.",
    "Yard and grounds. Tenant will keep any yard or patio that is for Tenant's use neat and free of trash. Landlord will take care of lawn cutting and snow removal on common areas.",
    "Move-out inspection. Landlord and Tenant may inspect the dwelling together before Tenant leaves. Tenant is encouraged to be present so that Landlord can point out any problem that will lead to a deduction.",
    "Rules and regulations. Tenant will follow the written rules for the building that Landlord provides. The rules are part of this lease. A rule that is not fair or that the law does not allow is not enforced.",
    "Governing law. This lease is governed by the law of the state where the dwelling is located. If a part of the lease is found not to be enforceable, the rest of the lease stays in effect.",
    "Entire agreement. This lease is the whole agreement between Landlord and Tenant. Any change must be in a writing signed by both of them. An oral promise is not part of this lease.",
    "Waiver. If Landlord accepts a late payment or does not act on a breach, Landlord does not give up the right to act on a later breach. A waiver must be in writing to be valid.",
    "Quiet enjoyment. As long as Tenant pays the rent and keeps the promises in this lease, Tenant may live in the dwelling in peace and without interference by Landlord.",
    "Fair housing. Landlord does not discriminate against any person because of race, color, religion, sex, national origin, disability, family status or any other reason the law protects.",
    "Emergency contact. In an emergency such as a fire, a burst pipe or a gas leak, Tenant will call the emergency number that Landlord has posted at the dwelling, and then tell Landlord as soon as possible.",
    "Window coverings and screens. Tenant will keep the screens and window coverings in place and in good shape. Tenant will not hang anything outside a window or on the outer walls of the building.",
]

RISE_YES = [
    "Rent increase. Landlord may increase the monthly rent during the term of this lease by up to {p} percent on each anniversary of the start date, by giving Tenant {n} days' written notice.",
    "Escalation. The monthly rent will increase by {p} percent on the first day of the seventh month of this lease. Landlord will send Tenant a written reminder of the new amount.",
    "Adjustment of rent. Landlord may change the monthly rent at any time during the term by giving Tenant {n} days' written notice. The new rent applies from the first rent date after that notice period.",
]
RISE_NO = [
    "Fixed rent. The monthly rent is fixed for the whole term of this lease. Landlord will not raise the rent before this lease ends.",
    "Rent. The rent will stay the same throughout the term, from the start date until the end date. It cannot be raised during that time.",
    "Rent for the term. Rent will not be increased during the term. Rent for any renewal term may be changed by Landlord, and a change applies only from the day the renewal begins, after this lease ends.",
]
RENEWAL = "Renewal. This lease may be renewed for a further term only by a written agreement signed by Landlord and Tenant before the end date. The terms of the renewal will be set out in that agreement."


def lease_dates(rng, start: date) -> tuple[date, int]:
    """The end date and the term in months."""
    months = rng.choice([12, 12, 12, 18, 24])
    month = start.month - 1 + months
    year, month = start.year + month // 12, month % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day) - timedelta(days=1), months


def leases(h: Household, count: int) -> list[DocData]:
    rng = h.rng("lease")
    found: list[DocData] = []
    for i in range(count):
        pages = rng.choice([3, 4, 5, 6, 8, 9, 10, 10])
        answer = rng.choice(["YES", "NO", "NO", "UNKNOWN", "UNKNOWN"])
        start = date(h.start.year + 1, rng.randint(1, 12), rng.randint(1, 28))
        end, months = lease_dates(rng, start)
        rent = rng.randint(65, 320) * 10
        deposit = round(rent * rng.choice([0.5, 1.5, 2, 1.5, 2, 0.75, 1.25]))
        special: list[tuple[int, str, str]] = []
        if answer != "UNKNOWN":
            late = pages >= 8 and rng.random() < 0.7
            page = rng.randint(5, pages - 1) if late else rng.randrange(pages)
            # An anniversary of the start date must fall inside the term, so a 12-month lease never uses that wording.
            yes = RISE_YES if months > 12 else RISE_YES[1:]
            text = rng.choice(yes if answer == "YES" else RISE_NO).format(
                p=rng.choice([3, 4, 5]), n=rng.choice([30, 60, 90])
            )
            special.append((page, "rent_can_rise", text))
            if rng.random() < 0.5:
                special.append((rng.randrange(pages), "x", RENEWAL))
        notes, where = lay_out(rng, pages, FIRST_PAGE_PX, [*BANK], special)
        context = {"pages": str(pages)}
        context.update({f"{k}_page": v for k, v in where.items()})
        found.append(
            DocData(
                document_type="lease",
                household=h.id,
                number=i,
                fields={
                    "landlord": rng.choice(LANDLORDS),
                    "tenant": h.person.name,
                    "property_address": h.person.address,
                    "monthly_rent": f"{rent:.2f}",
                    "security_deposit": f"{deposit:.2f}",
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "notice_days": str(rng.choice([15, 30, 45, 60, 90])),
                    "rent_can_rise": answer,
                },
                notes=notes,
                context=context,
                extras={"late_fee": f"{rng.choice([25, 40, 50, 75]):.2f}"},
            )
        )
    return found
