"""True values for loan agreements of three to ten pages, built from a bank of clauses.

Two yes/no answers, each its own note (prepayment_penalty, variable_rate) with its page in context
"<field>_page". Distractors: a late fee, an origination fee, a payoff statement request, a default charge and, on some
documents, a default rate ("the rate may change only if you miss payments" is NO for variable_rate). A document with
no deciding clause for a question says nothing about it (UNKNOWN)."""

from datetime import timedelta
from decimal import Decimal, localcontext

from docparser.contracts.values import FieldType, normalize
from docparser.generator.households import DocData, Household, cents
from docparser.generator.longdoc import lay_out

LENDERS = [
    "Fernhollow Credit Union",
    "Brightwater Lending Co.",
    "Copperfield Community Finance",
    "Northmere Savings and Loan",
    "Tamarack Financial Services",
]
FIRST_PAGE_PX = 330

BANK = [
    "Definitions. In this agreement, we, us and our mean the lender named above. You and your mean the borrower named above. Loan means the money we lend you under this agreement.",
    "Promise to pay. You promise to pay us the loan amount, plus interest at the annual percentage rate shown above, in the number of monthly payments shown above. Each payment is due on the same day of the month as the first payment.",
    "Interest. Interest is figured daily on the unpaid principal balance, using a year of 365 days. The finance charge is the interest you pay over the full term of the loan.",
    "Payments. You will make each payment by check, by bank transfer or at any of our branches. A payment is on time if it is received by the close of business on its due date.",
    "Application of payments. We apply each payment first to any late charges, then to interest that has accrued, and then to the unpaid principal balance of the loan.",
    "Late charge. If we do not receive a payment within 15 days after it is due, you will pay a late charge of 5 percent of the overdue payment. We charge a late charge only once for each late payment.",
    "Origination fee. A fee of 1 percent of the loan amount is included in the amount financed and is deducted from the loan proceeds when we make the loan.",
    "Returned payments. If a check or electronic payment you give us is returned unpaid, you will pay us a fee of $25. We may then require that you make the payment again by certified funds.",
    "Payoff statement. You may ask us in writing at any time for a statement of the amount needed to pay the loan in full on a given date. We will send the statement within 10 days.",
    "Default. You are in default if you fail to make a payment when due, fail to keep any other promise in this agreement, give us false information, or become the subject of a bankruptcy case.",
    "Our rights after default. If you are in default, we may demand that you pay the whole unpaid balance at once, after we have sent you a written notice and 20 days have passed without a cure.",
    "Collection costs. If you are in default and we hire an attorney who is not our employee to collect the loan, you will pay our reasonable attorney's fees and court costs to the extent the law allows.",
    "Security. This loan is unsecured. You have not given us any property as security for your promise to pay, and we have not taken any claim against your property to make this loan.",
    "Co-signers. Anyone who signs this agreement as a co-signer promises to pay the loan on the same terms as you. We may collect from either of you without first asking the other.",
    "Change of address. You will tell us in writing within 30 days if your mailing address, telephone number or employer changes. We send notices to the address most recently given to us.",
    "Credit reporting. We may report information about your account to consumer reporting agencies. Late payments, missed payments or other defaults may be reflected in your credit report.",
    "Insurance. You are not required to buy credit insurance of any kind to receive this loan. If you choose to buy it, the cost will be shown separately and is not part of the finance charge.",
    "Use of the loan. You will use the loan only for personal, family or household purposes. You will not use it for any business purpose or for any purpose that is against the law.",
    "Representations. You state that the information in your application is true and complete, and that you have the ability to make the payments under this agreement on their due dates.",
    "Notices. A notice is given when it is mailed to the other party at the address last known, or when it is delivered by hand. Notices to us must be sent to the office shown on your billing statement.",
    "Statements. We will send you a statement each month showing the payments received, the interest charged and the unpaid principal balance of your loan.",
    "Assignment. We may sell or transfer this agreement and our rights under it to another party. You may not transfer this agreement or any of your duties under it to anyone else.",
    "Waiver. If we delay in using any right under this agreement, or accept a late payment, we do not give up that right. A waiver is effective only if we sign it in writing.",
    "Severability. If a court finds that any part of this agreement cannot be enforced, the rest of the agreement stays in effect and the unenforceable part is changed only as much as is needed.",
    "Governing law. This agreement is governed by the law of the state where you live and by federal law. You and we agree that any lawsuit will be brought in a court of that state.",
    "Complete agreement. This agreement and the disclosures given with it are the whole agreement between you and us. It may be changed only in a writing signed by both of us.",
    "Death of a borrower. If a borrower dies, the unpaid balance remains due, and we will work with the borrower's estate on a payment arrangement for the amount owed under this agreement.",
    "Military borrowers. If you are in military service, certain protections may apply under federal law. Please tell us if you are called to active duty so that we can review your account.",
    "Electronic records. You agree that we may keep a copy of this agreement and your account records in electronic form, and that an electronic copy is as valid as the signed original.",
    "Privacy. We collect personal information about you from your application and from consumer reporting agencies. We do not share it except as the law allows to service your loan.",
    "Complaints. If you have a problem with your loan, call or write to our customer service office first. You may also contact the state agency that oversees lenders, whose address is on your statement.",
    "Joint borrowers. If there is more than one borrower, each of you is fully responsible for the whole loan. A notice sent to one of you is treated as a notice sent to all.",
    "Account information. You may ask us at any time for the unpaid principal balance, the amount of interest paid to date and the number of payments that remain on the loan.",
    "Funding. We will pay the loan proceeds to you, or as you direct us in writing, within three business days after you sign this agreement and we have confirmed your identity.",
    "Right to cancel. You may cancel this loan without cost by returning the full loan proceeds to us by the close of business on the third business day after the date shown in the agreement.",
    "Identity verification. The law requires us to get, verify and record information that identifies each person who opens a loan. We may ask to see a driver's license or other identifying documents.",
    "Hardship. If you cannot make a payment because of illness, job loss or a disaster, call us before the payment is due. We may be able to work out a plan, but we are not required to.",
    "Payment dates. If a payment date falls on a weekend or a bank holiday, we treat a payment received on the next business day as on time and do not charge a late charge.",
    "Language. This agreement is written in English. If we give you a translation, the English version controls if the two differ in any way.",
]

PREPAY_YES = [
    "Prepayment. If you pay off the whole loan within the first {y} years, you will pay a prepayment fee of {p} percent of the principal you prepay. No fee applies after that.",
    "Prepayment fee. A fee of {p} percent of the balance paid early applies if you pay all or part of the loan ahead of schedule during the first {y} years of the term.",
    "Early payoff charge. If you repay the loan before the end of the term, we will charge a prepayment penalty of {p} percent of the amount prepaid during the first {y} years.",
]
PREPAY_NO = [
    "Prepayment. You may pay off all or part of the loan at any time without penalty. We charge no fee for paying early.",
    "Prepayment. There is no penalty for prepayment. You may pay more than the amount due, or pay the whole balance, at any time without paying an extra charge.",
    "Early payoff. You can repay this loan early, in whole or in part, and you will not be charged a prepayment penalty or any other fee for doing so.",
]
VARIABLE_YES = [
    "Variable rate. The annual percentage rate is not fixed. After the first {m} months we may change it every {m} months, based on the index named in the Disclosures plus a margin, and your payment may change.",
    "Rate adjustment. The interest rate on this loan may increase or decrease as the index rises or falls. We will tell you at least 25 days before a change in the rate or in the payment amount takes effect.",
    "Adjustable rate. The rate may change each {m} months following the first adjustment date. The new rate is the then-current index plus the margin, but it will never be more than {c} percent.",
]
VARIABLE_NO = [
    "Fixed rate. The annual percentage rate on this loan is fixed. It will not change during the term of the loan, and the monthly payment will stay the same.",
    "Rate. Your interest rate is fixed for the whole term of the loan. We cannot raise or lower it, and your payment will not change because of a change in market rates.",
    "Rate. The rate on this loan may change only if you miss payments. If you are more than 30 days late, we may raise the rate to the default rate shown in the Disclosures. At no other time may it change.",
]
DEFAULT_RATE = "Default rate. If you are in default, we may charge interest at a rate of {d} percent per year on the unpaid balance until the default is cured."


def _payment(principal: Decimal, apr: Decimal, months: int) -> Decimal:
    with localcontext() as context:
        context.prec = 28
        monthly = apr / 1200
        return cents(
            principal / months if monthly == 0 else principal * monthly / (1 - (1 + monthly) ** -months)
        )


def _page(rng, pages: int) -> int:
    """Where a deciding clause goes: on long agreements usually past page 5."""
    return rng.randint(5, pages - 1) if pages >= 8 and rng.random() < 0.7 else rng.randrange(pages)


def loans(h: Household, count: int) -> list[DocData]:
    rng = h.rng("loan_agreement")
    found: list[DocData] = []
    for i in range(count):
        pages = rng.choice([3, 4, 5, 6, 7, 8, 9, 10, 10])
        prepay = rng.choice(["YES", "NO", "NO", "UNKNOWN", "UNKNOWN"])
        variable = rng.choice(["YES", "NO", "NO", "UNKNOWN", "UNKNOWN"])
        amount = Decimal(rng.randint(80, 450) * 100)
        months = rng.choice([24, 36, 48, 60, 72])
        apr = Decimal(normalize(FieldType.percent, f"{Decimal(rng.randint(399, 2499)) / 100:.2f}"))
        payment = _payment(amount, apr, months)
        signed = h.start + timedelta(days=rng.randint(0, 20))
        first = signed + timedelta(days=rng.randint(28, 45))
        special: list[tuple[int, str, str]] = []

        if prepay != "UNKNOWN":
            text = rng.choice(PREPAY_YES if prepay == "YES" else PREPAY_NO).format(
                y=rng.choice([2, 3, 5]), p=rng.choice(["1", "2", "3"])
            )
            special.append((_page(rng, pages), "prepayment_penalty", text))
        if variable != "UNKNOWN":
            text = rng.choice(VARIABLE_YES if variable == "YES" else VARIABLE_NO).format(
                m=rng.choice([6, 12]), c=rng.choice([c for c in (12, 18, 21, 25, 30) if c > apr])
            )
            special.append((_page(rng, pages), "variable_rate", text))
            if variable == "YES" and rng.random() < 0.5:
                special.append((rng.randrange(pages), "x", DEFAULT_RATE.format(d=rng.choice([18, 24, 29]))))
        pool = [*BANK]
        notes, where = lay_out(rng, pages, FIRST_PAGE_PX, pool, special)
        context = {
            "pages": str(pages),
            "signed": signed.isoformat(),
            "address": h.person.address,
        }
        context.update({f"{k}_page": v for k, v in where.items()})
        found.append(
            DocData(
                document_type="loan_agreement",
                household=h.id,
                number=i,
                fields={
                    "lender": rng.choice(LENDERS),
                    "borrower": h.person.name,
                    "loan_amount": f"{amount:.2f}",
                    "apr": f"{apr}",
                    "term_months": str(months),
                    "monthly_payment": f"{payment:.2f}",
                    "first_payment_date": first.isoformat(),
                    "prepayment_penalty": prepay,
                    "variable_rate": variable,
                },
                notes=notes,
                context=context,
                extras={
                    "total": f"{payment * months:.2f}",
                    "late_fee": f"{cents(payment * Decimal('0.05')):.2f}",
                },
            )
        )
    return found
