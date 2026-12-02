"""Pick documents, estimate cost, run the baseline over them and report."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from docparser.ai.prices import price, worst_case_usd
from docparser.ai.recording import RecordingProvider
from docparser.ai.types import Provider
from docparser.baseline.run import PROMPT_VERSION, baseline_request, run_baseline
from docparser.contracts.truth import Truth
from docparser.evaluation.compare import score_run
from docparser.evaluation.repeats import repeat_sections
from docparser.evaluation.report import write_report
from docparser.registry.model import DocSchema

WORKERS = 4


def choose(truths: list[Truth], split: str, per_cell: int | None, limit: int | None) -> list[Truth]:
    """The first per_cell documents of each type, format and layout; limit spreads over the cells."""
    seen: Counter = Counter()
    picked: list[tuple[int, Truth]] = []
    for truth in truths:
        if truth.split != split:
            continue
        cell = (truth.document_type, truth.format, truth.layout)
        if per_cell is None or seen[cell] < per_cell:
            picked.append((seen[cell], truth))
        seen[cell] += 1
    if limit is not None:
        picked = sorted(picked, key=lambda p: (p[0], p[1].file))[:limit]
    return [truth for _, truth in picked]


def estimate(
    corpus: Path,
    truths: list[Truth],
    schemas: dict[str, DocSchema],
    model: str,
    recorder: RecordingProvider,
    repeats: int = 1,
) -> tuple[int, Decimal]:
    """(requests not yet recorded, their worst-case cost), counting every repeat."""
    fresh, total = 0, Decimal(0)
    for truth in truths:
        for sample in range(repeats):
            request = baseline_request(
                corpus / truth.file, schemas[f"{truth.document_type}.v1"], model, sample
            )
            if not recorder.has(request):
                fresh += 1
                total += worst_case_usd(request)
    return fresh, total


def measure(
    corpus: Path,
    truths: list[Truth],
    schemas: dict[str, DocSchema],
    provider: Provider,
    model: str,
    out: Path,
    header: dict[str, str],
    repeats: int = 1,
) -> Path:
    def one(job: tuple[Truth, int]):
        truth, sample = job
        schema = schemas[f"{truth.document_type}.v1"]
        run = run_baseline(corpus / truth.file, schema, provider, model, sample)
        return truth, run, score_run(schema, truth, run)

    jobs = [(truth, sample) for sample in range(repeats) for truth in truths]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(one, jobs))
    full = {
        "system": "baseline (AI on every page)",
        "model": model,
        "reasoning_effort": price(model).reasoning_effort,
        "prompt_version": PROMPT_VERSION,
        "repeats": str(repeats),
        **header,
    }
    return write_report(rows, out, full, repeat_sections(rows, schemas, repeats))
