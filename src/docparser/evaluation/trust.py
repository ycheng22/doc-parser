"""Can a reader trust what is shown green? Measures over given values and their colours.

- coverage: of fields the document has, the share given a value
- precision: of given values, the share that are right
- confirmed: of given values, the share shown green
- wrong but confirmed: given values that are wrong and shown green (the headline: nothing warns the reader)
- wrong and flagged: given values that are wrong and shown yellow or red
- evidence at truth: of given values whose truth has a location, the share whose evidence lies at one
- grey: fields shown "not in document"; scored as today (right when the truth is absent, missed when it is not)

A system without colours (the AI baseline) shows every value as if confirmed.
"""

from collections import defaultdict
from collections.abc import Callable

from docparser.contracts.locations import PageBox
from docparser.contracts.result import Color, RunResult
from docparser.contracts.truth import Truth
from docparser.contracts.values import FieldType, normalize
from docparser.evaluation.compare import FieldScore, Outcome, _canonical, compare_field
from docparser.registry.model import DocSchema, FieldSpec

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
            if result is not None and result.color is Color.grey:
                counts["grey"] += 1
                counts["grey_right"] += score.outcome is Outcome.correct_absent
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


PIPE = r" \| "  # a pattern's separator, escaped inside a markdown table cell


def patterns_section(rows: list[Row], top: int = 20) -> dict[str, list[str]]:
    """Grey, and the evidence patterns seen most often (every level of every value, as rates count them): how many
    values, how many right (correct, or correctly absent; a red value by its chosen reading) and the exact one-sided
    95% lower bound. Errored runs and fields without a pattern are left out."""
    from docparser.confidence.rates import lower_bound

    every = measure(rows)
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for _, run, scores in rows:
        if run.error:
            continue
        for score in scores:
            result = run.fields.get(score.field)
            for level in result.pattern if result else []:
                counts[level][0] += score.outcome in GOOD
                counts[level][1] += 1
    best = sorted(counts.items(), key=lambda item: (-item[1][1], item[0]))[:top]
    return {
        "Patterns": [
            f"- grey (not in document): {every.get('grey', 0)}, right {every.get('grey_right', 0)} "
            f"({_share(every.get('grey_right', 0), every.get('grey', 0))})",
            f"- pattern levels: {len(counts)}; the {len(best)} most common:",
            "",
            "| Pattern | Right | Total | Right share | Lower bound (95%) |",
            "|---|---|---|---|---|",
            *(
                f"| {level.replace('|', PIPE)} | {right} | {total} | {_share(right, total)} | {lower_bound(right, total):.1%} |"
                for level, (right, total) in best
            ),
        ]
    }


COLOURS = ("green", "yellow", "red", "grey", "no colour")
RATE_REASONS = {  # how a cap step written by apply_rates starts, after "at most yellow: "
    "measured rate": "measured rate below the green threshold",
    "too few calibration examples": "too few calibration examples",
    "rates not used": "rates made with other versions",
    "no measured rates": "no rates file",
    "not measurable": "not measurable",
}


def rates_section(rows: list[Row]) -> dict[str, list[str]]:
    """Measured rates as shown (confidence/rates.py), over the scored fields of runs that did not error:
    - per colour: values, right share (correct or correctly absent), how many show a rate and the mean rate shown;
    - calibration error: over the pattern levels whose rate was shown, the count-weighted mean of |shown rate -
      observed right share|, and the share of those values whose level's observed right share is below the rate shown
      (a lower bound: on a large set it should seldom be above what is observed);
    - false green: green values not right, over green values, with the exact one-sided 95% upper bound;
    - why green was lowered by rates, from the cap steps apply_rates writes; and the run warnings about rates."""
    from docparser.confidence.rates import FINGERPRINT_DIFFERS, INTERIM, NO_RATES, upper_bound

    colours: dict[str, list[float]] = defaultdict(
        lambda: [0, 0, 0, 0.0]
    )  # values, right, with a rate, rate sum
    levels: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0.0])  # values, right, rate shown
    lowered: dict[str, int] = defaultdict(int)
    warned: dict[str, int] = defaultdict(int)
    for _, run, scores in rows:
        if run.error:
            continue
        for warning in run.warnings:
            for name in (NO_RATES, INTERIM, FINGERPRINT_DIFFERS):
                warned[name] += warning.split(":")[0] == name
        for score in scores:
            result = run.fields.get(score.field)
            colour = result.color.value if result and result.color else "no colour"
            right = score.outcome in GOOD
            c = colours[colour]
            c[0], c[1] = c[0] + 1, c[1] + right
            if result is None:
                continue
            if (shown := result.confidence) is not None:
                c[2], c[3] = c[2] + 1, c[3] + shown.rate
                level = levels[shown.pattern]
                level[0], level[1], level[2] = level[0] + 1, level[1] + right, shown.rate
            for step in result.path:
                detail = (step.detail or "").removeprefix("at most yellow: ")
                if (
                    step.step.value == "cap"
                    and step.status == "used"
                    and (why := next((w for k, w in RATE_REASONS.items() if detail.startswith(k)), None))
                ):
                    lowered[why] += 1
    measured = sum(n for n, _, _ in levels.values())
    error = sum(n * abs(rate - right / n) for n, right, rate in levels.values())
    above = sum(n for n, right, rate in levels.values() if right / n < rate)
    green, green_right = colours["green"][0], colours["green"][1]
    wrong_green = int(green - green_right)
    return {
        "Measured rates": [
            "| Colour | Values | Right share | With a rate | Mean rate shown |",
            "|---|---|---|---|---|",
            *(
                f"| {colour} | {int(n)} | {_share(int(right), int(n))} | {int(rated)} "
                f"| {f'{total / rated:.1%}' if rated else '-'} |"
                for colour in COLOURS
                if (n := colours[colour][0]) or colour != "no colour"
                for _, right, rated, total in [colours[colour]]
            ),
            "",
            f"- calibration error: {error / measured:.4f} over {len(levels)} pattern levels shown ({measured} values); "
            f"values whose level's right share is below the rate shown: {above} of {measured} ({_share(above, measured)})"
            if measured
            else "- calibration error: - (no rate shown)",
            f"- false green: {wrong_green} of {int(green)} ({_share(wrong_green, int(green))}), exact one-sided 95% "
            f"upper bound {upper_bound(wrong_green, int(green)):.2%}"
            if green
            else "- false green: no green value",
            "- green lowered by rates: "
            + (", ".join(f"{why} {n}" for why, n in sorted(lowered.items(), key=lambda i: -i[1])) or "none"),
            f"- run warnings: {', '.join(f'{name} {warned[name]}' for name in (NO_RATES, INTERIM, FINGERPRINT_DIFFERS))}",
        ]
    }


AI_ENGINES = ("column_map", "text_ai", "vision_ai")


def ai_sections(rows: list[Row]) -> dict[str, list[str]]:
    """What the AI engines did: calls and cost by engine, which engine chose the values shown, why fields were sent
    to AI, and which answers code rejected."""
    documents = len(rows) or 1
    calls: dict[str, int] = defaultdict(int)
    used: dict[str, int] = defaultdict(int)
    cost: dict[str, object] = defaultdict(int)
    chosen: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    asked: dict[str, int] = defaultdict(int)
    rejected: dict[str, int] = defaultdict(int)
    for _, run, scores in rows:
        for task, n in run.ai_calls.items():
            calls[task] += n
            used[task] += 1
        for task, usd in run.ai_cost_usd.items():
            cost[task] += usd
        right = {s.field: s.outcome is Outcome.correct for s in scores}
        for name, field in run.fields.items():
            if name in run.custom:  # custom questions have their own section
                continue
            for c in field.candidates:
                if c.rejected_reason and c.engine.value in AI_ENGINES:
                    rejected[f"{c.engine.value}: {c.rejected_reason}"] += 1
            for step in field.path:
                if step.step.value in ("ai_text", "ai_vision") and step.detail and "(asked: " in step.detail:
                    asked[f"{step.step.value}: {step.detail.rsplit('(asked: ', 1)[1].rstrip(')')}"] += 1
            if field.value in (None, [], "UNKNOWN"):
                continue
            backing = next(
                (c for c in field.candidates if not c.rejected_reason and c.value == field.value), None
            )
            engine = backing.engine.value if backing else "unknown"
            chosen[engine][0] += 1
            chosen[engine][1] += right.get(name, False)
    given = sum(n for n, _ in chosen.values()) or 1
    return {
        "AI calls and cost": [
            "| Engine | Documents with a call | Calls | Calls per document | Cost | Cost per document |",
            "|---|---|---|---|---|---|",
            *(
                f"| {task} | {used[task]} | {calls[task]} | {calls[task] / documents:.2f} | ${cost[task]:.4f} "
                f"| ${cost[task] / documents:.5f} |"
                for task in sorted(calls)
            ),
        ],
        "Values shown, by the engine that chose them": [
            "| Engine | Values | Share | Right |",
            "|---|---|---|---|",
            *(
                f"| {engine} | {n} | {n / given:.1%} | {_share(good, n)} |"
                for engine, (n, good) in sorted(chosen.items(), key=lambda item: -item[1][0])
            ),
        ],
        "Why fields were sent to AI": [
            "| Step: reason | Fields |",
            "|---|---|",
            *(f"| {reason} | {n} |" for reason, n in sorted(asked.items(), key=lambda item: -item[1])),
        ],
        "AI answers rejected by code": [
            "| Engine: reason | Answers |",
            "|---|---|",
            *(f"| {reason} | {n} |" for reason, n in sorted(rejected.items(), key=lambda item: -item[1])),
        ],
    }


def classifier_section(
    rows: list[Row], unregistered: set[str] | frozenset[str] = frozenset()
) -> dict[str, list[str]]:
    """How well the classifier named each document's type: accuracy, how each type was chosen (and how often that
    choice was right), the confusions, files flagged as holding several documents, and the AI tie-break's cost. A
    document of an `unregistered` type (no schema describes it) is right when it came out unknown."""
    documents = len(rows)
    right = 0
    by: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    per_type: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    confused: dict[tuple[str, str], int] = defaultdict(int)
    several, calls, cost = 0, 0, 0
    wrong_by: dict[str, int] = defaultdict(int)  # wrong-type documents by how the type was chosen
    green_by: dict[str, int] = defaultdict(int)  # green values on them: measure skips a misclassified run
    for truth, run, _ in rows:
        found = run.classification
        got = (found.type or "unknown") if found else "not classified"
        how = found.by if found else "not classified"
        ok = got == ("unknown" if truth.document_type in unregistered else truth.document_type)
        right += ok
        by[how][0] += 1
        by[how][1] += ok
        per_type[truth.document_type][0] += 1
        per_type[truth.document_type][1] += ok
        if not ok:
            confused[(truth.document_type, got)] += 1
            wrong_by[how] += 1
            green_by[how] += sum(f.color is Color.green for f in run.fields.values())
        several += bool(found and "may_contain_several_documents" in found.warnings)
        calls += run.ai_calls.get("classify", 0)
        cost += run.ai_cost_usd.get("classify", 0)
    return {
        "Classifier": [
            f"- documents: {documents}, type right: {right} ({_share(right, documents)})",
            f"- decided by rules: {by['rules'][0]} ({_share(by['rules'][0], documents)})",
            f"- flagged as possibly several documents: {several}",
            f"- wrong-type documents: {sum(wrong_by.values())}"
            + (f" ({', '.join(f'{how} {n}' for how, n in sorted(wrong_by.items()))})" if wrong_by else "")
            + f", green values on them: {sum(green_by.values())} (rules decisions: {green_by['rules']})",
            f"- AI tie-break calls: {calls}, cost ${cost:.5f}",
            "",
            "| Chosen by | Documents | Share | Type right |",
            "|---|---|---|---|",
            *(
                f"| {how} | {n} | {_share(n, documents)} | {_share(good, n)} |"
                for how, (n, good) in sorted(by.items(), key=lambda item: -item[1][0])
            ),
            "",
            "| Type | Documents | Type right |",
            "|---|---|---|",
            *(f"| {name} | {n} | {_share(good, n)} |" for name, (n, good) in sorted(per_type.items())),
            "",
            "| Truth | Classified as | Documents |",
            "|---|---|---|",
            *(
                f"| {truth} | {got} | {n} |"
                for (truth, got), n in sorted(confused.items(), key=lambda item: (-item[1], item[0]))
            ),
        ]
    }


def _matches(truth_type: FieldType, truth_value: str, found: str) -> bool:
    """A drafted value equals a truth value, read as the truth's type (the drafted field may have another type)."""
    if truth_type is FieldType.text:
        return _canonical(FieldType.text, found) == _canonical(FieldType.text, truth_value)
    return normalize(truth_type, found) == truth_value


def draft_measures(
    rows: list[Row], schemas: dict[str, DocSchema], held_out: str | set[str] | None = None
) -> dict:
    """For documents run with --classify (and usually --hold-out): how often the type was unknown, whether a schema
    was drafted, and how much of the truth the drafted fields found.

    `held_out_green`: green values, under any schema (drafted or a registered type it was taken for), on documents
    whose true type was held out of the registry. It must be 0: nothing about an unregistered type is measured.

    value recall: of the truth's scalar values (not tables, not yes/no, present), the share equal, canonical by the
    truth's type, to the value of some drafted field. Yes/no is left out: any drafted YES would match any true YES.
    Every drafted value must have evidence (blocks and a quote); `without_evidence` counts those that do not."""
    held = {held_out} if isinstance(held_out, str) else set(held_out or ())
    found: dict = defaultdict(int)
    for truth, run, _ in rows:
        found["documents"] += 1
        found["cost"] += run.cost_usd
        if truth.document_type in held:
            found["held_out_documents"] += 1
            found["held_out_green"] += sum(f.color is Color.green for f in run.fields.values())
        found["draft_cost"] += run.ai_cost_usd.get("schema_draft", 0)
        unknown = run.classification is not None and run.classification.type is None
        drafted = run.schema_id.startswith("draft_")
        found["unknown"] += unknown
        found["drafted"] += drafted
        found["no_draft"] += unknown and not drafted
        schema = schemas.get(
            f"{truth.document_type}.v1"
        )  # None: an unregistered type, no scalar truth to recall
        wanted = [
            (spec.type, truth.fields[spec.name].value)
            for spec in (schema.fields if schema else [])
            if spec.type not in (FieldType.table, FieldType.yes_no)
            and spec.name in truth.fields
            and isinstance(truth.fields[spec.name].value, str)
        ]
        values = [
            f
            for name, f in (run.fields.items() if drafted else [])
            if name not in run.custom and isinstance(f.value, str) and f.value != "UNKNOWN"
        ]
        found["truth_values"] += len(wanted)
        found["truth_values_drafted"] += len(wanted) if drafted else 0
        found["recalled"] += sum(any(_matches(t, v, f.value) for f in values) for t, v in wanted)
        if drafted:
            found["fields"] += len(run.fields) - len(run.custom)
            found["values"] += len(values)
            found["green"] += sum(f.color is Color.green for f in values)
            found["without_evidence"] += sum(
                not any(e.block_ids and e.quote for e in f.evidence) for f in values
            )
    return dict(found)


def draft_row(name: str, m: dict) -> str:
    drafted = m.get("drafted", 0)
    documents = m.get("documents", 0)
    return (
        f"| {name} | {documents} | {m.get('unknown', 0)} ({_share(m.get('unknown', 0), documents)}) "
        f"| {drafted} | {_share(m.get('recalled', 0), m.get('truth_values', 0))} "
        f"| {_share(m.get('recalled', 0), m.get('truth_values_drafted', 0))} | {m.get('without_evidence', 0)} "
        f"| {m.get('green', 0)} | {m.get('held_out_green', 0) if m.get('held_out_documents') else '-'} "
        f"| {m.get('fields', 0) / drafted if drafted else 0:.1f} "
        f"| {m.get('values', 0) / drafted if drafted else 0:.1f} "
        f"| ${m.get('cost', 0) / documents if documents else 0:.5f} |"
    )


DRAFT_HEADER = [
    "| | Documents | Said unknown | Drafted | Value recall (all) | Value recall (drafted) | Values without evidence "
    "| Green | Green on held-out documents, any schema | Fields per draft | Values per draft | Cost per document |",
    "|---|---|---|---|---|---|---|---|---|---|---|---|",
]


def drafted_section(
    rows: list[Row], schemas: dict[str, DocSchema], held_out: str | None = None
) -> dict[str, list[str]]:
    groups: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        groups[row[0].document_type].append(row)
    every = draft_measures(rows, schemas, held_out)
    return {
        "Unknown documents and drafted schemas": [
            "- value recall: the share of the truth's scalar values (not tables or yes/no) equal to the value of "
            "some drafted field, canonical by the truth's type; 'all' counts every document, 'drafted' only those "
            "that got a draft; 'green on held-out documents' counts green values under any schema on documents "
            "of the held-out type (it must be 0)",
            f"- no usable draft: {every.get('no_draft', 0)}; schema draft calls cost "
            f"${every.get('draft_cost', 0):.5f}",
            "",
            *DRAFT_HEADER,
            draft_row("all", every),
            *(draft_row(name, draft_measures(g, schemas, held_out)) for name, g in sorted(groups.items())),
        ]
    }


def question_measures(rows: list[Row], asked: dict[str, list[tuple[FieldSpec, str]]]) -> dict:
    """Custom questions scored against their answer field's truth (`asked`: type -> [(question, answer_field)], in the
    order each run asked them). right: the answer equals the truth, read as the question's type, or both are absent;
    `with_quote`: answers whose evidence has a line and a quote. A question the run never answered (the document
    was rejected, misclassified or got no usable draft, so it has no answer field) counts as missed, even when the
    truth is absent: no answer was given. A question whose answer field the truth leaves out (a real set's label not
    given) is asked but not scored: `questions` counts every question asked, `scored` those with a truth."""
    found: dict = defaultdict(int)
    for truth, run, _ in rows:
        found["cost"] += run.ai_cost_usd.get("custom_question", 0)
        found["documents"] += 1
        for k, (question, answer_field) in enumerate(asked.get(truth.document_type, [])):
            name = run.custom[k] if k < len(run.custom) else None
            result = run.fields.get(name) if name and not run.error else None
            value = result.value if result else None
            found["questions"] += 1
            if value not in (None, [], "UNKNOWN"):
                found["answered"] += 1
                found["with_quote"] += any(e.block_ids and e.quote for e in result.evidence)
            colour = result.color.value if result and result.color else "not read"
            found[f"colour:{colour}"] += 1
            if answer_field not in truth.fields:
                found["not_labelled"] += 1
                continue
            found["scored"] += 1
            if result is None:
                outcome = Outcome.missed
            else:
                outcome = compare_field(question, truth.fields[answer_field].value, value).outcome
            found[outcome.value] += 1
            found["right"] += outcome in GOOD
    return dict(found)


def question_row(name: str, m: dict) -> str:
    q = m.get("scored", 0)
    colours = " | ".join(str(m.get(f"colour:{c}", 0)) for c in ("green", "yellow", "red", "not read"))
    return (
        f"| {name} | {m.get('questions', 0)} | {m.get('not_labelled', 0)} | {m.get('answered', 0)} "
        f"| {_share(m.get('right', 0), q)} | {m.get('correct', 0)} "
        f"| {m.get('correct_absent', 0)} | {m.get('wrong', 0)} | {m.get('invented', 0)} | {m.get('missed', 0)} "
        f"| {colours} | {m.get('with_quote', 0)} of {m.get('answered', 0)} "
        f"| ${m.get('cost', 0) / m['documents'] if m.get('documents') else 0:.5f} |"
    )


def questions_section(rows: list[Row], asked: dict[str, list[tuple[FieldSpec, str]]]) -> dict[str, list[str]]:
    groups: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        groups[row[0].document_type].append(row)
    return {
        "Custom questions": [
            "- each question is scored against its answer field's truth, read as the question's type; right = the "
            "same value, or both absent (null or UNKNOWN)",
            "- every answer is at most yellow (custom questions are not measured); the schema's own fields are scored "
            "above, unchanged by the questions",
            "",
            "- a question whose answer field the truth leaves out (not labelled) is asked but not scored; accuracy "
            "is over the scored questions, and answered, with quote and the colours count every question asked",
            "",
            "| | Questions | Not labelled | Answered | Accuracy | Right | Right absent | Wrong | Invented | Missed "
            "| Green | Yellow | Red | Not read | With line and quote | Question cost per document |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
            question_row("all", question_measures(rows, asked)),
            *(question_row(name, question_measures(g, asked)) for name, g in sorted(groups.items())),
        ]
    }


def cross_file_rows(rows: list[Row]) -> tuple[list[Row], list]:
    """Cross-file checks over each truth household's runs (after rates): the rows with their runs updated (values,
    and so scores, unchanged) in the same order, and every link tried."""
    from docparser.checks.crossfile import cross_file

    households: dict[str, list[int]] = defaultdict(list)
    for n, (truth, _, _) in enumerate(rows):
        households[truth.household].append(n)
    updated, found = list(rows), []
    for members in households.values():
        links, runs = cross_file([rows[n][1] for n in members])
        found += links
        for n, run in zip(members, runs, strict=True):
            updated[n] = (rows[n][0], run, rows[n][2])
    return updated, found


def _truth_links(rows: list[Row]) -> dict[tuple[str, str], bool]:
    """(check, source document id) -> whether the truth values match, for every link the truth tries."""
    from docparser.checks.crossfile import BANK, LINKS, match, source_of, statement_of

    households: dict[str, list[Truth]] = defaultdict(list)
    for truth, _, _ in rows:
        households[truth.household].append(truth)
    outcome: dict[tuple[str, str], bool] = {}
    for truths in households.values():
        values = {t.document_id: {k: f.value for k, f in t.fields.items()} for t in truths}
        statements = [
            s
            for t in truths
            if t.document_type == BANK
            if (s := statement_of(t.document_id, values[t.document_id])) is not None
        ]
        for check, link in LINKS.items():
            sources = [
                s
                for t in truths
                if t.document_type == link.kind
                if (s := source_of(t.document_id, check, values[t.document_id])) is not None
            ]
            for source, row, _ in match(check, sources, statements):
                outcome[check, source.document] = row is not None
    return outcome


def cross_file_section(rows: list[Row], found: list) -> dict[str, list[str]]:
    """Per check: links tried on the values read, matched, unmatched; unmatched where the truth values do not match
    either (a real disagreement, such as a planted wrong net pay) or where the truth does not try the link; matched
    where the truth does not match; and the links the truth tries, with how many of them the run tried."""
    from docparser.checks.crossfile import LINKS

    truth = _truth_links(rows)
    lines = [
        "| Check | Tried | Matched | Unmatched | Unmatched, truth also unmatched | Unmatched, truth not tried "
        "| Matched, truth unmatched | Truth links (matched) | Truth links tried by the run |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for check in LINKS:
        mine = [f for f in found if f.check == check]
        unmatched = [f for f in mine if not f.passed]
        tried = {f.source[0] for f in mine}
        expected = {doc: ok for (c, doc), ok in truth.items() if c == check}
        lines.append(
            f"| {check} | {len(mine)} | {len(mine) - len(unmatched)} | {len(unmatched)} "
            f"| {sum(expected.get(f.source[0]) is False for f in unmatched)} "
            f"| {sum(f.source[0] not in expected for f in unmatched)} "
            f"| {sum(expected.get(f.source[0]) is False for f in mine if f.passed)} "
            f"| {len(expected)} ({sum(expected.values())}) | {len(tried & set(expected))} |"
        )
    return {"Cross-file checks": lines}
