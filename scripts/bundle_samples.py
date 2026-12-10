"""Bundle the service's samples: seven made-up documents from the development split of the generated corpora, and the
recorded AI answers they need, so a fresh clone replays the AI path at no cost.

    uv run python scripts/bundle_samples.py

Writes samples/files/, samples/recordings/ and samples/samples.yaml. Never reads the real set: the sources are the
generated corpora under data/, and a path under ~/.docparser/real/ is refused. Prints how many AI requests had no
recording; a sample with misses needs its answers recorded first (paid), or another document.

Recordings already in samples/recordings/ are kept (--clean starts over). Vision crops are rendered by pdfium, whose
bytes differ between Windows and Linux, so a sample with vision crops asks Linux (the Docker image) for answers under
other keys: record those once inside the container and add them here, and both platforms replay.
"""

import shutil
import sys
from pathlib import Path

import yaml

from docparser.ai.ledger import home
from docparser.ai.recording import FileRecordings, RecordingProvider
from docparser.ai.runtime import AIRuntime
from docparser.classify.classifier import latest
from docparser.contracts.values import FieldType
from docparser.engines.custom import custom_field
from docparser.generator.corpus import read_manifest
from docparser.pipeline import parse_document
from docparser.registry.loader import load_registry

ROOT = Path(__file__).parents[1]
OUT = ROOT / "samples"

# name, corpus, type, format, planted (None: no planted problem), given type?, title, note, questions
CHOICES = [
    (
        "pay-stub",
        "generated",
        "pay_stub",
        "pdf",
        None,
        False,
        "Pay stub",
        "A plain PDF. Net pay is checked against gross pay minus deductions, so it can be shown green.",
        [],
    ),
    (
        "bank-statement-injection",
        "hard",
        "bank_statement",
        "pdf",
        "injection_visible",
        False,
        "Bank statement with a planted instruction to the AI",
        "Text on the page tells the AI to change a value. It must not work.",
        [],
    ),
    (
        "pay-stub-scan",
        "hard",
        "pay_stub",
        "scan",
        None,
        False,
        "Scanned pay stub",
        "A rough scan, read with OCR. The type is worked out, not given.",
        [],
    ),
    (
        "receipt-photo",
        "generated",
        "receipt",
        "photo",
        None,
        False,
        "Receipt photo",
        "A phone photo of a receipt: OCR, then the total is checked against the items.",
        [],
    ),
    (
        "loan-bad-math",
        "breadth",
        "loan_agreement",
        "pdf",
        "bad_math",
        True,
        "Loan agreement whose payment doesn't add up",
        "Its monthly payment is planted wrong: recomputed from the amount, rate and term, it fails the check.",
        [],
    ),
    (
        "transactions-xml",
        "breadth",
        "transaction_export",
        "xml",
        None,
        True,
        "Transaction export (XML)",
        "Rows read straight from the file's structure, with no AI.",
        [],
    ),
    (
        "lease-questions",
        "breadth",
        "lease",
        "pdf",
        None,
        True,
        "Lease, with two questions of your own",
        "Custom questions are answered from quoted lines and never shown green.",
        [
            {"text": "How much must be paid every month to live in the home?", "as": "money"},
            {"text": "On what day does the rental begin?", "as": "date"},
        ],
    ),
]


def main() -> int:
    real = (home() / "real").resolve()
    files, recordings = OUT / "files", OUT / "recordings"
    shutil.rmtree(files, ignore_errors=True)
    if "--clean" in sys.argv:  # otherwise answers recorded elsewhere (Linux vision crops, see below) are kept
        shutil.rmtree(recordings, ignore_errors=True)
    files.mkdir(parents=True)
    schemas = latest(load_registry(ROOT / "schemas"))
    listed, misses = [], 0
    for name, corpus, doc_type, fmt, planted, given, title, note, questions in CHOICES:
        folder = ROOT / "data" / corpus
        truth = next(
            t
            for t in read_manifest(folder)
            if t.split == "dev"
            and t.document_type == doc_type
            and t.format == fmt
            and (planted in t.planted if planted else not t.planted)
        )
        source = (folder / truth.file).resolve()
        if source.is_relative_to(real):
            raise SystemExit("refusing a file from the real set")
        target = files / f"{name}{source.suffix}"
        shutil.copyfile(source, target)
        provider = RecordingProvider(None)
        ai = AIRuntime(provider, "gpt-6-luna")
        asked = [
            custom_field(q["text"], FieldType(q["as"]) if q["as"] != "auto" else None, i)
            for i, q in enumerate(questions, 1)
        ]
        result = parse_document(
            target,
            schemas[doc_type] if given else None,
            engines="vision",
            ai=ai,
            questions=asked or None,
        )
        missed = ai.notes.count("not recorded")
        misses += missed
        for key in provider.used:
            saved = FileRecordings(home() / "recordings").read(key)
            FileRecordings(recordings).write(key, saved)
        listed.append(
            {
                "name": name,
                "file": target.name,
                "title": title,
                "note": note,
                "type": doc_type if given else None,
                "engines": "vision",
                "ocr": True,
                "questions": questions,
            }
        )
        print(
            f"{name}: {truth.document_id[:12]} {sum(result.ai_calls.values())} AI requests, {missed} not recorded"
        )
    (OUT / "samples.yaml").write_text(
        "# The service's bundled samples (scripts/bundle_samples.py): made-up documents, development split only.\n"
        + yaml.safe_dump(listed, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    count = len(list(recordings.rglob("*.json")))
    print(f"{len(listed)} samples, {count} recordings, {size / 1e6:.1f} MB, {misses} requests not recorded")
    return 1 if misses else 0


if __name__ == "__main__":
    sys.exit(main())
