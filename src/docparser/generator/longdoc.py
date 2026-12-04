"""Shared layout of a long agreement: clauses spread over pages from a bank, with special clauses placed among them.

Each page's clauses are notes named `p<page>_<n>` in reading order; a clause that answers a yes/no field is the note
named by the field, and its page is context["<field>_page"]."""

PX_LINE, PX_GAP, CHARS_PER_LINE = 21, 12, 85  # a conservative estimate of a clause's height on the page
PAGE_PX = 800  # usable height for clauses on a page after its running header
SIGNATURE_PX = 120  # last page: signature block


def cost(text: str) -> float:
    return -(-len(text) // CHARS_PER_LINE) * PX_LINE + PX_GAP


def lay_out(rng, pages: int, first_px: float, pool: list[str], special: list[tuple[int, str, str]]):
    """special: (page index, note key, text). Returns (notes in page order, {key: page number} for answer keys)."""
    budgets = [first_px] + [PAGE_PX] * (pages - 1)
    budgets[-1] -= SIGNATURE_PX
    for page, _, text in special:
        budgets[page] -= cost(text)
    want = sum(max(b, 0) for b in budgets) * 0.95
    order = rng.sample(range(len(pool)), len(pool))
    picked, total = [], 0.0
    for n in order:
        if total >= want:
            break
        picked.append(n)
        total += cost(pool[n])
    chosen = [pool[n] for n in sorted(picked)]
    scale = min(1.0, total / max(want, 1))
    layout: list[list[tuple[str, str]]] = [[] for _ in range(pages)]
    cursor, used = 0, 0.0
    for text in chosen:
        while cursor < pages - 1 and used + cost(text) > budgets[cursor] * scale + 1:
            cursor, used = cursor + 1, 0.0
        layout[cursor].append(("", text))
        used += cost(text)
    for page, key, text in special:
        layout[page].insert(rng.randint(0, len(layout[page])), (key, text))
    notes: dict[str, str] = {}
    where: dict[str, str] = {}
    for page, items in enumerate(layout, 1):
        for n, (key, text) in enumerate(items, 1):
            if key and key != "x":
                notes[key] = text
                where[key] = str(page)
            else:
                notes[f"p{page}_{n}"] = text
    return notes, where
