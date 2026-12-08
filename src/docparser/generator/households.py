"""Invented people, employers and banks. Nothing here is real."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from random import Random

from docparser.contracts.base import Model
from docparser.contracts.values import Value

FIRST = [
    "Jordan",
    "Avery",
    "Riley",
    "Casey",
    "Morgan",
    "Rowan",
    "Quinn",
    "Skyler",
    "Emery",
    "Harper",
    "Devon",
    "Marlow",
    "Tatum",
    "Ellis",
    "Sage",
]
LAST = [
    "Lee",
    "Okonwright",
    "Tarnfield",
    "Vasquette",
    "Brimley",
    "Halloway",
    "Pennrose",
    "Adeyland",
    "Kowalter",
    "Nguyenson",
]
EMPLOYERS = [
    "Northquill Fabrication LLC",
    "Halvorwick Dental Group",
    "Brightmoor Logistics Inc.",
    "Tessaline Software Co.",
    "Cedarpike Public Schools",
    "Orchardine Foods Corp.",
]
BANKS = [
    "Pellworth Savings Bank",
    "First Harrowmere Bank",
    "Cinderlake Credit Union",
    "Vantor Community Bank",
]
CARD_ISSUERS = [
    "Brackenridge Card Services",
    "Velmora Bank Card",
    "Quintarro Credit Co.",
    "Ashgrove Card Union",
]
CARD_MERCHANTS = [
    ("QUILLFERN MARKET", 12, 140),
    ("TARNWICK HARDWARE", 8, 220),
    ("BRINDLE OAK CAFE", 4, 28),
    ("SAFFRON KETTLE", 18, 75),
    ("LUMENFIELD PHARMACY", 6, 60),
    ("FUEL STOP 114", 22, 64),
    ("STREAMLARK SUBSCRIPTION", 8, 20),
    ("PELLARD BOOKS ONLINE", 9, 48),
    ("ORVANE AIRLINES", 120, 480),
    ("KESTRELL HOTEL GROUP", 90, 360),
    ("MOSSBY PET SUPPLY", 15, 90),
    ("TRELLWAY TRANSIT", 10, 40),
]
BILL_VENDORS = [
    (
        "Halcyon Valley Power and Light",
        [
            ("Electricity usage", 40, 190),
            ("Delivery charge", 12, 45),
            ("Service fee", 5, 15),
            ("Green energy program", 3, 12),
        ],
    ),
    (
        "Brindlemoor Water Works",
        [
            ("Water usage", 25, 90),
            ("Sewer service", 20, 70),
            ("Stormwater fee", 5, 18),
            ("Meter service", 4, 11),
        ],
    ),
    (
        "Quillstone Internet Services",
        [
            ("Internet 500 plan", 49, 90),
            ("Equipment rental", 8, 15),
            ("Static address", 5, 10),
            ("Streaming add-on", 10, 25),
        ],
    ),
    (
        "Tarnwick Waste Services",
        [
            ("Weekly trash pickup", 22, 45),
            ("Recycling service", 6, 14),
            ("Yard waste cart", 8, 18),
            ("Bulk pickup", 25, 60),
        ],
    ),
    (
        "Pellard Dental Associates",
        [
            ("Cleaning and exam", 80, 180),
            ("X-rays", 30, 120),
            ("Filling", 120, 340),
            ("Fluoride treatment", 20, 45),
        ],
    ),
    (
        "Orvane Landscaping Co.",
        [
            ("Lawn mowing", 45, 95),
            ("Hedge trimming", 30, 80),
            ("Mulch delivery", 60, 140),
            ("Leaf cleanup", 50, 120),
        ],
    ),
    (
        "Saffron Plumbing and Heating",
        [
            ("Service call", 60, 120),
            ("Labor, 2 hours", 120, 260),
            ("Replacement valve", 25, 85),
            ("Water heater flush", 70, 150),
        ],
    ),
]
INSURERS = [
    "Quillhaven Mutual Insurance",
    "Brackenmoor Home and Property Co.",
    "Tessarine Casualty Group",
    "Pinecrest Shield Insurance",
    "Alderwick Mutual",
]
NOTICE_TAX_OFFICES = [
    "Department of Revenue of Quintarro County",
    "Marrowby Revenue Collection Office",
    "Pinecroft Municipal Tax Bureau",
    "Eastvale Regional Revenue Agency",
]
NOTICE_COURTS = [
    "Marrowby Municipal Court, Traffic Division",
    "Stonebrook Traffic Violations Bureau",
    "Pinecroft Township Traffic Court",
    "Eastvale Parking and Traffic Office",
]
STREETS = ["Larkspur Ln", "Quarry Rd", "Juniper Ct", "Mill Pond Dr", "Alder St"]
TOWNS = ["Eastvale", "Marrowby", "Pinecroft", "Stonebrook"]


class Person(Model):
    name: str
    address: str
    phone: str
    ssn_masked: str


class Employer(Model):
    name: str
    address: str


class Bank(Model):
    name: str
    account_last4: str


class PayPlan(Model):
    regular: Decimal
    federal_rate: Decimal
    state_rate: Decimal
    medical: Decimal
    retirement_rate: Decimal  # 0 means none
    first_pay_date: date


class Household(Model):
    id: str
    seed: int
    start: date
    person: Person
    employer: Employer
    bank: Bank
    pay: PayPlan

    def rng(self, purpose: str) -> Random:
        return Random(f"{self.seed}:{purpose}")


class DocData(Model):
    """True values for one document, named as in its schema.

    notes holds printed sentences by key; a key that is a field name answers that field.
    row_answers says which table row answers a yes/no field, such as "earnings.2".
    context holds printed text that answers nothing; extras holds printed values that answer nothing.
    """

    document_type: str
    household: str
    number: int
    fields: dict[str, Value]
    notes: dict[str, str] = {}
    row_answers: dict[str, str] = {}
    context: dict[str, str] = {}
    extras: dict[str, Value] = {}  # distracting values: printed, never in the answer key
    planted: list[str] = []


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def money(rng: Random, low: int, high: int) -> Decimal:
    return Decimal(rng.randint(low * 100, high * 100)) / 100


def us_date(d: date) -> str:
    return f"{d.month:02}/{d.day:02}/{d.year}"


def make_household(seed: int) -> Household:
    rng = Random(f"{seed}:household")
    start = date(rng.choice([2024, 2025, 2026]), 11, rng.randint(2, 20))
    first_pay = start + timedelta(days=rng.randint(1, 10))
    while first_pay.weekday() > 4:
        first_pay += timedelta(days=1)

    def address() -> str:
        return f"{rng.randint(100, 989)} {rng.choice(STREETS)}, {rng.choice(TOWNS)}"

    return Household(
        id=f"h{seed:04}",
        seed=seed,
        start=start,
        person=Person(
            name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            address=address(),
            phone=f"(555) 555-01{rng.randint(0, 99):02}",
            ssn_masked=f"000-XX-{rng.randint(0, 9999):04}",
        ),
        employer=Employer(name=rng.choice(EMPLOYERS), address=address()),
        bank=Bank(name=rng.choice(BANKS), account_last4=f"{rng.randint(0, 9999):04}"),
        pay=PayPlan(
            regular=money(rng, 1400, 4200),
            federal_rate=Decimal(rng.randint(100, 140)) / 1000,
            state_rate=Decimal(rng.randint(30, 50)) / 1000,
            medical=money(rng, 40, 160),
            retirement_rate=Decimal(rng.choice([0, 3, 4, 6])) / 100,
            first_pay_date=first_pay,
        ),
    )
