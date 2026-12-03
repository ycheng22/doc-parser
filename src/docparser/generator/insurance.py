"""True values for insurance policies of two to eight pages, built from a bank of clauses.

Each page's clauses are notes named `p<page>_<n>`, in reading order. The flood answer is the note `flood_covered`; its
page is context["flood_page"]. Around it sit distractors: a general list of exclusions that does not mention flood, a
plumbing water-damage clause, a sewer backup clause and, on some policies, "flood insurance is available
separately". The flood answer is YES (a clause covers it), NO (a clause excludes it) or UNKNOWN (no clause decides).
No other clause in the bank names flood."""

from datetime import date
from decimal import Decimal

from docparser.generator.households import INSURERS, DocData, Household, cents

PX_LINE, PX_GAP, CHARS_PER_LINE = 21, 12, 85  # a conservative estimate of a clause's height on the page
PAGE_PX = 800  # usable height for clauses on a page after its running header
FIRST_PAGE_PX = 300  # on page 1, after the Declarations and a short payment schedule
FIRST_PAGE_NO_SCHEDULE_PX = 560
SIGNATURE_PX = 90  # last page: signature block

BANK = [
    "Definitions. In this policy, we, us and our mean the insurer named in the Declarations. You and your mean the named insured and a resident spouse. Residence premises means the dwelling and grounds shown in the Declarations.",
    "Agreement. In return for the premium and subject to all the terms of this policy, we will provide the coverage described in the Declarations during the policy period. This policy is a contract between you and us.",
    "Policy period. This policy applies only to loss that occurs during the policy period shown in the Declarations, beginning and ending at 12:01 a.m. standard time at the residence premises.",
    "Dwelling coverage. We cover the dwelling on the residence premises, including structures attached to it and materials and supplies located on or next to the residence premises for use in the construction or repair of the dwelling.",
    "Other structures. We cover other structures on the residence premises that are set apart from the dwelling by clear space, such as a detached garage, a fence or a shed. We do not cover structures used for business purposes.",
    "Personal property. We cover personal property owned or used by an insured while it is anywhere in the world. At your request, we will cover personal property owned by others while it is on the part of the residence premises occupied by an insured.",
    "Property not covered. We do not cover motor vehicles, aircraft, animals, credit cards, and property of roomers, boarders and tenants who are not related to you, unless the Declarations say otherwise.",
    "Loss of use. If a covered loss makes the residence premises unfit to live in, we cover the necessary increase in living expenses so that your household can maintain its normal standard of living, for the shortest time required to repair or replace the damage.",
    "Perils insured against. We insure for direct physical loss to the property described in the coverages above caused by fire or lightning, windstorm or hail, explosion, riot, aircraft, vehicles, smoke, vandalism, theft and falling objects.",
    "Windstorm and hail. Loss to the interior of a building caused by rain, snow or sleet is covered only if the wind or hail first damages the roof or a wall, creating an opening through which the rain, snow or sleet enters.",
    "Theft. We cover theft of covered property. Our limit for theft of money, jewelry, firearms and silverware is shown in the Declarations. We do not cover theft from a part of the residence premises rented to someone other than an insured.",
    "Debris removal. We pay the reasonable expense to remove debris of covered property if a covered peril causes the loss. This expense is included in the limit of liability that applies to the damaged property.",
    "Reasonable repairs. We will pay the reasonable cost incurred by you for necessary measures taken solely to protect covered property from further damage after a covered loss. This coverage does not increase the limit that applies to the covered property.",
    "Trees and plants. We cover trees, shrubs and lawns on the residence premises for loss caused by fire, lightning, explosion, riot, aircraft, vehicles not owned by an occupant, vandalism and theft. We do not cover property grown for business purposes.",
    "Fire department service charge. We will pay up to the amount shown in the Declarations when a fire department is called to save or protect covered property from a covered peril. No deductible applies to this coverage.",
    "Credit card and forgery. We will pay for the legal obligation of an insured to pay because of the theft or unauthorized use of credit cards issued to or registered in an insured's name. We do not cover use by a resident of your household.",
    "Water damage. We cover sudden and accidental discharge or overflow of water or steam from within a plumbing, heating or air conditioning system or a household appliance. We do not cover continuous or repeated seepage or leakage over a period of 14 days or more.",
    "Sewer and drain backup. Loss caused by water that backs up through sewers or drains is covered only if a Sewer Backup endorsement is shown in the Declarations. The limit shown in that endorsement is the most we will pay for any one loss.",
    "Freezing. We cover loss caused by freezing of a plumbing, heating or air conditioning system or household appliance. You must use reasonable care to maintain heat in the building or shut off the water supply and drain the system and appliances.",
    "Liability coverage. If a claim is made or a suit is brought against an insured for damages because of bodily injury or property damage caused by an occurrence to which this coverage applies, we will pay up to our limit of liability and provide a defense at our expense.",
    "Medical payments to others. We will pay the necessary medical expenses incurred within three years of an accident for bodily injury to a person on the insured location with the permission of an insured. This coverage does not apply to you or to regular residents of your household.",
    "Duties after loss. In case of a loss to covered property, you must give prompt notice to us or our agent, protect the property from further damage, prepare an inventory of damaged personal property, and show the damaged property as often as we reasonably require.",
    "Proof of loss. Within 60 days after our request, you must send us a signed, sworn proof of loss stating the time and cause of loss, your interest and that of all others in the property, and the actual cash value and amount of loss for each item.",
    "Loss settlement. Covered property losses are settled at replacement cost without deduction for depreciation if the dwelling is insured to at least 80 percent of its full replacement cost. Otherwise we pay the greater of the actual cash value or a proportion of the cost to repair.",
    "Loss to a pair or set. In case of loss to a pair or set, we may elect to repair or replace any part to restore the pair or set to its value before the loss, or pay the difference between the actual cash value of the property before and after the loss.",
    "Appraisal. If you and we fail to agree on the amount of loss, either may demand an appraisal. Each party will select a competent and impartial appraiser, and the two appraisers will select an umpire. A decision agreed to by any two will set the amount of loss.",
    "Our option. If we give you written notice within 30 days after we receive your signed, sworn proof of loss, we may repair or replace any part of the damaged property with material or property of like kind and quality.",
    "Loss payment. We will adjust all losses with you. We will pay you unless some other person is named in the policy or is legally entitled to receive payment. Loss will be payable 60 days after we receive your proof of loss and reach agreement with you on the amount.",
    "Suit against us. No action can be brought against us unless there has been full compliance with all of the terms of this policy and the action is started within two years after the date of loss.",
    "Mortgage clause. If a mortgagee is named in the Declarations, any loss payable under the property coverages will be paid to the mortgagee and you as interests appear. If we deny your claim, that denial will not apply to a valid claim of the mortgagee.",
    "Concealment or fraud. We provide coverage to no insureds under this policy if, whether before or after a loss, an insured has intentionally concealed or misrepresented any material fact or circumstance, engaged in fraudulent conduct, or made false statements relating to this insurance.",
    "Liberalization. If we adopt a revision that would broaden coverage under this policy without additional premium within 60 days before or during the policy period, the broadened coverage will apply to this policy.",
    "Waiver or change of policy provisions. A waiver or change of a provision of this policy must be in writing by us to be valid. Our request for an appraisal or examination will not waive any of our rights.",
    "Cancellation by you. You may cancel this policy at any time by returning it to us or by letting us know in writing of the date cancellation is to take effect. Any unearned premium will be returned to you.",
    "Cancellation by us. We may cancel this policy only for the reasons stated in this clause. When you have not paid the premium, we may cancel at any time by letting you know at least 10 days before the date cancellation takes effect.",
    "Nonrenewal. We may elect not to renew this policy. We may do so by letting you know at least 30 days before the expiration date. Notice will be mailed to you at the mailing address shown in the Declarations.",
    "Assignment. Assignment of this policy will not be valid unless we give our written consent. Coverage for a deceased insured continues until the end of the policy period for the legal representative and for persons having proper temporary custody of the property.",
    "Subrogation. An insured may waive in writing before a loss all rights of recovery against any person. If not waived, we may require an assignment of rights of recovery for a loss to the extent that payment is made by us.",
    "Premium payment. The premium for this policy is due as shown in the payment schedule. If a payment is not received by its due date, we may send a notice of cancellation. Payment of the full amount shown on the notice before the cancellation date keeps the policy in force.",
    "Changes to this policy. This policy contains all the agreements between you and us. Its terms may be changed only by endorsement issued by us. Notice to any agent or knowledge possessed by any agent will not change a part of this policy.",
    "Misrepresentation. This policy was issued in reliance on the information you gave us. We may void the policy, or deny a claim, if you knowingly gave false information or left out information that would have changed our decision to issue it.",
    "Other insurance. If a loss covered by this policy is also covered by other insurance, we will pay only our share of the loss. Our share is the proportion that the applicable limit under this policy bears to the limit of all applicable insurance.",
    "Policy territory. Coverage under this policy applies to the residence premises and, for the liability and personal property coverages, anywhere in the world, except where the laws of a country prohibit us from providing coverage.",
    "Claims contact. To report a claim, call the claims number printed on your policy documents or write to the claims office at the address shown in the Declarations. Have your policy number and a description of the loss ready when you contact us.",
    "Notice of privacy practices. We collect personal information about you from your application, from your transactions with us and from consumer reporting agencies. We do not disclose it to anyone except as permitted by law to service your policy.",
    "Your right to contest a claim decision. If you disagree with our decision on a claim, you may ask us to review it, and you may also contact your state insurance department. Information about how to reach it is provided with this policy.",
    "Conformity to law. If any provision of this policy conflicts with the laws of the state where the residence premises is located, the provision is amended to conform to the minimum requirements of those laws.",
    "Vacancy. We do not cover vandalism or glass breakage if the dwelling has been vacant for more than 60 consecutive days immediately before the loss. A dwelling under construction is not considered vacant.",
    "Business property. We cover property used in a business on the residence premises only up to the limit shown in the Declarations. We do not cover property held as a sample or for sale or delivery after sale.",
    "Guests and visitors. Persons who visit the residence premises with the permission of an insured are not insureds for the purposes of the property coverages, but liability coverage applies for an occurrence involving them as described above.",
]

EXCLUSION_LISTS = [
    "General exclusions. We do not insure loss caused by: war or warlike action; nuclear hazard; an intentional act of an insured; neglect to use all reasonable means to save and preserve property; wear and tear, rust, rot or gradual deterioration; insects, rodents or vermin; settling or cracking of foundations or pavements; and action of a governmental authority to destroy property.",
    "Losses we do not cover. This policy does not cover loss resulting from: war or military action; nuclear reaction or radiation; intentional loss; faulty, inadequate or defective design, workmanship or maintenance; smog, rust or other corrosion; mold, fungus or wet rot unless hidden within a wall; and acts of a governmental authority.",
]
FLOOD_YES = [
    "Flood. Loss to the dwelling and to personal property caused by flood, including surface water and the overflow of a body of water, is covered under this policy, subject to the deductible and the coverage limit shown in the Declarations.",
    "Flood coverage. This policy covers direct physical loss caused by flood or by the rising of a lake, river or stream, up to the coverage limit shown in the Declarations and subject to the deductible.",
    "Additional coverage for flood. We insure against loss to covered property from flood, including water that overflows from a body of water or collects on the surface of the ground, subject to the same deductible and limit as other covered perils.",
]
FLOOD_NO = [
    "Flood. We do not cover loss caused by flood, surface water, or the overflow of a body of water, whether or not it is driven by wind.",
    "Flood exclusion. Flood damage is excluded from this policy. This exclusion applies even if another cause or event contributes concurrently or in any sequence to the loss.",
    "Water exclusion. This policy does not insure against loss from flood or from rising surface water, whether the loss is to the dwelling, to other structures or to personal property.",
]
FLOOD_SEPARATE = [
    "Other coverages. Flood insurance is available separately through a government-backed program or a private insurer. Ask your agent for a quotation.",
    "Other coverages available. Coverage for flood may be purchased separately, and ordinary property insurance policies are not a substitute for it. Please contact your agent to discuss your options.",
]
OTHER_SEPARATE = "Other coverages. Earthquake insurance is available separately by endorsement. Ask your agent for a quotation."


def _cost(text: str) -> float:
    return -(-len(text) // CHARS_PER_LINE) * PX_LINE + PX_GAP


def _forms(rng) -> str:
    codes = [
        f"QH-{rng.randint(100, 999)} ({rng.randint(1, 12):02}/{rng.randint(12, 24)})"
        for _ in range(rng.randint(8, 22))
    ]
    return (
        "Forms and endorsements. This policy consists of the Declarations, the policy form and these forms: "
        + ", ".join(codes)
        + "."
    )


def _schedule(rng, premium: Decimal, start: date) -> list[dict[str, str]]:
    count = rng.choice([1, 2, 4, 12])
    each = cents(premium / count)
    rows = []
    for k in range(count):
        month = start.month - 1 + k * (12 // count)
        due = date(start.year + month // 12, month % 12 + 1, start.day)
        amount = each if k < count - 1 else premium - each * (count - 1)
        rows.append({"due_date": due.isoformat(), "amount": f"{amount:.2f}"})
    return rows


def policies(h: Household, count: int) -> list[DocData]:
    rng = h.rng("insurance_policy")
    found: list[DocData] = []
    for i in range(count):
        kind, prefix = rng.choice([("Homeowners", "HO"), ("Renters", "RT"), ("Condominium", "CO")])
        pages = rng.choice([2, 3, 4, 5, 6, 7, 8, 8])
        answer = rng.choice(["YES", "NO", "NO", "UNKNOWN", "UNKNOWN"])
        start = date(h.start.year, rng.randint(1, 12), rng.randint(1, 28))
        end = date(start.year + 1, start.month, start.day)
        deductible = rng.choice([500, 1000, 1500, 2500, 5000])
        limit = rng.choice([150, 200, 250, 300, 400, 500, 750]) * 1000
        premium = Decimal(rng.randint(60000, 480000)) / 100
        if premium == deductible or premium % 1 == 0:
            premium += Decimal("0.37")
        schedule = _schedule(rng, premium, start)
        big_schedule = len(schedule) > 4
        schedule_px = 60 + 30 * len(schedule)

        budgets = [FIRST_PAGE_NO_SCHEDULE_PX if big_schedule else FIRST_PAGE_PX] + [PAGE_PX] * (pages - 1)
        if big_schedule:
            budgets[1] -= schedule_px
        budgets[-1] -= SIGNATURE_PX
        # The decider of the flood answer, its distractors, and where they sit.
        special: list[tuple[int, str, str]] = []  # (page index, note key, text)
        deciding = answer != "UNKNOWN"
        if deciding:
            late = pages == 8 and rng.random() < 0.7
            page = rng.randint(5, 7) if late else rng.randint(1, pages - 1)
            text = rng.choice(FLOOD_YES if answer == "YES" else FLOOD_NO)
            special.append((page, "flood_covered", text))
        exclusions = rng.choice(EXCLUSION_LISTS)
        special.append((rng.randrange(pages), "x", exclusions))
        if answer == "YES":
            special.append((rng.randrange(pages), "x", OTHER_SEPARATE))
        elif answer == "UNKNOWN" or rng.random() < 0.5:
            special.append((rng.randrange(pages), "x", rng.choice(FLOOD_SEPARATE)))
        for page, _, text in special:
            budgets[page] -= _cost(text)
        # Bank clauses, a random subset in bank order, enough to fill the pages.
        pool = [*BANK, _forms(rng), _forms(rng)]
        want = sum(max(b, 0) for b in budgets) * 0.95
        order = rng.sample(range(len(pool)), len(pool))
        picked, total = [], 0.0
        for n in order:
            if total >= want:
                break
            picked.append(n)
            total += _cost(pool[n])
        chosen = [pool[n] for n in sorted(picked)]
        scale = min(1.0, total / max(want, 1))
        layout_pages: list[list[tuple[str, str]]] = [[] for _ in range(pages)]
        cursor, used = 0, 0.0
        for text in chosen:
            while cursor < pages - 1 and used + _cost(text) > budgets[cursor] * scale + 1:
                cursor, used = cursor + 1, 0.0
            layout_pages[cursor].append(("", text))
            used += _cost(text)
        for page, key, text in special:
            layout_pages[page].insert(rng.randint(0, len(layout_pages[page])), (key, text))
        notes: dict[str, str] = {}
        for page, items in enumerate(layout_pages, 1):
            for n, (key, text) in enumerate(items, 1):
                notes[key if key == "flood_covered" else f"p{page}_{n}"] = text
        found.append(
            DocData(
                document_type="insurance_policy",
                household=h.id,
                number=i,
                fields={
                    "insurer": rng.choice(INSURERS),
                    "policy_number": f"{prefix}-{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}",
                    "insured": h.person.name,
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "annual_premium": f"{premium:.2f}",
                    "deductible": f"{deductible:.2f}",
                    "coverage_limit": f"{limit:.2f}",
                    "installments": schedule,
                    "flood_covered": answer,
                },
                notes=notes,
                context={
                    "kind": kind,
                    "address": h.person.address,
                    "pages": str(pages),
                    "schedule_page": "2" if big_schedule else "1",
                    **(
                        {
                            "flood_page": str(
                                next(
                                    p
                                    for p, items in enumerate(layout_pages, 1)
                                    if any(k == "flood_covered" for k, _ in items)
                                )
                            )
                        }
                        if deciding
                        else {}
                    ),
                    "zone": rng.choice(["X", "X", "AE", "C"]) if rng.random() < 0.35 else "",
                },
                extras={
                    "liability": f"{rng.choice([100, 300, 500]) * 1000:.2f}",
                    "property": f"{rng.choice([40, 75, 120]) * 1000:.2f}",
                    "medical": f"{rng.choice([1, 2, 5]) * 1000:.2f}",
                },
            )
        )
    return found
