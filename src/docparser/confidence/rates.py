"""Measured rates (spec 6.9): the exact lower bound of how often values with an evidence pattern were right.

A rates file (config/rates.json, built by `docparser calibrate` from calibration runs) holds, for every pattern level
(resolve/patterns.py), how many values were right out of how many, and the fingerprint of what made them: schema,
prompt and model versions, hashes of the schema files, the prompt text and the engine code, and the system. It holds no document text. `apply_rates` runs last in the pipeline: each
measurable value gets the lowest lower bound among its pattern levels with enough examples (so a broad level cannot
show a higher rate than a narrower one measured as weaker), and a green value is lowered to yellow when that bound is
under the green threshold, when no level has enough examples, when the rates were made with other versions, or when
there are no rates at all. Nothing else changes colour: yellow, red and grey stay as they
are, and only lose their percentage when there is none to show.
"""

import hashlib
import json
import math
import os
from decimal import ROUND_FLOOR, Decimal
from functools import cache, lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ValidationError, field_validator

from docparser.contracts.base import Model
from docparser.contracts.result import Color, Confidence, FieldResult, PathStep, Reason, RunResult, Step
from docparser.evaluation.compare import Outcome

ROOT = Path(__file__).parents[3]
RATES = ROOT / "config" / "rates.json"
THRESHOLDS = ROOT / "config" / "confidence.yaml"
NO_RATES = "no_rates"  # run warning: no rates file, so no percentages and no green
INTERIM = "interim_colours"  # run warning: --rates none, the colours before measurement
FINGERPRINT_DIFFERS = "rates_fingerprint_differs"  # run warning prefix: rates made with other versions
RatesChoice = Literal["default", "interim"]  # default: config/rates.json if present; interim: --rates none


def _log_tail(right: int, total: int, p: float) -> float:
    """log P(X >= right) for X ~ Binomial(total, p), with 0 < p <= right / total. The terms from k = right on never
    grow there (the mode is at or below `right`), so they are summed relative to the first, by the ratio recurrence
    t(k+1) = t(k) * (total - k) / (k + 1) * p / (1 - p), stopping once they no longer change the sum."""
    log_p, log_q = math.log(p), math.log1p(-p)
    first = (
        math.lgamma(total + 1)
        - math.lgamma(right + 1)
        - math.lgamma(total - right + 1)
        + right * log_p
        + (total - right) * log_q
    )
    odds, term, total_sum = p / (1.0 - p), 1.0, 1.0
    for k in range(right, total):
        term *= (total - k) / (k + 1) * odds
        total_sum += term
        if term < total_sum * 1e-17:
            break
    return first + math.log(total_sum)


@cache
def lower_bound(right: int, total: int, confidence: float = 0.95) -> float:
    """The exact one-sided Clopper-Pearson lower bound on the right share: the p at which `right` or more right out of
    `total` has probability 1 - confidence. 0.0 when total == 0 or nothing was right. Found by bisection to 1e-10 (34
    steps) on a log-space tail; all right has the closed form (1 - confidence) ** (1 / total). Cached per call."""
    if total <= 0 or right <= 0:
        return 0.0
    alpha = 1.0 - confidence
    if right >= total:
        return alpha ** (1.0 / total)
    log_alpha = math.log(alpha)
    low, high = 0.0, right / total
    while high - low > 1e-10:
        middle = (low + high) / 2
        if _log_tail(right, total, middle) < log_alpha:
            low = middle
        else:
            high = middle
    return low


def upper_bound(part: int, total: int, confidence: float = 0.95) -> float:
    """The exact one-sided upper bound on the share `part / total`; 1.0 when total == 0."""
    return 1.0 - lower_bound(total - part, total, confidence) if total > 0 else 1.0


class Thresholds(Model):
    """config/confidence.yaml"""

    confidence: float  # of the one-sided lower bound
    green_lower_bound: float  # green needs a lower bound at least this high
    min_support: int  # a pattern level is used only with at least this many examples


def _stamp(path: Path) -> int | None:
    """The file's modification time (ns), None when it is missing: a cache key, so a changed file is read again."""
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


@lru_cache(maxsize=8)
def _thresholds(path: Path, stamp: int | None) -> Thresholds:
    return Thresholds.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_thresholds(path: Path = THRESHOLDS) -> Thresholds:
    """config/confidence.yaml, read again whenever the file changes (a running service sees new thresholds)."""
    return _thresholds(path, _stamp(path))


class Rates(Model):
    """A rates file: no document text, only pattern levels, counts, versions and run folder names."""

    fingerprint: dict[str, str]  # schema:<id> -> v<n>, prompt:<name> -> v<n>, model, system
    counts: dict[str, tuple[int, int]]  # pattern level -> (right, total)
    runs: list[str] = []  # the calibration run folders it was built from

    @field_validator("counts")
    @classmethod
    def _counts_possible(cls, counts: dict[str, tuple[int, int]]) -> dict[str, tuple[int, int]]:
        bad = sum(not 0 <= right <= total for right, total in counts.values())
        if bad:
            raise ValueError(f"{bad} of {len(counts)} pattern levels have counts outside 0 <= right <= total")
        return counts


def read_rates(path: Path) -> Rates:
    """A rates file; ValueError with a short reason when it is not one (bad JSON, a missing key, impossible counts)."""
    try:
        return Rates.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as error:
        reasons = [
            f"{'.'.join(map(str, e['loc'][:1])) or 'file'}: {e['msg'].removeprefix('Value error, ')}"
            for e in error.errors()[:3]
        ]
        raise ValueError("; ".join(reasons)) from None


def write_rates(rates: Rates, path: Path) -> None:
    """One pattern level per line, sorted, so a new calibration reads as a small diff."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "{",
        f' "fingerprint": {json.dumps(dict(sorted(rates.fingerprint.items())))},',
        f' "runs": {json.dumps(rates.runs)},',
        ' "counts": {',
        ",\n".join(
            f"  {json.dumps(level)}: [{right}, {total}]"
            for level, (right, total) in sorted(rates.counts.items())
        ),
        " }",
        "}",
    ]
    # write beside it and swap in one step, so a reader reloading on change never sees half a file
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")
    os.replace(temporary, path)


@lru_cache(maxsize=8)
def _default_rates(path: Path, stamp: int | None) -> Rates | None:
    return read_rates(path) if stamp is not None else None


def default_rates() -> Rates | None:
    """config/rates.json, or None when there is none; read again whenever the file changes (a running service sees a
    new calibration)."""
    return _default_rates(RATES, _stamp(RATES))


def prompt_versions() -> dict[str, str]:
    """Every prompt the pipeline can send, by name: prompt:<name> -> v<n>."""
    from docparser.classify.classifier import PROMPT_VERSION as CLASSIFY
    from docparser.engines.column_map import PROMPT_VERSION as COLUMN_MAP
    from docparser.engines.table_ai import PROMPT_VERSION as TABLE_AI
    from docparser.engines.text_ai import PROMPT_VERSION as TEXT_AI
    from docparser.engines.text_ai import UNTRUSTED_VERSION as TEXT_AI_UNTRUSTED
    from docparser.engines.vision_ai import PROMPT_VERSION as VISION
    from docparser.registry.draft import PROMPT_VERSION as SCHEMA_DRAFT

    found = {
        "classify": CLASSIFY,
        "column_map": COLUMN_MAP,
        "table_ai": TABLE_AI,
        "text_ai": TEXT_AI,
        "text_ai_untrusted": TEXT_AI_UNTRUSTED,
        "vision": VISION,
        "schema_draft": SCHEMA_DRAFT,
    }
    return {f"prompt:{name}": version.split(".", 1)[1] for name, version in found.items()}


# Source whose change can change a value: hashed into every fingerprint, so rates made with other engine code show no
# green. Not hashed: the ledger and recordings (where answers are kept, not what they are), the command line,
# evaluation, generator, real set, baseline and the service.
ENGINE_CODE = (
    "parsers",
    "ocr",
    "intake",
    "classify",
    "engines",
    "resolve",
    "checks",
    "confidence",
    "registry",
    "contracts",
    "pdfium.py",
    "pipeline.py",
    "privacy.py",
    "ai/types.py",
    "ai/runtime.py",
    "ai/openai_provider.py",
    "ai/prices.py",
)
SCHEMA_KEYS = ("schema:", "schema_sha:")


def _text_hash(paths: list[Path], base: Path) -> str:
    """12 hex of SHA-256 over each file's relative path and text, line endings normalised (Windows and Linux agree)."""
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.relative_to(base).as_posix()):
        digest.update(path.relative_to(base).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
        digest.update(b"\0")
    return digest.hexdigest()[:12]


@cache
def code_hash() -> str:
    package = Path(__file__).parents[1]
    files: list[Path] = []
    for part in ENGINE_CODE:
        path = package / part
        files.extend(sorted(path.rglob("*.py")) if path.is_dir() else [path])
    return _text_hash(files, package)


@cache
def prompts_hash() -> str:
    folder = ROOT / "prompts"
    return _text_hash(sorted(folder.glob("*.md")), folder)


def _schema_hash(key: str) -> str:
    path = ROOT / "schemas" / f"{key}.yaml"
    return _text_hash([path], path.parent) if path.exists() else "unknown"


def fingerprint(schemas: list[str], model: str | None, system: str) -> dict[str, str]:
    """What a run's values were made with: each schema key (pay_stub.v1) as schema:pay_stub -> v1 and
    schema_sha:pay_stub -> a hash of its file, every prompt's version, a hash of all prompt text, a hash of the engine
    code, the model (none without AI) and the system (ai-vision, no-ai-ocr, ...)."""
    found = {f"schema:{key.rsplit('.', 1)[0]}": key.rsplit(".", 1)[1] for key in schemas if "." in key}
    hashes = {f"schema_sha:{key.rsplit('.', 1)[0]}": _schema_hash(key) for key in schemas if "." in key}
    return {
        **found,
        **hashes,
        **prompt_versions(),
        "prompts": prompts_hash(),
        "code": code_hash(),
        "model": model or "none",
        "system": system,
    }


def run_fingerprint(schema_ids: list[str], model: str | None, system: str) -> dict[str, str]:
    """An evaluate run's fingerprint.json: the fingerprint over the registered schemas its documents used (drafted
    schemas, draft_..., are not measured and left out), its AI model (None without AI) and its system name."""
    used = sorted({key for key in schema_ids if key and not key.startswith("draft_")})
    return fingerprint(used, model, system)


def merge_fingerprints(found: list[tuple[str, dict[str, str]]]) -> dict[str, str]:
    """The fingerprint of a rates file built from several runs, given (run name, its fingerprint.json) each. Every
    key other than schema:... (prompts, model, system) must be present in every run with one value: a key one run
    lacks is refused, never merged in. Schemas may differ between runs (each covers the types it met), but a schema
    two runs share must have one version. Raises ValueError naming the run and the key."""
    if not found:
        raise ValueError("no runs")
    first_name, first = found[0]
    shared = {k: v for k, v in first.items() if not k.startswith(SCHEMA_KEYS)}
    merged = dict(first)
    for name, made in found[1:]:
        own = {k: v for k, v in made.items() if not k.startswith(SCHEMA_KEYS)}
        if set(own) != set(shared):
            missing = sorted(set(shared) ^ set(own))
            raise ValueError(
                f"{name}: its fingerprint keys differ from {first_name}'s ({', '.join(missing)})"
            )
        for key, value in made.items():
            if merged.get(key, value) != value:
                raise ValueError(f"{name}: made with {key} {value}, other runs with {merged[key]}")
            merged[key] = value
    return merged


def differences(made: dict[str, str], running: dict[str, str]) -> list[str]:
    """Where the running versions differ from the ones the rates were made with: a key with another value or missing
    on one side. Schemas the run does not use are not compared."""
    keys = set(running) | {key for key in made if not key.startswith(SCHEMA_KEYS)}
    return [
        f"{key} {made.get(key, 'missing')} -> {running.get(key, 'missing')}"
        for key in sorted(keys)
        if made.get(key) != running.get(key)
    ]


def is_right(outcome: Outcome) -> bool:
    return outcome in (Outcome.correct, Outcome.correct_absent)


def build_rates(rows: list, fingerprint: dict[str, str], runs: list[str] | None = None) -> Rates:
    """Count every pattern level of every value: right when its outcome is correct or correct_absent (a red value by
    its chosen first reading, which is the value shown). Errored runs and fields without a pattern are skipped."""
    counts: dict[str, list[int]] = {}
    for _, run, scores in rows:
        if run.error:
            continue
        for score in scores:
            result = run.fields.get(score.field)
            for level in result.pattern if result else []:
                n = counts.setdefault(level, [0, 0])
                n[0] += is_right(score.outcome)
                n[1] += 1
    return Rates(
        fingerprint=fingerprint,
        counts={level: (right, total) for level, (right, total) in sorted(counts.items())},
        runs=list(runs or []),
    )


def floored(rate: float) -> str:
    """A rate as a percentage floored to one decimal, never rounded up: 0.9895 is 98.9%, so a rate under 99% never
    reads 99.0%. Exact, from the float's decimal value."""
    tenths = (Decimal(repr(rate)) * 1000).to_integral_value(rounding=ROUND_FLOOR)
    return f"{tenths / 10:.1f}%"


def _lowered(result: FieldResult, why: str) -> FieldResult:
    """Green to yellow, with a cap step saying why. Any other colour is left as it is."""
    if result.color is not Color.green:
        return result
    step = PathStep(step=Step.cap, status="used", detail=f"at most yellow: {why} (was green)")
    return result.model_copy(
        update={"color": Color.yellow, "reason": Reason.likely, "path": [*result.path, step]}
    )


def apply_rates(
    result: RunResult, rates: Rates | None, thresholds: Thresholds, model: str | None = None
) -> RunResult:
    """Give each measurable value its measured rate. `rates=None` means there is no rates file: no percentages, the run
    warns no_rates, and no value is green. With rates made with other versions (schema of this run, any prompt, the
    model or the system; `model` is the run's AI model, None without AI), the rates are not used: every green becomes
    yellow and the run warns once, naming the difference. Otherwise, for each field with a pattern, of its levels
    with at least min_support examples (others are ignored) the one with the lowest lower bound gives
    Confidence(rate=lower bound, support, pattern=level); a green whose bound is under green_lower_bound, or with no
    such level, becomes yellow, and its path's cap step says why. Yellow, red and grey keep their colour. The pattern
    looked up is the field's own (the interim colour's), never the lowered one."""
    if result.error or not result.fields:
        return result
    warnings = list(result.warnings)
    if rates is None:
        fields = {name: _lowered(f, "no measured rates (no rates file)") for name, f in result.fields.items()}
        return result.model_copy(update={"fields": fields, "warnings": [*warnings, NO_RATES]})
    measurable = any(f.pattern for f in result.fields.values())
    if measurable:
        running = fingerprint([result.schema_id], model, result.system)
        if changed := differences(rates.fingerprint, running):
            why = f"rates not used, made with other versions ({'; '.join(changed)})"
            fields = {name: _lowered(f, why) for name, f in result.fields.items()}
            warning = f"{FINGERPRINT_DIFFERS}: {'; '.join(changed)}"
            return result.model_copy(update={"fields": fields, "warnings": [*warnings, warning]})
    fields = {}
    for name, field in result.fields.items():
        if not field.pattern:
            fields[name] = _lowered(field, "not measurable")
            continue
        supported = [lv for lv in field.pattern if rates.counts.get(lv, (0, 0))[1] >= thresholds.min_support]
        # the weakest supported level: a broad pool cannot keep green where a narrower level with data is weaker;
        # on equal bounds the most specific level is shown
        level = min(
            supported, key=lambda lv: lower_bound(*rates.counts[lv], thresholds.confidence), default=None
        )
        if level is None:
            most = max(rates.counts.get(lv, (0, 0))[1] for lv in field.pattern)
            fields[name] = _lowered(
                field.model_copy(update={"confidence": None}),
                f"too few calibration examples (n={most}, {thresholds.min_support} needed)",
            )
            continue
        right, total = rates.counts[level]
        rate = lower_bound(right, total, thresholds.confidence)
        field = field.model_copy(update={"confidence": Confidence(rate=rate, support=total, pattern=level)})
        if rate < thresholds.green_lower_bound:
            field = _lowered(
                field,
                f"measured rate {floored(rate)} (n={total}) is below {thresholds.green_lower_bound:.0%}",
            )
        fields[name] = field
    return result.model_copy(update={"fields": fields})


def settle(
    result: RunResult,
    choice: Rates | None | RatesChoice,
    model: str | None,
    thresholds: Thresholds | None = None,
) -> RunResult:
    """The pipeline's last step. "interim" (--rates none) keeps the colours as they are, without percentages, and
    warns interim_colours; "default" uses config/rates.json if present (else no rates); otherwise the rates given (or
    None: no rates)."""
    if choice == "interim":
        if result.error or not result.fields:
            return result
        return result.model_copy(update={"warnings": [*result.warnings, INTERIM]})
    rates = default_rates() if choice == "default" else choice
    return apply_rates(result, rates, thresholds or load_thresholds(), model)
