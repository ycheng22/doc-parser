"""CFPB credit card agreements as a corpus in the manifest format, split `real`, type `card_agreement`.

`card_agreement` is not a registered type: evaluate runs it with --classify and asks the yes/no questions of
config/real_questions.yaml. An agreement that comes out unknown gets an AI-drafted schema; one the classifier takes
for a registered type (often credit_card_statement) is read with that schema. Either way the questions are answered
in a request of their own and scored; the Classifier section counts the type right only when it came out unknown.
Every answer is at most yellow (custom questions are not measured).

Source: the CFPB credit card agreement database's quarterly bulk archives, listed at ARCHIVE_PAGE and served at
ZIP_URL.format(quarter=...) (QUARTER, the most recent on the page when the set was picked: about 2.3 GB). The site
refuses Python's HTTP client, so the archive is downloaded once with curl (the command prints how) to
<out>/archive/<QUARTER>.zip and read from there; it stays outside git like everything here.

Selection: the archive's PDF entries, in zip order, shuffled with Random(SEED); taken in that order until COUNT are
kept. Picking needs the private word list (it fails closed without one, unless --no-private-scan). An entry is
skipped (counted by reason, never named) when
- private word: its text or its archive path holds a word of the private word list (docparser.privacy);
- parse failure: intake or the PDF parser rejects it;
- no text layer: a page needs OCR, so the text the labeller reads would differ from what the engines read;
- duplicate: the same bytes as an agreement already kept.
Issuer names are never written to a file name, the manifest, selection.json or anything printed: agreements are
cfpb-001..cfpb-020, and selection.json identifies each by its index in the archive and its sha256.

Written under the output folder (default ~/.docparser/real/cfpb/, never git):
- card_agreement/pdf/cfpb/cfpb-NNN.pdf: the agreement, bytes unchanged;
- text/cfpb-NNN.txt: the text the parser read, one visible line per line under "[page N]" headers (what the labeller
  reads and quotes);
- selection.json; manifest.jsonl (truth; with no labels yet, every agreement has no fields).

Labels (labels.yaml in the same folder; written by the labeller, not by this module):

    cfpb-001:
      annual_fee:
        answer: "NO"            # YES, NO or UNKNOWN (quote YES/NO: bare YES/NO are booleans in YAML)
        quote: "the sentence of text/cfpb-001.txt that decides it"
      penalty_apr:
        answer: "YES"
        quote: "..."

Keys are agreement ids and the `answer_field` keys of config/real_questions.yaml. UNKNOWN means the agreement does
not settle the question; it is scored as absent (right when the answer is UNKNOWN too). A question left out of an
agreement's labels is not scored. `docparser realset cfpb --labels` rewrites manifest.jsonl from labels.yaml (the
quotes stay in labels.yaml) without downloading again.
"""

import hashlib
import json
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from random import Random

import yaml

from docparser.contracts.truth import Truth, TruthField

ARCHIVE_PAGE = "https://www.consumerfinance.gov/credit-cards/agreements/archive/"
ZIP_URL = "https://files.consumerfinance.gov/a/assets/bulk_agreements/{quarter}.zip"
QUARTER = "2026_Q2"
TYPE = "card_agreement"
SEED = 20261208
COUNT = 20
ANSWERS = {"YES", "NO", "UNKNOWN"}
QUESTIONS = Path(__file__).parents[3] / "config" / "real_questions.yaml"


def archive_path(out: Path, quarter: str = QUARTER) -> Path:
    return out / "archive" / f"{quarter}.zip"


def download_hint(out: Path, quarter: str = QUARTER) -> str:
    return (
        f"download the CFPB archive first (about 2.3 GB): "
        f'curl -L --fail -C - -o "{archive_path(out, quarter).as_posix()}" {ZIP_URL.format(quarter=quarter)}'
    )


def page_text(document) -> str:
    """The document's visible lines, one per line, under "[page N]" headers."""
    from docparser.engines.retrieval import lines_of

    page_of = {b.id: getattr(b.location, "page", 1) for b in document.blocks}
    out, current = [], None
    for ids, text in lines_of(document):
        page = page_of.get(ids[0], 1) if ids else current
        if page != current:
            out.append(f"\n[page {page}]" if out else f"[page {page}]")
            current = page
        out.append(text)
    return "\n".join(out) + "\n"


def _check(data: bytes) -> tuple[str | None, object]:
    """(None, document) when the agreement is usable, else (skip reason, None)."""
    from docparser.intake.inspect import inspect
    from docparser.parsers.base import parse
    from docparser.privacy import has_private

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "agreement.pdf"
        path.write_bytes(data)
        try:
            document = parse(inspect(path), ocr=False)
        except Exception:  # Rejected, or a file the parser cannot read; never its text
            return "parse failure", None
    if any(w.startswith("needs_ocr:") for w in document.warnings):
        return "no text layer", None
    text = page_text(document)
    if len(text.strip()) < 200:
        return "no text layer", None
    if has_private(text):
        return "private word", None
    return None, document


def build_cfpb(out: Path, quarter: str = QUARTER, private_scan: bool = True) -> tuple[int, Counter, int]:
    """Pick, check and write COUNT agreements from the downloaded archive. Returns (kept, skips by reason, PDF
    entries in the archive). Refuses without a private word list (privacy.NoPrivateList, a RuntimeError) unless
    private_scan is False. Writes selection.json, not the manifest: the caller writes that once (write_manifest)."""
    from docparser.privacy import has_private, require_list

    require_list(private_scan)
    archive = archive_path(out, quarter)
    if not archive.is_file():
        raise RuntimeError(download_hint(out, quarter))
    try:
        zipped = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as error:
        raise RuntimeError(f"the archive is incomplete or damaged; {download_hint(out, quarter)}") from error
    with zipped:
        entries = [
            (index, info)
            for index, info in enumerate(zipped.infolist())
            if not info.is_dir() and info.filename.lower().endswith(".pdf")
        ]
        order = list(range(len(entries)))
        Random(SEED).shuffle(order)
        skips, kept, hashes = Counter(), [], set()
        for k in order:
            if len(kept) == COUNT:
                break
            index, info = entries[k]
            if has_private(info.filename):
                skips["private word"] += 1
                continue
            data = zipped.read(info)
            digest = hashlib.sha256(data).hexdigest()
            if digest in hashes:
                skips["duplicate"] += 1
                continue
            reason, document = _check(data)
            if reason:
                skips[reason] += 1
                continue
            hashes.add(digest)
            kept.append((index, info.CRC, digest, data, document))
    if len(kept) < COUNT:
        raise RuntimeError(f"only {len(kept)} usable agreements in the archive (skips: {dict(skips)})")
    (out / TYPE / "pdf" / "cfpb").mkdir(parents=True, exist_ok=True)
    (out / "text").mkdir(parents=True, exist_ok=True)
    chosen = []
    for n, (index, crc, digest, data, document) in enumerate(kept, 1):
        name = f"cfpb-{n:03}"
        (out / TYPE / "pdf" / "cfpb" / f"{name}.pdf").write_bytes(data)
        (out / "text" / f"{name}.txt").write_text(page_text(document), encoding="utf-8", newline="\n")
        chosen.append(
            {"id": name, "archive_index": index, "crc": crc, "sha256": digest, "pages": document.pages}
        )
    record = {
        "archive": ZIP_URL.format(quarter=quarter),
        "seed": SEED,
        "pdf_entries": len(entries),
        "skips": dict(skips),
        "agreements": chosen,
    }
    (out / "selection.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    return len(kept), skips, len(entries)


def question_keys(path: Path = QUESTIONS) -> list[str]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [entry["answer_field"] for entry in raw.get(TYPE, [])]


def read_labels(out: Path, ids: list[str], keys: list[str]) -> dict[str, dict[str, str]]:
    """labels.yaml -> agreement id -> question key -> YES/NO/UNKNOWN. Fails with a RuntimeError on a malformed file,
    an unknown id, key or answer, or an answer without a quote. Messages name a known id and key; an unknown one is
    given by its position, never its text (a mistyped key could hold anything), and a quote is never shown."""
    path = out / "labels.yaml"
    if not path.is_file():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:  # its message would quote the file: give the line only
        mark = getattr(error, "problem_mark", None)
        raise RuntimeError(f"labels.yaml is not valid YAML (line {mark.line + 1 if mark else '?'})") from None
    if not isinstance(raw, dict):
        raise RuntimeError("labels.yaml: expected agreement ids at the top")
    found: dict[str, dict[str, str]] = {}
    for place, (agreement, answers) in enumerate(raw.items(), 1):
        if agreement not in ids:
            raise RuntimeError(
                f"labels.yaml: agreement {place} of {len(raw)} is not one of {ids[0]}..{ids[-1]}"
            )
        if answers is not None and not isinstance(answers, dict):
            raise RuntimeError(f"labels.yaml: {agreement}: expected question keys under it")
        found[agreement] = {}
        for number, (key, label) in enumerate((answers or {}).items(), 1):
            if key not in keys:
                raise RuntimeError(
                    f"labels.yaml: {agreement}: question {number} of {len(answers)} is not a key of {QUESTIONS.name}"
                )
            if not isinstance(label, dict):
                raise RuntimeError(f"labels.yaml: {agreement}.{key}: expected answer and quote")
            answer = label.get("answer")
            answer = {True: "YES", False: "NO"}.get(answer, answer) if isinstance(answer, bool) else answer
            answer = str(answer).upper() if answer is not None else None
            if answer not in ANSWERS:
                raise RuntimeError(f"labels.yaml: {agreement}.{key}: answer is YES, NO or UNKNOWN")
            if answer != "UNKNOWN" and not str(label.get("quote") or "").strip():
                raise RuntimeError(f"labels.yaml: {agreement}.{key}: a YES or NO needs its quote")
            found[agreement][key] = answer
    return found


def write_manifest(out: Path, questions: Path = QUESTIONS) -> Counter:
    """manifest.jsonl from selection.json and labels.yaml (if present). Returns answers counted by value."""
    record = json.loads((out / "selection.json").read_text(encoding="utf-8"))
    ids = [a["id"] for a in record["agreements"]]
    labels = read_labels(out, ids, question_keys(questions))
    counts: Counter = Counter()
    truths = []
    for agreement in record["agreements"]:
        name = agreement["id"]
        file = f"{TYPE}/pdf/cfpb/{name}.pdf"
        digest = hashlib.sha256((out / file).read_bytes()).hexdigest()
        if digest != agreement["sha256"]:
            raise RuntimeError(f"{name}: the file changed since it was picked")
        fields = {key: TruthField(value=answer) for key, answer in labels.get(name, {}).items()}
        counts.update(f.value for f in fields.values())
        truths.append(
            Truth(
                document_id=digest,
                file=file,
                document_type=TYPE,
                format="pdf",
                layout="cfpb",
                split="real",
                household=name,
                pages=agreement["pages"],
                fields=fields,
            )
        )
    lines = [t.model_dump_json(exclude={"planted", "difficulty", "handwritten"}) for t in truths]
    (out / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    counts["agreements labelled"] = len(labels)
    return counts
