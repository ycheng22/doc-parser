"""Turn engine candidates into one result per field: verify evidence, group equal values, let the checks choose
when readings differ, then colour each value and record its path.
"""

import itertools
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation

from docparser.checks.library import absent_parts, run_checks
from docparser.checks.signatures import EQUALITIES, WARN_ONLY, fails, warns
from docparser.contracts.candidate import Candidate, Engine
from docparser.contracts.document import Block, BlockKind, CanonicalDocument, Origin
from docparser.contracts.result import CheckResult, Color, FieldResult, PathStep, Reason, Step
from docparser.contracts.values import FieldType, Value, normalize
from docparser.engines.base import EngineRun
from docparser.evaluation.compare import _canonical
from docparser.registry.model import DocSchema, FieldSpec
from docparser.resolve.colors import color_for
from docparser.resolve.escalate import agree
from docparser.resolve.patterns import pattern_levels

MAX_COMBINATIONS = 256
CODE = {Engine.native, Engine.rules, Engine.column_map}


def needs_ocr_pages(document: CanonicalDocument) -> list[int]:
    return [int(w.split(":")[1]) for w in document.warnings if w.startswith("needs_ocr:")]


def pages_with(document: CanonicalDocument, prefix: str) -> list[int]:
    return [int(w.split(":")[1]) for w in document.warnings if w.startswith(f"{prefix}:")]


def ocr_step(document: CanonicalDocument, unread: list[int]) -> PathStep:
    """Which pages OCR read, with which engine and how sure it was; which it could not read, and why."""
    read = pages_with(document, "ocr")
    if not read and not unread:
        return PathStep(step=Step.ocr, status="skipped", detail="text is native")
    parts = []
    if read:
        scores = sorted(
            b.ocr_score for b in document.blocks if b.kind is BlockKind.word and b.ocr_score is not None
        )
        median = f", median word score {scores[len(scores) // 2]:.2f}" if scores else ""
        parts.append(f"read pages {read} with {document.parser_versions.get('ocr', 'OCR')}{median}")
        if low := pages_with(document, "low_ocr"):
            parts.append(f"low scores on pages {low}")
        if empty := pages_with(document, "no_text_found"):
            parts.append(f"no text found on pages {empty}")
    if unread:
        parts.append(f"pages {unread} not read (OCR off or its page or time limit reached)")
    return PathStep(
        step=Step.ocr, status="failed" if unread and not read else "used", detail="; ".join(parts)
    )


ANY_YEAR = (date(2000, 1, 1), date(2000, 12, 31))  # a leap year, so any printed month and day reads


def _readings(field_type: FieldType, text: str, period: tuple[date, date] | None = None) -> set[str]:
    """Every value a run of up to five words in the text reads as, with and without its sign."""
    tokens = text.split()
    found = set()
    for start in range(len(tokens)):
        for size in range(1, 6):
            if start + size > len(tokens):
                break
            value = normalize(
                field_type, " ".join(tokens[start : start + size]).strip(" ,;:()"), period=period
            )
            if value is None:
                value = normalize(field_type, " ".join(tokens[start : start + size]), period=period)
            if value is not None:
                found.add(value.lstrip("-") if field_type is FieldType.money else value)
    return found


def _holds(field_type: FieldType, value: str | None, texts: list[str]) -> bool:
    if value is None:
        return True
    if field_type is FieldType.text:
        joined = " ".join(" ".join(texts).split()).casefold()
        return " ".join(value.split()).casefold() in joined
    wanted = value.lstrip("-") if field_type is FieldType.money else value
    return any(wanted in _readings(field_type, text) for text in texts) or wanted in _readings(
        field_type, " ".join(texts)
    )


def evidence_holds(candidate: Candidate, document: CanonicalDocument, spec: FieldSpec | None = None) -> bool:
    """The evidence names visible blocks of this document, and their text contains the value. A yes/no answer is a
    reading of meaning, so its blocks need only exist and be visible; UNKNOWN may cite nothing."""
    blocks = {b.id: b for b in document.blocks}
    cited: list[Block] = [blocks[i] for e in candidate.evidence for i in e.block_ids if i in blocks]
    named = [i for e in candidate.evidence for i in e.block_ids]
    if candidate.engine is Engine.vision_ai:  # a place on a page, read from the image: no text to contain it
        places = [e.location for e in candidate.evidence if e.location is not None]
        return (
            bool(places)
            and all(p.kind == "page_box" and 1 <= p.page <= document.pages for p in places)
            and len(cited) == len(named)
            and not any(b.hidden for b in cited)
        )
    if spec is not None and spec.type is FieldType.yes_no and candidate.value == "UNKNOWN" and not named:
        return True
    if not named or len(cited) != len(named) or any(b.hidden for b in cited):
        return False
    if spec is not None and spec.type is FieldType.yes_no:
        return candidate.value in {"YES", "NO", "UNKNOWN"}
    texts = [b.text for b in cited] + [b.value for b in cited if b.value]
    if spec is None or spec.type is not FieldType.table:
        field_type = spec.type if spec else FieldType.text
        if spec is not None and spec.pattern and isinstance(candidate.value, str):
            return candidate.value in " ".join(texts)
        return _holds(field_type, candidate.value if isinstance(candidate.value, str) else None, texts)
    pool = {c.name: set() for c in spec.columns}
    for column in spec.columns:
        for text in texts:
            pool[column.name] |= _readings(column.type, text) if column.type is not FieldType.text else set()
    joined = " ".join(" ".join(texts).split()).casefold()
    month_days = {d[5:] for text in texts for d in _readings(FieldType.date, text, ANY_YEAR)}
    for row in candidate.value or []:
        for column in spec.columns:
            value = row.get(column.name)
            if value is None:
                return False
            if column.type is FieldType.text:
                if " ".join(value.split()).casefold() not in joined:
                    return False
            elif column.type is FieldType.date:
                if value[5:] not in month_days:
                    return False  # the year may come from the period; the month and day must be printed
            elif (value.lstrip("-") if column.type is FieldType.money else value) not in pool[column.name]:
                return False
    return True


def _key(spec: FieldSpec, value: Value) -> object:
    if isinstance(value, list):
        return tuple(
            sorted(tuple(_canonical(c.type, row.get(c.name)) for c in spec.columns) for row in value)
        )
    return _canonical(spec.type, value)


def resolve(document: CanonicalDocument, schema: DocSchema, runs: list[EngineRun]) -> dict[str, FieldResult]:
    ocr_pages = needs_ocr_pages(document)
    text = " ".join(b.text for b in document.blocks)
    candidates: dict[str, list[Candidate]] = {f.name: [] for f in schema.fields}
    for run in runs:
        for found in run.candidates:
            spec = schema.field(found.field)
            if not found.rejected_reason and not evidence_holds(found, document, spec):
                found = found.model_copy(update={"rejected_reason": "evidence does not contain the value"})
            candidates[found.field].append(found)

    options: dict[str, list[Value]] = {}
    for spec in schema.fields:
        groups: Counter = Counter()
        first: dict[object, Value] = {}
        for found in candidates[spec.name]:
            if found.rejected_reason:
                continue
            key = _key(spec, found.value)
            groups[key] += 1
            first.setdefault(key, found.value)
        options[spec.name] = [first[k] for k, _ in groups.most_common()]
    table_rule = _vision_tables(document, schema, candidates, options)

    chosen, settled, conflict = _choose(schema, options, text)
    values = {name: value for name, value in chosen.items()}
    by_id = {b.id: b for b in document.blocks}
    low_pages = set(pages_with(document, "low_ocr"))

    def cited(name: str) -> list[Block]:
        spec, picked = schema.field(name), chosen.get(name)
        found = next(
            (
                c
                for c in candidates[name]
                if not c.rejected_reason and _key(spec, c.value) == _key(spec, picked)
            ),
            None,
        )
        return [by_id[i] for e in (found.evidence if found else []) for i in e.block_ids if i in by_id]

    ocr_blocks = {name: [b for b in cited(name) if b.origin is Origin.ocr] for name in chosen}
    on_ocr = {name for name, found in ocr_blocks.items() if found}
    on_low = {name for name, found in ocr_blocks.items() if any(b.location.page in low_pages for b in found)}
    cited_ids = {name: {b.id for b in cited(name)} for name in chosen}

    def parts(name: str) -> int:
        value = values.get(name)
        if isinstance(value, list):
            return len(value)  # each row is a part
        try:
            return int(value is not None and Decimal(value) != 0)
        except (InvalidOperation, TypeError):
            return 0

    def pins(check: CheckResult) -> bool:
        """An equality confirms only when it ties independent readings. Two of its inputs citing the same block are
        one reading. One non-zero part against its total ("subtotal = total" when tax and tip are absent) only shows
        two strings read alike, and OCR misreads the same glyphs the same way: on OCR text it confirms nothing."""
        names = [n for n in check.fields if cited_ids.get(n)]
        if any(cited_ids[a] & cited_ids[b] for a, b in itertools.combinations(names, 2)):
            return False
        return not (sum(parts(n) for n in check.fields) <= 2 and set(check.fields) & on_ocr)

    # vision agreeing with OCR, or text AI with code on native text: two readings of the same print
    agreement = {
        spec.name: agree(spec, chosen.get(spec.name), candidates[spec.name], document)
        for spec in schema.fields
    }
    zero = absent_parts(schema, values, text) if not ocr_pages else frozenset()
    checks = run_checks(schema, values, zero)
    # text AI searched every visible line for these and found nothing; a field a check needs is never called absent,
    # and nothing is called absent unless every page was read from a native text layer
    absent = (
        {f for run in runs if run.engine is Engine.text_ai for f in run.absent} - needed_fields(schema)
        if all_native(document, runs)
        else set()
    )
    results = {}
    for spec in schema.fields:
        mine = [c for c in checks if spec.name in c.fields]
        inputs = {f for c in mine if fails(c) for f in c.fields}
        warned = any(warns(c) for c in mine)  # at most yellow, never red
        # one reading per input, of a single value: a table reading or an assumed zero may itself be incomplete
        # and read by code or confirmed by two readings: one AI reading cannot tell a misread from a wrong document
        unambiguous = all(
            len(options.get(f, [])) <= 1
            and schema.field(f).type is not FieldType.table
            and f not in zero
            and (agreement[f] or any(c.engine in CODE for c in candidates[f] if not c.rejected_reason))
            for f in inputs
        )
        # green only from an equality that pins the value, over inputs whose readings agree
        confirming = any(
            c.passed
            and c.exact
            and c.check in EQUALITIES
            and not set(c.fields) & (conflict | on_low)
            and pins(c)
            for c in mine
        ) and not (
            spec.type is FieldType.table and spec.name in on_ocr
        )  # a sum confirms amounts, not descriptions
        read = bool(options[spec.name])
        picked = chosen.get(spec.name)
        accepted = [c for c in candidates[spec.name] if not c.rejected_reason]
        # green from agreement: two independent readings of the value, none against it, no failing check, nothing
        # on a page OCR read poorly; a table read by OCR waits for the vision table rule
        agreed = (
            read
            and len(options[spec.name]) == 1
            and agreement[spec.name]
            and not any(not c.passed for c in mine)
            and spec.name not in on_low
            and not (spec.type is FieldType.table and spec.name in on_ocr)
        )
        capped = bool(accepted) and (
            (spec.type is FieldType.yes_no and all(c.engine is Engine.text_ai for c in accepted))
            or all(c.engine is Engine.vision_ai for c in accepted)
            or picked == "UNKNOWN"
        )
        color, reason = color_for(
            read=read,
            conflict=spec.name in conflict,
            settled=spec.name in settled,
            checks=mine,
            confirming=confirming or agreed,
            unambiguous_inputs=unambiguous,
            needs_ocr=bool(ocr_pages),
            inputs_on_ocr=any(f in on_ocr and not agreement[f] for f in inputs),
            absent=not candidates[spec.name] and spec.name in absent,  # no engine saw it, not even rejected
        )
        if spec.name in table_rule and color is not Color.red:
            # vision and OCR read the same amounts and dates: green only when every description agrees as well and
            # an equality confirms the amounts
            pinned = any(
                c.passed
                and c.exact
                and c.check in EQUALITIES
                and not set(c.fields) & (conflict | on_low)
                and pins(c)
                for c in mine
            )
            green = table_rule[spec.name] and pinned and not ocr_pages and not warned
            color, reason = (Color.green, Reason.confirmed) if green else (Color.yellow, Reason.likely)
        if capped and color is Color.green:
            color, reason = Color.yellow, Reason.likely
        backing = next(
            (
                c
                for c in candidates[spec.name]
                if not c.rejected_reason and _key(spec, c.value) == _key(spec, picked)
            ),
            None,
        )
        raw = backing.raw if backing else None
        results[spec.name] = FieldResult(
            field=spec.name,
            type=spec.type,
            value=picked,
            raw=raw,
            color=color,
            reason=reason,
            candidates=candidates[spec.name],
            path=_path(spec, runs, candidates[spec.name], mine, ocr_pages, document, agreement),
            checks=mine,
            evidence=backing.evidence if backing else [],
        )
    return results


def _vision_tables(
    document: CanonicalDocument,
    schema: DocSchema,
    candidates: dict[str, list[Candidate]],
    options: dict[str, list[Value]],
) -> dict[str, bool]:
    """Tables read by OCR where vision agrees on every money and date cell, row for row. Vision's reading is chosen,
    because it reads text in context, and the OCR reading no longer counts as disagreeing. The value says whether
    every text cell agrees too."""
    by_id = {b.id: b for b in document.blocks}
    found = {}
    for spec in schema.fields:
        if spec.type is not FieldType.table:
            continue
        accepted = [c for c in candidates[spec.name] if not c.rejected_reason]
        seen = [c for c in accepted if c.engine is Engine.vision_ai]
        ocr = [
            c
            for c in accepted
            if c.engine is not Engine.vision_ai
            and any(by_id[i].origin is Origin.ocr for e in c.evidence for i in e.block_ids if i in by_id)
        ]
        if not seen or not ocr or not isinstance(seen[0].value, list):
            continue
        numbers = [c for c in spec.columns if c.type in {FieldType.money, FieldType.date}]

        def amounts(rows: list, numbers: list = numbers) -> list:
            return [tuple(_canonical(c.type, row.get(c.name)) for c in numbers) for row in rows]

        if all(isinstance(c.value, list) and amounts(c.value) == amounts(seen[0].value) for c in ocr):
            found[spec.name] = all(_key(spec, c.value) == _key(spec, seen[0].value) for c in ocr)
            options[spec.name] = [seen[0].value]
    return found


def _choose(
    schema: DocSchema, options: dict[str, list[Value]], text: str
) -> tuple[dict[str, Value], set[str], set[str]]:
    """The value for each field. Where readings differ, the one combination that makes every check pass wins;
    with none or several, the fields stay in conflict and show their most frequent reading."""
    chosen = {name: (found[0] if found else None) for name, found in options.items()}
    many = [name for name, found in options.items() if len(found) > 1]
    if not many:
        return chosen, set(), set()
    checked = _check_fields(schema)
    decidable = [name for name in many if name in checked]
    combos = list(itertools.islice(itertools.product(*(options[n] for n in decidable)), MAX_COMBINATIONS))
    passing = []
    for combo in combos:
        trial = dict(chosen) | dict(zip(decidable, combo, strict=True))
        results = [  # a warn-only check, or one that could not judge its inputs, does not choose
            r
            for r in run_checks(schema, trial, absent_parts(schema, trial, text))
            if r.check not in WARN_ONLY and not r.warn
        ]
        covered = {f for r in results for f in r.fields}
        if results and all(r.passed for r in results) and set(decidable) <= covered:
            passing.append(trial)
    if len(passing) == 1:
        settled = set(decidable)
        return passing[0], settled, set(many) - settled
    return chosen, set(), set(many)


# page warnings: OCR read the page, or nothing did
NOT_NATIVE = ("ocr:", "needs_ocr:", "low_ocr:", "no_text_found:")


def all_native(document: CanonicalDocument, runs: list[EngineRun]) -> bool:
    """Grey (not in document) needs every page read from a native text layer: no block OCR read, no page OCR read or
    left unread (whatever its score), and no field sent to vision. A page read by OCR or vision may hold the value
    misread or unread, so its absence is not shown. The vision clause is belt and braces: today a field goes to vision
    only from OCR text (resolve/escalate.py), which the OCR clauses already exclude; it is kept so a later route to
    vision cannot bring grey back on a page vision read."""
    return (
        all(b.origin is Origin.native for b in document.blocks)
        and not any(w.startswith(NOT_NATIVE) for w in document.warnings)
        and not any(run.engine is Engine.vision_ai and (run.asked or run.candidates) for run in runs)
    )


def needed_fields(schema: DocSchema) -> set[str]:
    """Fields some check presumes the document has: every field a check names, except a part the check may count
    as zero when absent (sum_equals' zero_if_absent)."""
    found = set()
    for check in schema.checks:
        zero = set(check.args.get("zero_if_absent", []))
        for key, value in check.args.items():
            if key == "zero_if_absent":
                continue
            for reference in [value] if isinstance(value, str) else value:
                if reference not in zero:
                    found.add(reference.partition(".")[0])
    return found


def _check_fields(schema: DocSchema) -> set[str]:
    found = set()
    for check in schema.checks:
        if check.use in WARN_ONLY:
            continue
        for value in check.args.values():
            for reference in [value] if isinstance(value, str) else value:
                found.add(reference.partition(".")[0])
    return found


def _path(
    spec: FieldSpec,
    runs: list[EngineRun],
    candidates: list[Candidate],
    checks: list[CheckResult],
    ocr_pages: list[int],
    document: CanonicalDocument,
    agreement: dict[str, bool],
) -> list[PathStep]:
    by_engine = {run.engine: run for run in runs}

    def engine_step(step: Step, engine: Engine) -> PathStep:
        run = by_engine.get(engine)
        if run is None:
            return PathStep(step=step, status="skipped", detail="not run")
        mine = [c for c in candidates if c.engine is engine]
        if mine and any(not c.rejected_reason for c in mine):
            return PathStep(step=step, status="used", detail=f"{len(mine)} reading(s)")
        if mine:
            return PathStep(step=step, status="failed", detail="evidence did not contain the value")
        reason = next((n.split(": ", 1)[1] for n in run.notes if n.startswith(f"{engine.value}: not ")), None)
        if reason:
            return PathStep(step=step, status="skipped", detail=reason)
        if spec.semantic:
            return PathStep(step=step, status="skipped", detail="a question of meaning: starts at AI")
        why = next(
            (n.split(": ", 1)[1] for n in run.notes if n.startswith(f"{engine.value}: {spec.name} ")), None
        )
        return PathStep(
            step=step, status="failed", detail=f"no value found: {why}" if why else "no value found"
        )

    def ai_step(step: Step, engine: Engine) -> PathStep:
        """used: model, prompt and cost; skipped: why the field was not asked; failed: the call's or answer's fault."""
        run = by_engine.get(engine)
        if run is None:
            return PathStep(step=step, status="skipped", detail="AI off")
        found = _ai_step(step, engine, run)
        why = run.asked.get(spec.name)
        if why and found.status != "skipped":
            found = found.model_copy(update={"detail": f"{found.detail} (asked: {why})"})
        return found

    def _ai_step(step: Step, engine: Engine, run: EngineRun) -> PathStep:
        mine = [c for c in candidates if c.engine is engine]
        accepted = [c for c in mine if not c.rejected_reason]
        if accepted:
            cost = sum((c.cost_usd for c in accepted), Decimal(0))
            first = accepted[0]
            return PathStep(
                step=step, status="used", detail=f"{first.model} {first.prompt_version}, ${cost:.5f}"
            )
        if mine:
            reasons = sorted({c.rejected_reason for c in mine if c.rejected_reason})
            return PathStep(step=step, status="failed", detail=f"answer rejected: {'; '.join(reasons)}")
        if spec.name in run.skipped:
            return PathStep(step=step, status="skipped", detail=run.skipped[spec.name])
        prefix = f"{engine.value}: {spec.name} "
        why = next((n.removeprefix(prefix) for n in run.notes if n.startswith(prefix)), None)
        if why is None:
            why = next(
                (n.split(": ", 2)[2] for n in run.notes if n.startswith(f"{engine.value}: failed: ")), None
            )
        return PathStep(step=step, status="failed", detail=why or "no value found")

    ocr = ocr_step(document, ocr_pages)
    if checks:
        failed = [c.check for c in checks if fails(c)]
        status = "failed" if failed else "used"

        def outcome(check: CheckResult) -> str:
            return "passed" if check.passed else "warns" if warns(check) else "failed"

        def readings(check: CheckResult) -> str:
            if check.passed or warns(check):
                return ""
            two = all(agreement.get(f, False) for f in check.fields)
            return " (inputs confirmed by two readings)" if two else " (one reading)"

        detail = "; ".join(f"{c.check} {outcome(c)}: {c.detail}{readings(c)}" for c in checks)
    else:
        status, detail = "skipped", "no check covers this field, or an input was not read"
    return [
        engine_step(Step.native, Engine.native),
        ocr,
        engine_step(Step.rules, Engine.rules),
        ai_step(Step.column_map, Engine.column_map),
        ai_step(Step.ai_text, Engine.text_ai),
        ai_step(Step.ai_vision, Engine.vision_ai),
        PathStep(step=Step.checks, status=status, detail=detail),
    ]


def at_most_yellow(result: FieldResult, reasons: list[str]) -> FieldResult:
    """Hold one field to at most yellow (spec 6.7: never green without measurement). A green value turns yellow;
    grey (absence is a claim too) turns to no colour; red stays red. The path ends with a cap step naming every
    reason, and says whether it lowered the colour."""
    if not reasons:
        return result
    lowered = result.color in (Color.green, Color.grey)
    was = f" (was {result.color.value})" if lowered and result.color else ""
    detail = "at most yellow: " + "; ".join(reasons) + was
    step = PathStep(step=Step.cap, status="used" if lowered else "skipped", detail=detail)
    update: dict = {"path": [*result.path, step]}
    if result.color is Color.green:
        update |= {"color": Color.yellow, "reason": Reason.likely}
    elif result.color is Color.grey:
        update |= {"color": None, "reason": None}
    return result.model_copy(update=update)


def finish(
    fields: dict[str, FieldResult],
    first: PathStep,
    reasons: list[str],
    document: CanonicalDocument,
    field_reasons: dict[str, list[str]] | None = None,
) -> dict[str, FieldResult]:
    """The last step of a run, after every engine: `first` (the classify step) opens every path, and each field is
    held to at most yellow for the document's `reasons` plus its own `field_reasons`. Applied once at the end, so
    escalation to AI still sees the uncapped colours and asks no more than it would with the type given. A field the
    cap did not touch gets its evidence pattern (resolve/patterns.py); a capped one is not measured: []."""
    own = field_reasons or {}
    done = {}
    for name, result in fields.items():
        held = [*reasons, *own.get(name, [])]
        result = at_most_yellow(result.model_copy(update={"path": [first, *result.path]}), held)
        pattern = [] if held else pattern_levels(result, document)
        done[name] = result.model_copy(update={"pattern": pattern})
    return done
