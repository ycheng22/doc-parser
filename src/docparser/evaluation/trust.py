"""Can a reader trust what is shown green? Measures over given values and their colours.

- coverage: of fields the document has, the share given a value
- precision: of given values, the share that are right
- confirmed: of given values, the share shown green
- wrong but confirmed: given values that are wrong and shown green (the headline: nothing warns the reader)
- wrong and flagged: given values that are wrong and shown yellow or red
- evidence at truth: of given values whose truth has a location, the share whose evidence lies at one

A system without colours (the AI baseline) shows every value as if confirmed.
"""

from collections import defaultdict
from collections.abc import Callable

from docparser.contracts.locations import PageBox
from docparser.contracts.result import Color, RunResult
from docparser.contracts.truth import Truth
from docparser.evaluation.compare import FieldScore, Outcome

Row = tuple[Truth, RunResult, list[FieldScore]]
GOOD = (Outcome.correct, Outcome.correct_absent)
WRONG = (Outcome.wrong, Outcome.invented)


def _same_place(found, wanted) -> bool:
    if found is None or found.kind != wanted.kind:
        return False
    if isinstance(found, PageBox):
        return (
            found.page == wanted.page
            and min(found.x1, wanted.x1) > max(found.x0, wanted.x0)
            and min(found.y1, wanted.y1) > max(found.y0, wanted.y0)
        )
    return found == wanted


def measure(rows: list[Row], *, all_confirmed: bool = False) -> dict:
    counts: dict[str, int] = defaultdict(int)
    for truth, run, scores in rows:
        for score in scores:
            counts["fields"] += 1
            counts["right"] += score.outcome in GOOD
            truth_field = truth.fields[score.field]
            present = truth_field.value not in (None, [], "UNKNOWN")
            result = run.fields.get(score.field) if not run.error else None
            given = result is not None and result.value not in (None, [], "UNKNOWN")
            counts["present"] += present
            if not given:
                continue
            counts["given"] += 1
            counts["given_present"] += present
            counts["given_right"] += score.outcome is Outcome.correct
            green = all_confirmed or result.color is Color.green
            wrong = score.outcome in WRONG
            counts["confirmed"] += green
            counts["wrong_confirmed"] += wrong and green
            counts["wrong_flagged"] += wrong and not green and result.color in (Color.yellow, Color.red)
            counts["wrong"] += wrong
            if truth_field.locations and result.evidence:
                counts["with_place"] += 1
                place = result.evidence[0].location
                counts["at_truth"] += any(_same_place(place, w) for w in truth_field.locations)
    return dict(counts)


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.1%}" if whole else "-"


def row_of(name: str, m: dict) -> str:
    return (
        f"| {name} | {m.get('fields', 0)} | {_share(m.get('right', 0), m.get('fields', 0))} "
        f"| {_share(m.get('given_present', 0), m.get('present', 0))} | {_share(m.get('given_right', 0), m.get('given', 0))} "
        f"| {_share(m.get('confirmed', 0), m.get('given', 0))} | **{m.get('wrong_confirmed', 0)}** "
        f"| {m.get('wrong_flagged', 0)} of {m.get('wrong', 0)} | {_share(m.get('at_truth', 0), m.get('with_place', 0))} |"
    )


HEADER = [
    "| | Fields | Accuracy | Coverage | Precision | Confirmed (green) | Wrong but confirmed | Wrong and flagged "
    "| Evidence at truth |",
    "|---|---|---|---|---|---|---|---|---|",
]


def trust_sections(rows: list[Row], *, all_confirmed: bool = False) -> dict[str, list[str]]:
    def grouped(key: Callable[[Truth], str]) -> list[str]:
        groups: dict[str, list[Row]] = defaultdict(list)
        for row in rows:
            groups[key(row[0])].append(row)
        return [row_of(name, measure(g, all_confirmed=all_confirmed)) for name, g in sorted(groups.items())]

    written = [r for r in rows if r[0].handwritten]
    by_hand = [(t, run, [s for s in scores if s.field in t.handwritten]) for t, run, scores in written]
    by_print = [(t, run, [s for s in scores if s.field not in t.handwritten]) for t, run, scores in written]
    sections = {
        "Trust": [*HEADER, row_of("all", measure(rows, all_confirmed=all_confirmed))],
        "Trust by format": [*HEADER, *grouped(lambda t: f"{t.document_type} / {t.format}")],
        "Trust by planted problem": [*HEADER, *grouped(lambda t: ", ".join(t.planted) or "none")],
    }
    if written:  # handwriting fonts, not real handwriting
        sections["Trust on handwritten fields"] = [
            *HEADER,
            row_of("handwritten (tip, total)", measure(by_hand, all_confirmed=all_confirmed)),
            row_of("printed, same documents", measure(by_print, all_confirmed=all_confirmed)),
        ]
    if timing := ocr_timing(rows):
        sections["OCR time"] = timing
    return sections


def ocr_timing(rows: list[Row]) -> list[str]:
    """Seconds per OCR page: a document's time over the pages OCR read. Only meaningful with an empty OCR cache."""
    per_page = sorted(
        run.ms / 1000 / pages
        for _, run, _ in rows
        if run.ms and (pages := sum(w.startswith("ocr:") for w in run.warnings))
    )
    if not per_page:
        return []
    p95 = per_page[min(len(per_page) - 1, round(0.95 * (len(per_page) - 1)))]
    return [
        f"- documents read with OCR: {len(per_page)}",
        f"- seconds per OCR page, whole document run included: median {per_page[len(per_page) // 2]:.2f}, "
        f"95th percentile {p95:.2f}, highest {per_page[-1]:.2f}",
    ]
