"""True values for receipts."""

from datetime import timedelta
from decimal import Decimal

from docparser.generator.households import DocData, Household, cents, money

STORES = {
    "Quillfern Market": [
        "Whole milk",
        "Sourdough loaf",
        "Eggs dozen",
        "Bananas",
        "Olive oil",
        "Rice 5lb",
        "Paper towels",
    ],
    "Tarnwick Hardware": [
        "Wood screws",
        "Paint roller",
        "LED bulb 4pk",
        "Duct tape",
        "Tape measure",
        "Sandpaper",
    ],
    "Lumenfield Pharmacy": [
        "Vitamin C",
        "Bandages",
        "Toothpaste",
        "Cough drops",
        "Sunscreen",
        "Cotton swabs",
    ],
}
RESTAURANTS = {
    "Brindle Oak Cafe": ["Latte", "Avocado toast", "Blueberry muffin", "Cold brew", "Quiche", "Iced tea"],
    "Saffron Kettle": [
        "Lentil soup",
        "Chicken tikka",
        "Garlic naan",
        "Mango lassi",
        "Veg samosa",
        "Rice pilaf",
    ],
}
CAN_RETURN = [
    "Returns accepted within 30 days with receipt.",
    "Not happy? Bring it back within 14 days for a refund.",
    "Refund or exchange up to 60 days from purchase.",
]
NO_RETURN = ["All sales final.", "No refunds or exchanges.", "We are unable to take back any purchase."]


def receipts(h: Household, count: int) -> list[DocData]:
    rng = h.rng("receipt")
    found: list[DocData] = []
    for i in range(count):
        restaurant = rng.random() < 0.45
        merchant, menu = rng.choice(list((RESTAURANTS if restaurant else STORES).items()))
        items = [(label, money(rng, 2, 24)) for label in rng.sample(menu, rng.randint(1, len(menu)))]
        subtotal = sum((amount for _, amount in items), Decimal(0))
        tax = cents(subtotal * Decimal(rng.randint(40, 98)) / 1000)
        tip = (
            cents(subtotal * Decimal(rng.choice([15, 18, 20])) / 100)
            if restaurant and rng.random() < 0.8
            else None
        )
        returnable = rng.choice(["YES", "NO", "UNKNOWN"])
        notes = {}
        if returnable != "UNKNOWN":
            notes["returnable"] = rng.choice(CAN_RETURN if returnable == "YES" else NO_RETURN)
        bought = h.start + timedelta(days=rng.randint(0, 85))
        found.append(
            DocData(
                document_type="receipt",
                household=h.id,
                number=i,
                fields={
                    "merchant": merchant,
                    "date": bought.isoformat(),
                    "items": [{"label": label, "amount": f"{amount:.2f}"} for label, amount in items],
                    "subtotal": f"{subtotal:.2f}",
                    "tax": f"{tax:.2f}",
                    "tip": f"{tip:.2f}" if tip is not None else None,
                    "total": f"{subtotal + tax + (tip or Decimal(0)):.2f}",
                    "returnable": returnable,
                },
                notes=notes,
                context={
                    "time": f"{rng.randint(8, 21):02}:{rng.randint(0, 59):02}",
                    "register": str(rng.randint(1, 9)),
                },
            )
        )
    return found
